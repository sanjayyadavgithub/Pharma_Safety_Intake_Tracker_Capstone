"""Shared tokenizer. Lot and reference IDs stay single exact tokens."""
from __future__ import annotations

import re

_TOKEN = re.compile(r"lot-\d{5}|ref-\d{4}-\d{4}|[a-z0-9]+", re.ASCII)
ID_TOKEN = re.compile(r"^(lot-\d{5}|ref-\d{4}-\d{4})$", re.ASCII)

STOPWORDS = frozenset(
    "a an and are as at be but by for from has have how i in is it its of on or "
    "that the their there this to was were what when where which who why will with "
    "do does did say says said about me my we you your can could should would tell show".split()
)


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def content_tokens(text: str) -> list[str]:
    return [t for t in tokenize(text) if t not in STOPWORDS]
