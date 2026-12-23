"""
Vector Search Engine
Handles ChromaDB-based similarity search for document retrieval.
"""

import chromadb
import os
import logging
import sqlite3
from search_engine.embedder import Embedder


class VectorSearch:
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
        boost = 0.25 if query in filename.lower() else 0
        if query in content.lower():
            boost += 0.15
        return dict(id=chunk_id, similarity=max(0., min(1., float(similarity + boost))),
                    base_score=similarity, boosted=bool(boost), content=content,
                    metadata=metadata, file_path=metadata.get("source"), filename=filename)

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

    def search(self, query, top_k=10, filter_metadata=None, *, group_by_file=False):
        """Reuse one query embedding and expand only when files crowd out other hits."""
        try:
            size = self.collection.count()
            if not size or top_k <= 0 or not query.strip():
                return []
            embedding = self.embedder.embed_text(query).tolist()
            term = query.lower().strip()
            limit = min(size, top_k * 3)
            where = filter_metadata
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
                where = {"$and": [filter_metadata, omit]} if filter_metadata else omit

            ranked = sorted(candidates.values(), key=lambda item: item["similarity"], reverse=True)
            if not group_by_file:
                return ranked[:top_k]
            best = {}
            for item in ranked:
                best.setdefault(item["file_path"] or item["id"], item)
            manifest = getattr(self, "manifest", None)
            if manifest is None:
                return list(best.values())[:top_k]
            try:
                ids = manifest.lexical_hits(term, limit)
            except sqlite3.Error:
                logging.exception("Full-text search unavailable")
                return list(best.values())[:top_k]
            if not ids:
                return list(best.values())[:top_k]
            missing = [cid for cid in ids if cid not in candidates]
            by_id = candidates.copy()
            if missing:
                by_id.update(self._fetch_lexical(missing, filter_metadata, term))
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
            return [best[path] for path in sorted(scores, key=scores.get, reverse=True)[:top_k]]
        except Exception:
            logging.exception("Search failed")
            return []

    def _fetch_lexical(self, ids, where, query):
        matches = self.collection.get(ids=ids, where=where)
        rows = zip(matches["ids"], matches["metadatas"], matches["documents"])
        lexical = [self._candidate(cid, meta, body, 0., query) for cid, meta, body in rows]
        return {item["id"]: item for item in self._visible(lexical)}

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
