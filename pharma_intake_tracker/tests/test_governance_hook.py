import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timezone

import pytest

from conftest import REPO_ROOT

HOOK = REPO_ROOT / ".claude" / "hooks" / "log_edit.py"
SETTINGS = REPO_ROOT / ".claude" / "settings.json"
SECRET = "FAKE-DESCRIPTION-TEXT cracked tablet"


@pytest.fixture(scope="module")
def hook():
    spec = importlib.util.spec_from_file_location("log_edit", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def payload():
    return {
        "session_id": "sess-1",
        "tool_name": "Edit",
        "tool_input": {"file_path": "src/app.py", "old_string": SECRET, "new_string": SECRET, "content": SECRET},
        "tool_response": {"output": SECRET},
        "description": SECRET,
    }


def test_settings_registers_posttooluse_hook():
    config = json.loads(SETTINGS.read_text(encoding="utf-8"))
    entries = config["hooks"]["PostToolUse"]
    assert len(entries) == 1
    assert entries[0]["matcher"] == "Edit|Write|MultiEdit|NotebookEdit"
    command = entries[0]["hooks"][0]
    assert command["type"] == "command" and "log_edit.py" in command["command"]


def test_entry_has_only_four_fields_and_no_content(hook):
    entry = hook.build_entry(payload(), now=lambda: datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc))
    assert entry == {
        "ts": "2026-01-02T03:04:05+00:00",
        "tool_name": "Edit",
        "file_path": "src/app.py",
        "session_id": "sess-1",
    }
    assert "FAKE-DESCRIPTION" not in json.dumps(entry)


def test_notebook_path_and_missing_fields(hook):
    entry = hook.build_entry({"tool_name": "NotebookEdit", "tool_input": {"notebook_path": "n.ipynb"}})
    assert entry["file_path"] == "n.ipynb" and entry["session_id"] == ""
    assert hook.build_entry({"tool_input": "garbage"})["file_path"] == ""


def test_same_input_same_line(hook, tmp_path):
    fixed = lambda: datetime(2026, 1, 2, tzinfo=timezone.utc)  # noqa: E731
    first = json.dumps(hook.build_entry(payload(), fixed), sort_keys=True)
    second = json.dumps(hook.build_entry(payload(), fixed), sort_keys=True)
    assert first == second


def test_hook_script_end_to_end_log_is_content_free(tmp_path):
    env = {"CLAUDE_PROJECT_DIR": str(tmp_path), "PATH": ""}
    for _ in range(2):
        done = subprocess.run(
            [sys.executable, str(HOOK)], input=json.dumps(payload()), text=True, env=env, capture_output=True
        )
        assert done.returncode == 0 and done.stdout == ""
    lines = (tmp_path / "logs" / "edit_audit.log").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    for line in lines:
        assert "FAKE-DESCRIPTION" not in line and "cracked" not in line
        assert set(json.loads(line)) == {"ts", "tool_name", "file_path", "session_id"}


def test_bad_stdin_does_not_log_or_fail(tmp_path):
    env = {"CLAUDE_PROJECT_DIR": str(tmp_path), "PATH": ""}
    for bad in ("not json", "[1, 2]", ""):
        done = subprocess.run([sys.executable, str(HOOK)], input=bad, text=True, env=env, capture_output=True)
        assert done.returncode == 0
    assert not (tmp_path / "logs").exists()
