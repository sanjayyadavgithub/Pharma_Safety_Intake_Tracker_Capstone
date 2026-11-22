"""PostToolUse hook: append a content-free edit event to logs/edit_audit.log.

Logs only ts, tool_name, file_path and session_id. Never tool_input content,
descriptions or any other payload field. No model call; plain deterministic code.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

LOG_RELATIVE = Path("logs") / "edit_audit.log"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def build_entry(payload: dict[str, Any], now: Callable[[], datetime] = _utc_now) -> dict[str, str]:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    return {
        "ts": now().isoformat(timespec="seconds"),
        "tool_name": str(payload.get("tool_name", "")),
        "file_path": str(path),
        "session_id": str(payload.get("session_id", "")),
    }


def append_entry(entry: dict[str, str], project_dir: Path) -> Path:
    log_path = project_dir / LOG_RELATIVE
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return log_path


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    project_dir = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
    append_entry(build_entry(payload), project_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
