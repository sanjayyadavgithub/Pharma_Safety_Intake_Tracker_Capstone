"""Stage 3: Reciprocal Rank Fusion, score = sum 1/(k + rank), rank starting at 1."""
from __future__ import annotations

from .. import config


def fuse(rankings: list[list[str]], k: int = config.RRF_K) -> list[tuple[str, float]]:
    """Fuse ranked id lists (best first). Duplicates merge; ties break by id (deterministic)."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        seen: set[str] = set()
        for rank, item in enumerate(ranking, start=1):
            if item in seen:
                continue
            seen.add(item)
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
