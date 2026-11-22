"""Stage 4 hand-off: build the generation prompt from reranked chunks (PDF section 5).

This project has no LLM, so nothing here is called at runtime; answers stay extractive.
The builder is isolated so an LLM could be added later (needs approval, see CLAUDE.md).
"""
from __future__ import annotations

from .. import config
from .pipeline import Citation

SYSTEM_RULES = (
    "Answer ONLY from the numbered context chunks below and cite chunk ids. "
    f"If the context is insufficient, reply exactly: {config.NO_SOURCES_MESSAGE}. "
    "Never assess causality, recommend treatment or determine reportability."
)


def build_generation_prompt(query: str, citations: list[Citation]) -> str:
    """Pure function: query + top 3-5 reranked chunks -> prompt text. No I/O, no model call."""
    context = "\n".join(f"[{c.chunk_id}] ({c.source}) {c.excerpt}" for c in citations)
    return f"{SYSTEM_RULES}\n\nContext:\n{context}\n\nQuestion: {query}\nAnswer:"
