"""Circuit breaker: halts repeated identical invalid tool calls (step 5)."""
from __future__ import annotations

from typing import Optional

from .. import config
from ..errors import CircuitOpen


class CircuitBreaker:
    """Trips on the (max_consecutive + 1)-th consecutive failure of one (tool, signature)."""

    def __init__(self, max_consecutive: int = config.BREAKER_MAX_CONSECUTIVE) -> None:
        self.max_consecutive = max_consecutive
        self._last: Optional[tuple[str, str]] = None
        self._count = 0
        self._open: set[str] = set()

    @property
    def consecutive_failures(self) -> int:
        return self._count

    def is_open(self, tool: str) -> bool:
        return tool in self._open

    def check(self, tool: str) -> None:
        if tool in self._open:
            raise CircuitOpen(tool)

    def record_failure(self, tool: str, signature: str) -> bool:
        """Record an invalid call. Returns True only on the call that trips the breaker."""
        key = (tool, signature)
        if key == self._last:
            self._count += 1
        else:
            self._last, self._count = key, 1
        if self._count > self.max_consecutive and tool not in self._open:
            self._open.add(tool)
            return True
        return False

    def record_success(self, tool: str) -> None:
        self._last, self._count = None, 0

    def reset(self, tool: Optional[str] = None) -> None:
        """Human reset: close one tool's breaker (or all) and clear the counter."""
        if tool is None:
            self._open.clear()
        else:
            self._open.discard(tool)
        self._last, self._count = None, 0
