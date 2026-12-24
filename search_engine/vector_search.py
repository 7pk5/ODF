"""
Vector Search Engine
Handles ChromaDB-based similarity search for document retrieval.
"""

import chromadb
import os
import logging
import sqlite3
import re
import math
from search_engine.embedder import Embedder


class VectorSearch:
    # Raw cosine cutoffs: short queries need stronger evidence than full questions.
    MIN_RAW_COSINE = 0.70
    SHORT_QUERY_MIN_RAW_COSINE = 0.80
    MAX_SEMANTIC_GAP = 0.04
    SHORT_PASSAGE_MIN_COSINE = 0.60
    OVERVIEW_RANK_WEIGHT = 2

    FILENAME_QUERY = re.compile(r"^[^/\\\n]{1,255}\.[A-Za-z][A-Za-z0-9]{0,9}$")

    @staticmethod
    def _tokens(text):
        return re.findall(r"[^\W_]+", text.casefold())

    @classmethod
    def _contains_phrase(cls, text, terms):
        if not terms:
            return False
        words = cls._tokens(text)
        width = len(terms)
        return any(words[start:start + width] == terms
                   for start in range(len(words) - width + 1))

    def __init__(self, db_path: str):
        """Initialize the vector search engine with ChromaDB at given path."""
        self.embedder = Embedder()

        self.db_path = db_path
        os.makedirs(self.db_path, exist_ok=True)

        self.client = chromadb.PersistentClient(path=self.db_path)

        # Get or create collection
        self.collection = self.client.get_or_create_collection(
            name="documents",
            metadata={"hnsw:space": "cosine"} # Use cosine similarity
        )

        print(f"VectorSearch initialized with ChromaDB at {self.db_path}")

    def _recursive_text_split(self, text, chunk_size=1000, chunk_overlap=100):
        """
        Split text into chunks recursively (similar to LangChain).
        Simple implementation: split by paragraphs, then sentences, then chars.
        """
        if not text:
            return []

        chunks = []
        start = 0
        text_len = len(text)

        while start < text_len:
            end = start + chunk_size
            if end >= text_len:
                chunks.append(text[start:])
                break

            # Try to find a good breaking point (newline, period, space)
            # Look back from 'end' to find a separator
            break_point = -1
            for sep in ['\n\n', '\n', '. ', ' ']:
                idx = text.rfind(sep, start, end)
                if idx != -1 and idx > start + (chunk_size // 2): # Ensure we don't split too early
                    break_point = idx + len(sep)
                    break

            if break_point != -1:
                chunks.append(text[start:break_point])
                start = break_point - chunk_overlap # Overlap
            else:
                # Force split
                chunks.append(text[start:end])
                start = end - chunk_overlap

        return chunks

    def add_documents(self, documents_generator, batch_size=100, progress_callback=None):
        """
        Add documents to the ChromaDB collection in batches.

        Args:
            documents_generator: Generator yielding dictionaries with 'content', 'metadata', 'id'
            batch_size (int): Number of documents to add at once
            progress_callback (func): Optional callback(count, current_doc_name)
        """
        batch_ids = []
        batch_documents = []
        batch_metadatas = []
        batch_embeddings = []

        count = 0

        for doc in documents_generator:
            content = doc['content']
            base_id = doc['id']
            metadata = doc['metadata']

            # Split content into chunks
            chunks = self._recursive_text_split(content)

            for i, chunk in enumerate(chunks):
                chunk_id = f"{base_id}_chunk_{i}"
                batch_ids.append(chunk_id)
                batch_documents.append(chunk)
                # Helper: Add chunk index to metadata for debugging/ordering
                chunk_meta = metadata.copy()
                chunk_meta['chunk_index'] = i
                batch_metadatas.append(chunk_meta)

            # Check batch size based on *chunks*, not files
            if len(batch_ids) >= batch_size:
                self._process_batch(batch_ids, batch_documents, batch_metadatas)
                batch_ids, batch_documents, batch_metadatas = [], [], []

            count += 1
            if progress_callback:
                progress_callback(count, doc.get('metadata', {}).get('filename', ''))
            elif count % 100 == 0:
                print(f"Processed {count} documents...")

        # Process remaining
        if batch_ids:
            self._process_batch(batch_ids, batch_documents, batch_metadatas)

        print(f"Finished adding {count} documents to index.")

    def _process_batch(self, ids, documents, metadatas):
        embeddings = self.embedder.embed_texts(documents)
        if len(embeddings) != len(ids):
            raise RuntimeError("Incomplete embedding batch")
        self.collection.upsert(ids=ids, documents=documents, metadatas=metadatas,
                               embeddings=embeddings.tolist())

    @staticmethod
    def _candidate(chunk_id, metadata, content, similarity, query):
        filename = metadata.get("filename", "Unknown")
        terms = VectorSearch._tokens(query)
        filename_match = VectorSearch._contains_phrase(filename, terms)
        passage_match = VectorSearch._contains_phrase(content, terms)
        boost = (0.25 if filename_match else 0) + (0.15 if passage_match else 0)
        return dict(id=chunk_id, similarity=max(0., min(1., float(similarity + boost))),
                    base_score=similarity, boosted=bool(boost),
                    exact_filename=filename_match, exact_passage=passage_match,
                    content=content, query=query,
                    metadata=metadata, file_path=metadata.get("source"), filename=filename)

    def _accepted(self, items, query):
        """Keep strong semantic matches and exact query text matches.

        The boosted display score is not a confidence estimate. Reject using
        the unmodified cosine score, while preserving whole-word phrase hits.
        """
        terms = self._tokens(query)
        if not terms:
            return []
        cutoff = self.SHORT_QUERY_MIN_RAW_COSINE if len(terms) <= 2 else self.MIN_RAW_COSINE
        accepted = []
        for item in items:
            if item["exact_filename"]:
                item["match_reason"] = "Exact filename words"
            elif item["exact_passage"]:
                item["match_reason"] = "Exact words in passage"
            elif item["base_score"] >= cutoff:
                item["match_reason"] = "Strong semantic match"
            else:
                continue
            accepted.append(item)
        if not accepted:
            return []
        for item in accepted:
            if item["metadata"].get("chunk_kind") == "symbol" and not item["exact_filename"]:
                item["match_reason"] = "Identifier terms"
        strongest = max(item["base_score"] for item in accepted)
        return [item for item in accepted
                if item["exact_filename"]
                or (item["exact_passage"] and (len(terms) >= 3
                    or any(char.isdigit() for char in query)))
                or (item["base_score"] >= strongest - self.MAX_SEMANTIC_GAP
                    and (len(terms) >= 3 or item["base_score"] >= self.SHORT_PASSAGE_MIN_COSINE))]

    def _visible(self, candidates):
        manifest = getattr(self, "manifest", None)
        if manifest is None:
            return candidates
        paths = {item["file_path"] for item in candidates if "folder_id" in item["metadata"]}
        revisions = manifest.revisions(list(paths))
        folders = {f["id"]: f["path"] for f in self.folder_registry.get_enabled()}
        visible = []
        for item in candidates:
            meta = item["metadata"]
            if "folder_id" in meta:
                path = item["file_path"]
                root = folders.get(meta["folder_id"])
                if not root or not path or revisions.get(path) != item["id"].rsplit("_chunk_", 1)[0]:
                    continue
                try:
                    if os.path.commonpath([root, path]) != root or not os.path.isfile(path):
                        continue
                except ValueError:
                    continue
            visible.append(item)
        return visible

    def _rerank_accepted(self, accepted, query):
        """Use opening-text BM25 only to reorder already accepted files."""
        manifest = getattr(self, "manifest", None)
        if len(accepted) < 2 or manifest is None:
            return accepted
        overview = manifest.overview_ranks(query, limit=10)
        if not overview:
            return accepted
        positions = {path: rank for rank, path in enumerate(overview, 1)}
        def rank_score(index, item):
            value = 1 / (60 + index + 1)
            if item["file_path"] in positions:
                value += self.OVERVIEW_RANK_WEIGHT / (60 + positions[item["file_path"]])
            return value
        return [item for _, item in sorted(enumerate(accepted),
                                           key=lambda pair: (-rank_score(*pair), pair[0]))]

    def search(self, query, top_k=10, filter_metadata=None, *, group_by_file=False):
        """Reuse one query embedding and expand only when files crowd out other hits."""
        try:
            size = self.collection.count()
            if not size or top_k <= 0 or not query.strip():
                return []
            filename = query.strip()
            if self.FILENAME_QUERY.fullmatch(filename) and getattr(self, "manifest", None):
                return self._exact_filename_results(filename, top_k, filter_metadata)
            embedding = self.embedder.embed_text(query).tolist()
            term = query.lower().strip()
            limit = min(size, top_k * 3)
            where = filter_metadata
            terms = self._tokens(query)
            if len(terms) <= 2 and not any(char.isdigit() for char in query):
                opening_or_other_file = {"$or": [
                    {"chunk_index": {"$lte": 5}},
                    {"type": {"$ne": ".pdf"}},
                ]}
                where = ({"$and": [filter_metadata, opening_or_other_file]}
                         if filter_metadata else opening_or_other_file)
            base_where = where
            candidates = {}
            excluded = set()
            for _ in range(top_k):
                result = self.collection.query(query_embeddings=[embedding], n_results=limit, where=where)
                if not result["ids"] or not result["ids"][0]:
                    break
                rows = zip(result["ids"][0], result["metadatas"][0],
                           result["documents"][0], result["distances"][0])
                batch = [self._candidate(cid, meta or {}, body or "", 1 - distance, term)
                         for cid, meta, body, distance in rows]
                for item in self._visible(batch):
                    candidates[item["id"]] = item
                if not group_by_file or len(batch) < limit or limit == size:
                    break
                sources = {item["file_path"] or item["id"] for item in candidates.values()}
                if len(sources) >= top_k:
                    break
                new_paths = {item["file_path"] for item in batch if item["file_path"]} - excluded
                if not new_paths:
                    break
                excluded.update(new_paths)
                omit = {"source": {"$nin": sorted(excluded)}}
                where = {"$and": [base_where, omit]} if base_where else omit

            ranked = sorted(candidates.values(), key=lambda item: item["similarity"], reverse=True)
            if not group_by_file:
                return self._accepted(ranked[:top_k], term)
            best = {}
            for item in ranked:
                best.setdefault(item["file_path"] or item["id"], item)
            manifest = getattr(self, "manifest", None)
            if manifest is None:
                return self._accepted(list(best.values())[:top_k], term)
            try:
                ids = manifest.lexical_hits(term, limit)
            except sqlite3.Error:
                logging.exception("Full-text search unavailable")
                return self._rerank_accepted(self._accepted(list(best.values())[:top_k], term), term)
            if not ids:
                return self._rerank_accepted(self._accepted(list(best.values())[:top_k], term), term)
            missing = [cid for cid in ids if cid not in candidates]
            by_id = candidates.copy()
            if missing:
                by_id.update(self._fetch_lexical(missing, base_where, term, embedding))
            # Reciprocal rank fusion gives each file one vote per retrieval channel.
            scores = {path: 1 / (60 + rank) for rank, path in enumerate(best, 1)}
            seen = set()
            for cid in ids:
                if cid not in by_id:
                    continue
                item = by_id[cid]
                path = item["file_path"]
                if path in seen:
                    continue
                seen.add(path)
                scores[path] = scores.get(path, 0) + 1 / (60 + len(seen))
                if path not in best or (item["boosted"] and not best[path]["boosted"]):
                    best[path] = candidates.get(cid, item)
            accepted = self._accepted([best[path] for path in
                                       sorted(scores, key=scores.get, reverse=True)[:top_k]], term)
            return self._rerank_accepted(accepted, term)
        except Exception:
            logging.exception("Search failed")
            return []

    def _fetch_lexical(self, ids, where, query, query_embedding):
        matches = self.collection.get(ids=ids, where=where,
                                      include=["metadatas", "documents", "embeddings"])
        rows = zip(matches["ids"], matches["metadatas"], matches["documents"],
                   matches["embeddings"])
        query_norm = math.sqrt(sum(value * value for value in query_embedding))
        lexical = []
        for cid, meta, body, vector in rows:
            norm = math.sqrt(sum(value * value for value in vector))
            similarity = (sum(a * b for a, b in zip(query_embedding, vector)) /
                          (query_norm * norm)) if query_norm and norm else 0.
            lexical.append(self._candidate(cid, meta, body, similarity, query))
        return {item["id"]: item for item in self._visible(lexical)}

    def _exact_filename_results(self, filename, top_k, filter_metadata):
        manifest = getattr(self, "manifest", None)
        if manifest is None:
            return []
        matches = manifest.matching_filename(filename, max(50, top_k * 5))
        if not matches:
            return []
        ids = [f"{doc_id}_chunk_0" for _, doc_id in matches]
        rows = self.collection.get(ids=ids, where=filter_metadata,
                                   include=["documents", "metadatas"])
        found = {cid: (body, meta or {}) for cid, body, meta in
                 zip(rows["ids"], rows["documents"], rows["metadatas"])}
        candidates = []
        for path, doc_id in matches:
            cid = f"{doc_id}_chunk_0"
            if cid not in found or not os.path.isfile(path):
                continue
            body, meta = found[cid]
            item = self._candidate(cid, meta, body or "", 1.0, filename.casefold())
            item["match_reason"] = "Exact filename"
            candidates.append(item)
        return self._visible(candidates)[:top_k]

    def get_stats(self):
        """Get database statistics."""
        return {
            "count": self.collection.count(),
            "path": self.db_path
        }

    def get_all_ids(self):
        """Get set of all document IDs currently in the index."""
        try:
            if self.collection.count() == 0:
                return set()

            # ChromaDB get() without args returns all info. We just need IDs.
            # Depending on DB size, this might be heavy, but IDs are small (MD5).
            result = self.collection.get(include=[]) # Don't fetch embeddings or documents
            all_server_ids = result['ids']

            # Convert server IDs (file_hash_chunk_X) back to file IDs (file_hash)
            # We just split by '_chunk_' and take the first part
            file_ids = set()
            for sid in all_server_ids:
                if '_chunk_' in sid:
                    file_ids.add(sid.split('_chunk_')[0])
                else:
                    file_ids.add(sid) # Backwards compatibility

            return file_ids
        except Exception as e:
            print(f"Error getting IDs: {e}")
            return set()

    def get_all_source_paths(self):
        """Return set of all unique file paths currently stored in the index."""
        try:
            if self.collection.count() == 0:
                return set()
            result = self.collection.get(include=["metadatas"])
            return {m["source"] for m in result["metadatas"] if m and "source" in m}
        except Exception as e:
            print(f"Error getting source paths: {e}")
            return set()

    def delete_by_source(self, file_path):
        """Delete all chunks belonging to a specific file path."""
        result = self.collection.get(where={"source": {"$eq": file_path}}, include=[])
        if result["ids"]:
            self.collection.delete(ids=result["ids"])
        return len(result["ids"])

    def cleanup_deleted_files(self):
        """Remove index entries for files that no longer exist on disk. Returns count of removed files."""
        try:
            sources = self.get_all_source_paths()
            missing = [p for p in sources if not os.path.exists(p)]
            for path in missing:
                self.delete_by_source(path)
            if missing:
                print(f"Cleaned up {len(missing)} deleted file(s) from index.")
            return len(missing)
        except Exception as e:
            print(f"Error during cleanup: {e}")
            return 0

    def clear(self):
        """Delete all documents in collection."""
        try:
            self.client.delete_collection("documents")
            self.collection = self.client.get_or_create_collection(name="documents")
            print("Index cleared.")
        except Exception as e:
            print(f"Error clearing index: {e}")
