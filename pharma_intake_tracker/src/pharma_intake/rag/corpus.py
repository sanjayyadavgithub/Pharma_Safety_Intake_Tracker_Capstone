"""Corpus = SOP markdown files + saved report descriptions (fictional)."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from .. import config
from .chunker import Document


def load_sops(sop_dir: Optional[Path] = None) -> list[Document]:
    directory = Path(sop_dir) if sop_dir is not None else config.SOP_DIR
    if not directory.is_dir():
        return []
    return [
        Document(path.stem, f"SOP:{path.name}", path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.md"))
    ]


def load_reports(conn: sqlite3.Connection) -> list[Document]:
    rows = conn.execute(
        "SELECT ref_id, category, product_name, batch_id, description, event_description "
        "FROM reports ORDER BY ref_id"
    )
    docs = []
    for r in rows:
        text = (
            f"{r['ref_id']} {r['category']} product {r['product_name']} batch {r['batch_id']}. "
            f"{r['description']}"
        )
        if r["event_description"]:
            text += f" Event: {r['event_description']}"
        docs.append(Document(r["ref_id"], f"Report:{r['ref_id']}", text))
    return docs


def build_corpus(conn: Optional[sqlite3.Connection], sop_dir: Optional[Path] = None) -> list[Document]:
    docs = load_sops(sop_dir)
    if conn is not None:
        docs += load_reports(conn)
    return docs
