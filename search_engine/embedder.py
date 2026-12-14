"""
Text embedder.

Wraps FastEmbed (ONNX Runtime, CPU only) to turn text into 384-dimensional
vectors with BAAI/bge-small-en-v1.5. The model (~130 MB) downloads once into
the ODF data directory and is reused offline after that.
"""

import logging
from typing import List

import numpy as np
from fastembed import TextEmbedding

from utils.platform_paths import model_cache_dir

log = logging.getLogger(__name__)

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"


class Embedder:
    def __init__(self, model_name: str = DEFAULT_MODEL):
        self.model_name = model_name
        log.info("Loading embedding model %s", model_name)
        try:
            self.model = TextEmbedding(model_name=model_name, cache_dir=model_cache_dir())
        except Exception as exc:
            raise RuntimeError(f"Failed to load embedding model '{model_name}': {exc}") from exc
        log.info("Embedding model ready")

    def embed_texts(self, texts: List[str], batch_size: int = 32) -> np.ndarray:
        """Embed many texts. Returns an (n, 384) array, or an empty array on failure."""
        if not texts:
            return np.array([])
        try:
            return np.array(list(self.model.embed(texts, batch_size=batch_size)))
        except Exception:
            log.exception("Embedding %d texts failed", len(texts))
            return np.array([])

    def embed_text(self, text: str) -> np.ndarray:
        """Embed one text. Returns a (384,) vector, or an empty array."""
        if not text:
            return np.array([])
        vectors = self.embed_texts([text])
        return vectors[0] if len(vectors) else np.array([])
