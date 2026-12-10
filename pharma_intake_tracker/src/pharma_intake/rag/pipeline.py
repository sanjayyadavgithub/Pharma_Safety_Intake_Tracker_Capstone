"""Hybrid RAG pipeline. Extractive, cited answers only: nothing is generated or invented."""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from typing import Optional

from .. import config
from ..agent import guardrails
from . import rrf
from .bm25 import BM25
from .chunker import Chunk, Document, chunk_documents
from .corpus import build_corpus
from .dense import DenseIndex, Embedder, HashingEmbedder
from .rerank import Reranker, TokenOverlapReranker, rerank
from .text import content_tokens

_SENTENCE = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Citation:
    chunk_id: str
    source: str
    score: float
    excerpt: str


@dataclass
class RAGResult:
    query: str
    answer: str
    found: bool
    refused: bool = False
    citations: list[Citation] = field(default_factory=list)
    stages: dict[str, list[tuple[str, float]]] = field(default_factory=dict)
    llm_generated: bool = False


def _excerpt(text: str, query: str) -> str:
    """Best-matching sentence plus the next one: a contiguous, verbatim slice of the chunk."""
    q = set(content_tokens(query))
    sentences = [s for s in _SENTENCE.split(text) if s.strip()]
    if not sentences:
        return ""
    best = max(range(len(sentences)), key=lambda i: (len(q & set(content_tokens(sentences[i]))), -i))
    return " ".join(sentences[best : best + 2])[: config.EXCERPT_MAX_CHARS]


class HybridRAG:
    def __init__(
        self,
        chunks: list[Chunk],
        embedder: Optional[Embedder] = None,
        reranker: Optional[Reranker] = None,
        groq_token: Optional[str] = None,
        groq_model: Optional[str] = None,
    ) -> None:
        self.chunks = chunks
        self._by_id = {c.chunk_id: c for c in chunks}
        self.bm25 = BM25(chunks)
        self.dense = DenseIndex(chunks, embedder or HashingEmbedder())
        self.reranker = reranker or TokenOverlapReranker()
        self.groq_token = groq_token
        self.groq_model = groq_model

    @classmethod
    def from_documents(cls, docs: list[Document], **kwargs) -> "HybridRAG":
        return cls(chunk_documents(docs), **kwargs)

    @classmethod
    def from_db(
        cls, conn: Optional[sqlite3.Connection], sop_dir=None, **kwargs
    ) -> "HybridRAG":
        return cls.from_documents(build_corpus(conn, sop_dir), **kwargs)

    def query(self, text: str) -> RAGResult:
        decision = guardrails.check(text)  # non-clinical guardrail runs before retrieval
        if decision.refused:
            return RAGResult(text, decision.message, found=False, refused=True)
        if not content_tokens(text) or not self.chunks:
            return RAGResult(text, config.NO_SOURCES_MESSAGE, found=False)

        bm25_hits = self.bm25.search(text, config.TOP_K)
        dense_hits = self.dense.search(text, config.TOP_K)
        fused = rrf.fuse([[c for c, _ in bm25_hits], [c for c, _ in dense_hits]], config.RRF_K)
        pool = [self._by_id[cid] for cid, _ in fused]
        kept = rerank(text, pool, self.reranker)
        stages = {
            "bm25": bm25_hits,
            "dense": dense_hits,
            "rrf": fused,
            "rerank": [(c.chunk_id, s) for c, s in kept],
        }
        if not kept:
            return RAGResult(text, config.NO_SOURCES_MESSAGE, found=False, stages=stages)

        citations = [Citation(c.chunk_id, c.source, s, _excerpt(c.text, text)) for c, s in kept]
        if self.groq_token and self.groq_model:
            from ..llm.groq_client import call_groq
            weak = max(c.score for c in citations) < config.WEAK_EVIDENCE_THRESHOLD
            answer = call_groq(text, citations, self.groq_token, self.groq_model, weak=weak)
            return RAGResult(text, answer, found=True, citations=citations, stages=stages, llm_generated=True)
        lines = ["Sources retrieved (extractive, nothing generated):"]
        lines += [f"- {c.excerpt} [{c.chunk_id}]" for c in citations]
        return RAGResult(text, "\n".join(lines), found=True, citations=citations, stages=stages)
