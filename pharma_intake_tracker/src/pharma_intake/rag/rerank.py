"""Stage 4: precision reranking. Drop < threshold, keep the top 3-5 chunks."""
from __future__ import annotations

import math
from typing import Optional, Protocol

from .. import config
from .chunker import Chunk
from .dense import concept_of
from .text import ID_TOKEN, content_tokens, tokenize


class Reranker(Protocol):
    def score(self, query: str, texts: list[str]) -> list[float]: ...


class TokenOverlapReranker:
    """Deterministic fallback: weighted query-term coverage in [0, 1] (IDs weigh 3x)."""

    name = "token-overlap-fallback"

    def score(self, query: str, texts: list[str]) -> list[float]:
        q = content_tokens(query)
        if not q:
            return [0.0 for _ in texts]
        weights = {t: (3.0 if ID_TOKEN.match(t) else 1.0) for t in set(q)}
        total = sum(weights.values())
        out = []
        for text in texts:
            doc = set(tokenize(text))
            concepts = {c for c in map(concept_of, doc) if c}
            hit = sum(
                w for t, w in weights.items() if t in doc or (concept_of(t) in concepts if concept_of(t) else False)
            )
            out.append(hit / total)
        return out


class CrossEncoderReranker:
    def __init__(self, model_name: str = config.RERANKER_MODEL) -> None:
        from sentence_transformers import CrossEncoder  # optional dependency

        self.name = model_name
        self._model = CrossEncoder(model_name, local_files_only=True)

    def score(self, query: str, texts: list[str]) -> list[float]:
        logits = self._model.predict([(query, t) for t in texts])
        return [1.0 / (1.0 + math.exp(-float(x))) for x in logits]  # sigmoid -> [0, 1]


def load_reranker(model_name: str = config.RERANKER_MODEL) -> tuple[Reranker, Optional[str]]:
    try:
        return CrossEncoderReranker(model_name), None
    except (ImportError, OSError, ValueError) as exc:
        return TokenOverlapReranker(), (
            f"Reranker model '{model_name}' unavailable offline ({type(exc).__name__}); "
            "using the deterministic fallback reranker"
        )


def rerank(
    query: str,
    candidates: list[Chunk],
    reranker: Reranker,
    threshold: float = config.RERANK_THRESHOLD,
    max_results: int = config.RERANK_MAX_RESULTS,
) -> list[tuple[Chunk, float]]:
    """Score, drop anything below ``threshold``, return at most ``max_results`` best chunks.

    If fewer than 3 pass, only those that pass are returned (never padded with weak ones).
    """
    if not candidates:
        return []
    scores = reranker.score(query, [c.text for c in candidates])
    ranked = sorted(zip(candidates, scores), key=lambda cs: (-cs[1], cs[0].chunk_id))
    return [(c, s) for c, s in ranked if s >= threshold][:max_results]
