"""
Vector search over a local ChromaDB collection.

Documents are split into overlapping chunks, embedded, and stored with their
file metadata. Search embeds the query, fetches the nearest chunks (HNSW,
cosine), boosts exact filename/content matches, and re-ranks.
"""

import logging
import os

import chromadb

from search_engine.embedder import Embedder
from utils.platform_paths import chroma_db_dir

log = logging.getLogger(__name__)

COLLECTION = "documents"
COLLECTION_META = {"hnsw:space": "cosine"}

CHUNK_SIZE = 1000            # characters per chunk
CHUNK_OVERLAP = 100          # characters shared by neighbouring chunks
CANDIDATE_FACTOR = 3         # fetch top_k * 3 chunks before re-ranking
FILENAME_BOOST = 0.25        # query appears in the file name
CONTENT_BOOST = 0.15         # query appears verbatim in the chunk


class VectorSearch:
    def __init__(self, db_path=None):
        """db_path: where the ChromaDB store lives. Defaults to the ODF data
        directory; tests pass a temporary folder."""
        self.embedder = Embedder()
        self.db_path = db_path or chroma_db_dir()
        os.makedirs(self.db_path, exist_ok=True)
        self.client = chromadb.PersistentClient(path=self.db_path)
        self.collection = self.client.get_or_create_collection(
            name=COLLECTION, metadata=COLLECTION_META)
        log.info("Index at %s (%d chunks)", self.db_path, self.collection.count())

    # ── Indexing ─────────────────────────────────────────────────

    @staticmethod
    def _recursive_text_split(text, chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP):
        """Split text into ~chunk_size pieces, preferring to break at a
        paragraph, line, sentence or word boundary in the second half of the
        window. Consecutive chunks overlap by chunk_overlap characters."""
        if not text:
            return []
        chunks, start, n = [], 0, len(text)
        while start < n:
            end = start + chunk_size
            if end >= n:
                chunks.append(text[start:])
                break
            cut = -1
            for sep in ("\n\n", "\n", ". ", " "):
                idx = text.rfind(sep, start, end)
                if idx != -1 and idx > start + chunk_size // 2:
                    cut = idx + len(sep)
                    break
            if cut == -1:
                cut = end                       # no boundary: hard split
            chunks.append(text[start:cut])
            start = cut - chunk_overlap
        return chunks

    def add_documents(self, documents, batch_size=100, progress_callback=None):
        """Chunk, embed and upsert documents ({id, content, metadata} dicts).

        progress_callback(count, filename) is called after each document.
        """
        ids, texts, metas = [], [], []
        count = 0
        for doc in documents:
            for i, chunk in enumerate(self._recursive_text_split(doc["content"])):
                ids.append(f"{doc['id']}_chunk_{i}")
                texts.append(chunk)
                metas.append({**doc["metadata"], "chunk_index": i})
            if len(ids) >= batch_size:
                self._upsert(ids, texts, metas)
                ids, texts, metas = [], [], []
            count += 1
            if progress_callback:
                progress_callback(count, doc["metadata"].get("filename", ""))
        if ids:
            self._upsert(ids, texts, metas)
        log.info("Indexed %d documents", count)

    def _upsert(self, ids, texts, metas):
        try:
            vectors = self.embedder.embed_texts(texts)
            self.collection.upsert(ids=ids, documents=texts, metadatas=metas,
                                   embeddings=vectors.tolist())
        except Exception:
            log.exception("Failed to store a batch of %d chunks", len(ids))

    # ── Search ───────────────────────────────────────────────────

    def search(self, query, top_k=10, filter_metadata=None):
        """Hybrid search: semantic similarity plus exact-match boosts.

        Returns up to top_k chunk results sorted by score, each with
        similarity, content, metadata, file_path and filename.
        """
        try:
            if self.collection.count() == 0:
                return []
            vector = self.embedder.embed_text(query)
            res = self.collection.query(query_embeddings=[vector.tolist()],
                                        n_results=top_k * CANDIDATE_FACTOR,
                                        where=filter_metadata)
            if not res["ids"]:
                return []

            q = query.lower().strip()
            results = []
            for cid, dist, meta, text in zip(res["ids"][0], res["distances"][0],
                                             res["metadatas"][0], res["documents"][0]):
                meta, text = meta or {}, text or ""
                base = 1 - dist          # cosine distance → cosine similarity
                score = base
                in_name = q in meta.get("filename", "").lower()
                in_text = q in text.lower()
                if in_name:
                    score += FILENAME_BOOST
                if in_text:
                    score += CONTENT_BOOST
                results.append({
                    "id": cid,
                    "similarity": max(0.0, min(1.0, float(score))),
                    "base_score": base,
                    "boosted": in_name or in_text,
                    "content": text,
                    "metadata": meta,
                    "file_path": meta.get("source"),
                    "filename": meta.get("filename", "Unknown"),
                })
            results.sort(key=lambda r: r["similarity"], reverse=True)
            return results[:top_k]
        except Exception:
            log.exception("Search failed for %r", query)
            return []

    # ── Maintenance ──────────────────────────────────────────────

    def get_stats(self):
        return {"count": self.collection.count(), "path": self.db_path}

    def get_all_ids(self):
        """Fingerprints of every indexed file version (chunk suffix removed)."""
        try:
            ids = self.collection.get(include=[])["ids"]
            return {cid.split("_chunk_")[0] for cid in ids}
        except Exception:
            log.exception("Could not read index ids")
            return set()

    def get_all_source_paths(self):
        """Every file path that has at least one chunk in the index."""
        try:
            metas = self.collection.get(include=["metadatas"])["metadatas"]
            return {m["source"] for m in metas if m and "source" in m}
        except Exception:
            log.exception("Could not read index paths")
            return set()

    def delete_by_source(self, file_path):
        """Delete all chunks of one file. Returns how many were removed."""
        try:
            ids = self.collection.get(where={"source": {"$eq": file_path}}, include=[])["ids"]
            if ids:
                self.collection.delete(ids=ids)
            return len(ids)
        except Exception:
            log.exception("Could not delete chunks for %s", file_path)
            return 0

    def cleanup_deleted_files(self):
        """Drop index entries for files that no longer exist. Returns the count."""
        missing = [p for p in self.get_all_source_paths() if not os.path.exists(p)]
        for path in missing:
            self.delete_by_source(path)
        if missing:
            log.info("Removed %d deleted files from the index", len(missing))
        return len(missing)

    def clear(self):
        """Delete everything in the index."""
        self.client.delete_collection(COLLECTION)
        self.collection = self.client.get_or_create_collection(
            name=COLLECTION, metadata=COLLECTION_META)
