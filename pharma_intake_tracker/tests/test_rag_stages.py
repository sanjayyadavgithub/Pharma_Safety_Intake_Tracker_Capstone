import numpy as np
import pytest

from pharma_intake import config
from pharma_intake.rag import rrf
from pharma_intake.rag.bm25 import BM25
from pharma_intake.rag.chunker import Chunk, Document, chunk_documents, chunk_text
from pharma_intake.rag.dense import DenseIndex, HashingEmbedder, load_embedder
from pharma_intake.rag.rerank import TokenOverlapReranker, load_reranker, rerank
from pharma_intake.rag.text import content_tokens, tokenize


def chunks_from(*texts: str) -> list[Chunk]:
    return [Chunk(f"d{i}#0", f"d{i}", f"S{i}", t) for i, t in enumerate(texts)]


def test_config_values_match_the_case_study():
    assert 1.2 <= config.BM25_K1 <= 1.5 and config.BM25_B == 0.75
    assert (config.CHUNK_TOKENS, config.CHUNK_OVERLAP) == (512, 64)
    assert config.TOP_K == 50 and config.RRF_K == 60
    assert config.RERANK_THRESHOLD == 0.40
    assert (config.RERANK_MIN_RESULTS, config.RERANK_MAX_RESULTS) == (3, 5)


# --- tokenizer --------------------------------------------------------------------------------
def test_lot_ids_are_single_tokens():
    assert "lot-88392" in tokenize("See LOT-88392 now") and "88392" not in tokenize("See LOT-88392")
    assert content_tokens("What is the") == []


# --- chunker (512 / 64) -----------------------------------------------------------------------------
def test_chunk_size_and_overlap():
    tokens = [f"w{i}" for i in range(1200)]
    pieces = [p.split() for p in chunk_text(" ".join(tokens))]
    assert all(len(p) <= 512 for p in pieces) and len(pieces[0]) == 512
    for prev, nxt in zip(pieces, pieces[1:]):
        assert prev[-64:] == nxt[:64]
    assert pieces[-1][-1] == "w1199"
    assert [p[0] for p in pieces] == ["w0", "w448", "w896"]


def test_chunk_edge_cases():
    assert chunk_text("") == [] and chunk_text("   ") == []
    assert chunk_text("a b c") == ["a b c"]
    assert len(chunk_text(" ".join(["x"] * 512))) == 1
    assert len(chunk_text(" ".join(["x"] * 513))) == 2
    with pytest.raises(ValueError):
        chunk_text("a", size=10, overlap=10)


def test_chunk_documents_ids():
    docs = [Document("SOP-1", "SOP:1", " ".join(["a"] * 600)), Document("SOP-2", "SOP:2", "short")]
    chunks = chunk_documents(docs)
    assert [c.chunk_id for c in chunks] == ["SOP-1#0", "SOP-1#1", "SOP-2#0"]


# --- stage 1: BM25 --------------------------------------------------------------------------------------
def test_bm25_parameters_asserted():
    bm = BM25(chunks_from("a"))
    assert 1.2 <= bm.k1 <= 1.5 and bm.b == 0.75


def test_bm25_exact_lot_and_term_rank_first():
    corpus = chunks_from(
        "General complaint handling steps for tablets and packaging.",
        "Lot review for LOT-88392 fictional cracked tablet.",
        "Lot review for LOT-45120 fictional reaction.",
        "Severe allergic reaction termed Anaphylaxis recorded as reported.",
    )
    bm = BM25(corpus)
    assert bm.search("LOT-88392")[0][0] == "d1#0"
    assert bm.search("Anaphylaxis")[0][0] == "d3#0"
    assert bm.search("LOT-00000") == []


def test_bm25_length_normalisation_prevents_long_doc_dilution():
    short = "anaphylaxis noted"
    long = "anaphylaxis " + " ".join(f"filler{i}" for i in range(300))
    corpus = chunks_from(short, long)
    with_b = BM25(corpus, b=0.75)
    assert with_b.score(["anaphylaxis"], 0) > with_b.score(["anaphylaxis"], 1)
    no_b = BM25(corpus, b=0.0)
    assert no_b.score(["anaphylaxis"], 0) == pytest.approx(no_b.score(["anaphylaxis"], 1))


def test_bm25_term_frequency_saturates():
    corpus = chunks_from("fever " + "x " * 5, "fever " * 10 + "x " * 5, "unrelated words here")
    bm = BM25(corpus)
    once, many = bm.score(["fever"], 0), bm.score(["fever"], 1)
    assert many > once and many < 10 * once


def test_bm25_top_50_limit_and_empty_cases():
    corpus = chunks_from(*[f"fever record {i}" for i in range(80)])
    assert len(BM25(corpus).search("fever")) == 50
    assert BM25([]).search("fever") == []
    assert BM25(corpus).search("what is the") == []


