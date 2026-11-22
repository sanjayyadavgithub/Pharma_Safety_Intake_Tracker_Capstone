"""Stage 2: dense bi-encoder retrieval with cosine similarity.

``HashingEmbedder`` is the deterministic offline fallback (used in tests and when the
sentence-transformers model is not installed). It adds a small concept map so that
medical synonyms (e.g. "difficulty breathing" ~ "dyspnea") land close together.
"""
from __future__ import annotations

import zlib
from typing import Optional, Protocol

import numpy as np

from .. import config
from .chunker import Chunk
from .text import content_tokens

DIMS = 512
CONCEPTS = {
    "dyspnea": "c_breathing", "dyspnoea": "c_breathing", "breathing": "c_breathing",
    "breathless": "c_breathing", "breathlessness": "c_breathing", "breath": "c_breathing",
    "respiratory": "c_breathing", "wheezing": "c_breathing",
    "rash": "c_skin", "hives": "c_skin", "urticaria": "c_skin", "itching": "c_skin",
    "anaphylaxis": "c_allergic", "anaphylactic": "c_allergic", "allergic": "c_allergic",
    "cracked": "c_damage", "broken": "c_damage", "damaged": "c_damage", "chipped": "c_damage",
    "crushed": "c_damage",
    "nausea": "c_gi", "vomiting": "c_gi", "diarrhea": "c_gi",
}


class Embedder(Protocol):
    def encode(self, texts: list[str]) -> np.ndarray: ...


def concept_of(token: str) -> Optional[str]:
    return CONCEPTS.get(token)


class HashingEmbedder:
    name = "hashing-fallback"

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), DIMS), dtype=np.float32)
        for row, text in enumerate(texts):
            for tok in content_tokens(text):
                out[row, zlib.crc32(tok.encode()) % DIMS] += 1.0
                concept = concept_of(tok)
                if concept:
                    out[row, zlib.crc32(concept.encode()) % DIMS] += 2.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1.0, norms)


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str = config.EMBEDDER_MODEL) -> None:
        from sentence_transformers import SentenceTransformer  # optional dependency

        self.name = model_name
        self._model = SentenceTransformer(model_name, local_files_only=True)

    def encode(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self._model.encode(texts, normalize_embeddings=True), dtype=np.float32)


def load_embedder(model_name: str = config.EMBEDDER_MODEL) -> tuple[Embedder, Optional[str]]:
    """Local model if available, else the deterministic fallback plus a visible warning."""
    try:
        return SentenceTransformerEmbedder(model_name), None
    except (ImportError, OSError, ValueError) as exc:
        return HashingEmbedder(), (
            f"Embedding model '{model_name}' unavailable offline ({type(exc).__name__}); "
            "using the deterministic fallback embedder"
        )


class DenseIndex:
    def __init__(self, chunks: list[Chunk], embedder: Embedder) -> None:
        self.chunks = chunks
        self.embedder = embedder
        self._matrix = embedder.encode([c.text for c in chunks]) if chunks else np.zeros((0, DIMS))

    def search(self, query: str, top_k: int = config.TOP_K) -> list[tuple[str, float]]:
        if not self.chunks or not content_tokens(query):
            return []
        q = self.embedder.encode([query])[0]
        sims = self._matrix @ q  # cosine: both sides are L2-normalised
        order = sorted(range(len(sims)), key=lambda i: (-float(sims[i]), self.chunks[i].chunk_id))
        return [(self.chunks[i].chunk_id, float(sims[i])) for i in order if sims[i] > 0][:top_k]
