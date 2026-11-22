import pytest

from pharma_intake import config, repository
from pharma_intake.errors import validate_model
from pharma_intake.rag import corpus
from pharma_intake.rag.bm25 import BM25
from pharma_intake.rag.chunker import Document
from pharma_intake.rag.pipeline import HybridRAG
from pharma_intake.schemas import IntakeReport


@pytest.fixture
def rag():
    return HybridRAG.from_db(None)  # real fictional SOPs, deterministic fallback models


def test_sops_are_loaded():
    docs = corpus.load_sops()
    assert {d.doc_id for d in docs} >= {"SOP-001_intake_handling", "SOP-002_quality_complaint_triage"}


def test_lot_query_finds_cited_chunk(rag):
    res = rag.query("What does the SOP say about lot LOT-88392?")
    assert res.found and not res.refused
    assert res.citations[0].chunk_id.startswith("SOP-002")
    assert all(c.score >= config.RERANK_THRESHOLD for c in res.citations)
    assert 1 <= len(res.citations) <= config.RERANK_MAX_RESULTS


def test_all_four_stages_exposed(rag):
    res = rag.query("What does the SOP say about lot LOT-88392?")
    assert set(res.stages) == {"bm25", "dense", "rrf", "rerank"}
    assert len(res.stages["bm25"]) <= 50 and len(res.stages["dense"]) <= 50
    assert len(res.stages["rrf"]) <= 100
    assert [c for c, _ in res.stages["rerank"]] == [c.chunk_id for c in res.citations]


def test_semantic_query_matches_synonym_document(rag):
    res = rag.query("difficulty breathing")
    assert res.found and any("SOP-003" in c.chunk_id for c in res.citations)
    assert res.stages["dense"] and res.stages["dense"][0][0].startswith("SOP-003")


def test_term_code_query(rag):
    res = rag.query("Anaphylaxis")
    assert res.found and res.citations[0].chunk_id.startswith("SOP-003")


def test_answer_is_extractive_and_cited(rag):
    res = rag.query("What does the SOP say about lot LOT-88392?")
    lines = res.answer.splitlines()
    assert lines[0].startswith("Sources retrieved") and len(lines) == 1 + len(res.citations)
    by_id = {c.chunk_id: c for c in rag.chunks}
    for line, cite in zip(lines[1:], res.citations):
        assert line == f"- {cite.excerpt} [{cite.chunk_id}]"
        assert cite.excerpt and cite.excerpt in by_id[cite.chunk_id].text  # verbatim, nothing invented


def test_no_relevant_sources(rag):
    res = rag.query("quantum chromodynamics lagrangian renormalisation")
    assert not res.found and res.answer == config.NO_SOURCES_MESSAGE and res.citations == []


def test_stopword_only_query(rag):
    res = rag.query("what is the")
    assert res.answer == config.NO_SOURCES_MESSAGE and res.stages == {}


def test_empty_corpus():
    res = HybridRAG.from_documents([]).query("LOT-88392")
    assert not res.found and res.answer == config.NO_SOURCES_MESSAGE


def test_guardrail_runs_before_retrieval(rag, monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("retrieval must not run for refused queries")

    monkeypatch.setattr(BM25, "search", boom)
    res = rag.query("Did the drug cause this?")
    assert res.refused and res.answer == config.REFUSAL_MESSAGE and not res.citations


def test_saved_reports_join_the_corpus(conn, op, payload):
    ref = repository.create_report(
        conn,
        validate_model(
            IntakeReport,
            payload(batch_id="LOT-77777", description="Foil seal was found torn on arrival (fictional)."),
        ),
        op,
    )
    res = HybridRAG.from_db(conn).query("torn foil seal LOT-77777")
    assert res.found and res.citations[0].chunk_id == f"{ref}#0"
    assert res.citations[0].source == f"Report:{ref}"


def test_long_document_is_chunked_and_still_searchable():
    filler = " ".join(f"filler{i}" for i in range(1500))
    doc = Document("DOC", "S", filler + " unique marker LOT-13579 end")
    rag = HybridRAG.from_documents([doc])
    assert len(rag.chunks) > 2
    assert rag.query("LOT-13579").found
