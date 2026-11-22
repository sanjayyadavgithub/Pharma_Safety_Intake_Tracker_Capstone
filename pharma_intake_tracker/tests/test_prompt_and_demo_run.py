import subprocess
import sys

from conftest import PROJECT_ROOT
from pharma_intake import config
from pharma_intake.rag.pipeline import Citation
from pharma_intake.rag.prompt import build_generation_prompt


def test_prompt_builder_is_pure_and_cites_chunks():
    cites = [Citation("SOP-001#0", "SOP:SOP-001", 0.9, "Record the lot number.")]
    p = build_generation_prompt("lot handling?", cites)
    assert p == build_generation_prompt("lot handling?", cites)
    assert "[SOP-001#0]" in p and "Record the lot number." in p
    assert config.NO_SOURCES_MESSAGE in p and "causality" in p


def test_demo_run_generates_evidence_without_description_text(tmp_path):
    out = tmp_path / "demo.md"
    subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "data" / "demo_run.py"), str(out)], check=True, timeout=120
    )
    text = out.read_text(encoding="utf-8")
    for needle in ("PENDING_HUMAN_APPROVAL", "CIRCUIT_TRIPPED", "CLOSURE_APPROVED", "rerank"):
        assert needle in text
    assert "cracked" not in text.split("## 7.")[1]  # audit section carries no description text
