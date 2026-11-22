import ast
import re
import socket

import pytest

from conftest import PROJECT_ROOT, REPO_ROOT

SRC = PROJECT_ROOT / "src" / "pharma_intake"
FORBIDDEN_IMPORTS = re.compile(
    r"^\s*(import|from)\s+(requests|urllib\.request|http\.client|httpx|aiohttp|socket|smtplib|ftplib|"
    r"openai|anthropic|boto3|google\.cloud|azure|psycopg2|pymysql|pymongo|sentry_sdk)\b",
    re.MULTILINE,
)


def test_offline_guard_blocks_external_connections():
    sock = socket.socket()
    try:
        with pytest.raises(AssertionError, match="network access blocked"):
            sock.connect(("93.184.216.34", 80))
    finally:
        sock.close()


def test_source_has_no_network_or_cloud_imports():
    offenders = [
        str(p.relative_to(SRC)) for p in SRC.rglob("*.py") if FORBIDDEN_IMPORTS.search(p.read_text("utf-8"))
    ]
    assert offenders == []


def test_no_llm_or_telemetry_usage_in_source():
    text = " ".join(p.read_text("utf-8").lower() for p in SRC.rglob("*.py"))
    for word in ("openai", "anthropic", "telemetry", "api_key", "http://", "https://"):
        assert word not in text


def test_sql_is_parameterized_in_repository_and_audit():
    for name in ("repository.py", "audit.py", "workflow.py", "tools.py"):
        code = (SRC / name).read_text("utf-8")
        assert not re.search(r"execute\(\s*f[\"']", code), f"f-string SQL in {name}"
        assert not re.search(r"except\s*:", code), f"bare except in {name}"


def test_no_bare_except_anywhere():
    for path in list(SRC.rglob("*.py")) + [PROJECT_ROOT / "app.py"]:
        assert not re.search(r"except\s*:", path.read_text("utf-8")), path


def test_app_has_no_sql():
    code = (PROJECT_ROOT / "app.py").read_text("utf-8")
    assert not re.search(r"\b(SELECT|INSERT|UPDATE|DELETE)\b\s", code) and "sqlite3" not in code
    assert "patient_name" not in code.lower() and "date of birth" not in code.lower()


def test_rag_constants_live_in_config_only():
    magic = {512, 64, 50, 60, 0.4, 1.4, 0.75}
    for path in [*(SRC / "rag").glob("*.py"), SRC / "tools.py", SRC / "workflow.py"]:
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Constant) and not isinstance(node.value, bool) and node.value in magic:
                allowed = path.name == "dense.py" and node.value == 512  # embedding dimension
                assert allowed, f"{path.name}:{node.lineno} hard-codes {node.value}; use config.py"


# --- governance documents (Phases I, II, IV; defense) ------------------------------------------------
def test_claude_md_has_required_sections():
    text = (REPO_ROOT / "CLAUDE.md").read_text("utf-8")
    for heading in (
        "## 1. Scope boundary", "## 2. Stack", "## 3. Data privacy", "## 4. Domain rules",
        "## 5. Architecture", "## 6. Coding guidelines", "## 7. Testing", "## 8. Workflow",
        "## 9. CLAUDE.md vs skills",
    ):
        assert heading in text


def test_plan_exists_and_has_approval_line():
    plan = (REPO_ROOT / "docs" / "PLAN.md").read_text("utf-8")
    assert "Approved by:" in plan and "## Milestones" in plan


def test_review_skill_structure():
    skill_dir = REPO_ROOT / ".claude" / "skills" / "pharma-intake-review"
    text = (skill_dir / "SKILL.md").read_text("utf-8")
    assert text.startswith("---") and "name: pharma-intake-review" in text and "description:" in text
    for name in ("data-minimization", "error-handling", "auditability", "test-coverage"):
        assert (skill_dir / "checklists" / f"{name}.md").is_file()


def test_defense_has_five_answers():
    text = (REPO_ROOT / "docs" / "DEFENSE.md").read_text("utf-8")
    assert len(re.findall(r"^## [1-5]\. ", text, re.MULTILINE)) == 5


def test_acceptance_rows_are_sequential():
    rows = re.findall(r"^\| (\d+) \|", (REPO_ROOT / "docs" / "ACCEPTANCE.md").read_text("utf-8"), re.MULTILINE)
    assert [int(r) for r in rows] == list(range(1, len(rows) + 1)) and len(rows) == 43


def test_streamlit_telemetry_is_disabled():
    cfg = (PROJECT_ROOT / ".streamlit" / "config.toml").read_text("utf-8")
    assert re.search(r"^gatherUsageStats\s*=\s*false\s*$", cfg, re.MULTILINE)
