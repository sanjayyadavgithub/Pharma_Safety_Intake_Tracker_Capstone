"""Split documents into overlapping chunks (word tokens: 512 per chunk, 64 overlap)."""
from __future__ import annotations

from dataclasses import dataclass

from .. import config


@dataclass(frozen=True)
class Document:
    doc_id: str
    source: str
    text: str


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    source: str
    text: str


def chunk_text(
    text: str, size: int = config.CHUNK_TOKENS, overlap: int = config.CHUNK_OVERLAP
) -> list[str]:
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError("chunk size must be positive and larger than the overlap")
    tokens = text.split()
    chunks: list[str] = []
    start = 0
    while start < len(tokens):
        window = tokens[start : start + size]
        chunks.append(" ".join(window))
        if start + size >= len(tokens):
            break
        start += size - overlap
    return chunks


def chunk_documents(
    docs: list[Document], size: int = config.CHUNK_TOKENS, overlap: int = config.CHUNK_OVERLAP
) -> list[Chunk]:
    out: list[Chunk] = []
    for doc in docs:
        for i, piece in enumerate(chunk_text(doc.text, size, overlap)):
            out.append(Chunk(f"{doc.doc_id}#{i}", doc.doc_id, doc.source, piece))
    return out
