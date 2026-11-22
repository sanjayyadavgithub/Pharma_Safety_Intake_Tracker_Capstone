"""Reference ID generator: REF-<year>-<4 digits>. Uniqueness is enforced by the DB."""
from __future__ import annotations

import secrets
from datetime import date
from typing import Callable, Optional


def new_ref(year: Optional[int] = None, rand: Callable[[int], int] = secrets.randbelow) -> str:
    return f"REF-{year or date.today().year}-{rand(10000):04d}"