# --- stage 2: dense ---------------------------------------------------------------------------------------
def test_embeddings_are_unit_vectors():
    vecs = HashingEmbedder().encode(["difficulty breathing", "cracked tablet"])
    assert np.allclose(np.linalg.norm(vecs, axis=1), 1.0)


def test_dense_matches_medical_synonyms():
    corpus = chunks_from(
        "Packaging labels are checked at the end of the line.",
        "Reporter recorded dyspnea after the dose.",
        "Warehouse temperature logs are reviewed weekly.",
    )
    hits = DenseIndex(corpus, HashingEmbedder()).search("difficulty breathing")
    assert hits[0][0] == "d1#0" and hits[0][1] > 0


def test_dense_top_50_and_empty():
    corpus = chunks_from(*[f"tablet cracked sample {i}" for i in range(70)])
    assert len(DenseIndex(corpus, HashingEmbedder()).search("cracked tablet")) == 50
    assert DenseIndex([], HashingEmbedder()).search("anything") == []
    assert DenseIndex(corpus, HashingEmbedder()).search("what is the") == []


def test_missing_models_fall_back_with_visible_warning():
    embedder, warning = load_embedder("nonexistent/model-xyz")
    assert isinstance(embedder, HashingEmbedder) and warning and "fallback" in warning
    reranker, warning = load_reranker("nonexistent/model-xyz")
    assert isinstance(reranker, TokenOverlapReranker) and warning and "fallback" in warning


# --- stage 3: RRF ---------------------------------------------------------------------------------------------
def test_rrf_hand_computed_example():
    fused = dict(rrf.fuse([["a", "b", "c"], ["b", "d", "a"]], k=60))
    assert fused["a"] == pytest.approx(1 / 61 + 1 / 63)
    assert fused["b"] == pytest.approx(1 / 62 + 1 / 61)
    assert fused["c"] == pytest.approx(1 / 63) and fused["d"] == pytest.approx(1 / 62)
    assert [i for i, _ in rrf.fuse([["a", "b", "c"], ["b", "d", "a"]])] == ["b", "a", "d", "c"]


def test_rrf_default_k_is_60_and_scale_free():
    assert rrf.fuse([["x"]])[0][1] == pytest.approx(1 / 61)


def test_rrf_doc_in_both_lists_outranks_single_list_top():
    fused = rrf.fuse([["solo", "both"], ["other", "both"]])
    assert [i for i, _ in fused][0] == "both"  # 2/62 beats 1/61


def test_rrf_dedups_and_bounds_pool():
    assert rrf.fuse([["a", "a", "a"]]) == [("a", pytest.approx(1 / 61))]
    pool = rrf.fuse([[f"a{i}" for i in range(50)], [f"b{i}" for i in range(50)]])
    assert len(pool) == 100


def test_rrf_ties_are_deterministic():
    runs = {tuple(rrf.fuse([["y", "x"], ["x", "y"]])) for _ in range(20)}
    assert len(runs) == 1 and [i for i, _ in runs.pop()] == ["x", "y"]


# --- stage 4: rerank ------------------------------------------------------------------------------------------------
class FixedScores:
    def __init__(self, scores):
        self.scores = scores

    def score(self, query, texts):
        return self.scores[: len(texts)]


def pool(n):
    return chunks_from(*[f"text {i}" for i in range(n)])


def test_rerank_drops_below_threshold_and_keeps_boundary():
    kept = rerank("q", pool(4), FixedScores([0.39, 0.40, 0.95, 0.10]))
    assert [(c.chunk_id, s) for c, s in kept] == [("d2#0", 0.95), ("d1#0", 0.40)]


def test_rerank_returns_at_most_five():
    kept = rerank("q", pool(8), FixedScores([0.9, 0.8, 0.7, 0.6, 0.5, 0.45, 0.44, 0.43]))
    assert len(kept) == 5 and [s for _, s in kept] == [0.9, 0.8, 0.7, 0.6, 0.5]


def test_rerank_three_to_five_when_enough_pass():
    for n_pass in (3, 4, 5):
        kept = rerank("q", pool(6), FixedScores([0.9] * n_pass + [0.1] * (6 - n_pass)))
        assert len(kept) == n_pass
    assert len(rerank("q", pool(2), FixedScores([0.9, 0.5]))) == 2  # never padded with weak chunks


def test_rerank_none_pass_and_empty():
    assert rerank("q", pool(3), FixedScores([0.1, 0.2, 0.3])) == []
    assert rerank("q", [], FixedScores([])) == []


def test_fallback_reranker_scores_in_unit_range():
    scores = TokenOverlapReranker().score(
        "difficulty breathing", ["reported dyspnea", "label check", ""]
    )
    assert all(0.0 <= s <= 1.0 for s in scores)
    assert scores[0] >= config.RERANK_THRESHOLD > scores[1]
    assert TokenOverlapReranker().score("what is the", ["x"]) == [0.0]
