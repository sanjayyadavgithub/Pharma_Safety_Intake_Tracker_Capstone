"""Stage 1: lexical BM25 (term-frequency saturation k1, length normalisation b)."""
from __future__ import annotations

import math
from collections import Counter

from .. import config
from .chunker import Chunk
from .text import content_tokens


class BM25:
    def __init__(
        self, chunks: list[Chunk], k1: float = config.BM25_K1, b: float = config.BM25_B
    ) -> None:
        self.chunks = chunks
        self.k1, self.b = k1, b
        self._tf = [Counter(content_tokens(c.text)) for c in chunks]
        self._len = [sum(tf.values()) for tf in self._tf]
        self._avg = (sum(self._len) / len(chunks)) if chunks else 0.0
        df: Counter[str] = Counter()
        for tf in self._tf:
            df.update(tf.keys())
        n = len(chunks)
        self._idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def score(self, query_tokens: list[str], index: int) -> float:
        tf, dl = self._tf[index], self._len[index]
        norm = self.k1 * (1 - self.b + self.b * dl / self._avg) if self._avg else self.k1
        total = 0.0
        for term in set(query_tokens):
            f = tf.get(term, 0)
            if f:
                total += self._idf[term] * f * (self.k1 + 1) / (f + norm)
        return total

    def search(self, query: str, top_k: int = config.TOP_K) -> list[tuple[str, float]]:
        q = content_tokens(query)
        if not q or not self.chunks:
            return []
        scored = [(self.chunks[i].chunk_id, self.score(q, i)) for i in range(len(self.chunks))]
        scored = [(cid, s) for cid, s in scored if s > 0]
        scored.sort(key=lambda x: (-x[1], x[0]))
        return scored[:top_k]
