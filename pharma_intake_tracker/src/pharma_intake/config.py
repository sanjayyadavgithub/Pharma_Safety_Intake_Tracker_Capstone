"""Central constants. Nothing else in the code base hard-codes these values."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOP_DIR = ROOT / "data" / "sops"


def db_path() -> Path:
    return Path(os.environ.get("PHARMA_DB_PATH", ROOT / "data" / "tracker.db"))


# --- Domain ---------------------------------------------------------------
CATEGORIES = ("Suspected Adverse Event", "Product Quality Complaint")
REPORTER_TYPES = ("Consumer", "Healthcare Professional", "Distributor", "Other")
STATUSES = ("New", "In Review", "Closed")
ROLES = ("operator", "reviewer")
DECISIONS = ("approve", "reject")

BATCH_PATTERN = r"^LOT-\d{5}$"
REF_PATTERN = r"^REF-\d{4}-\d{4}$"
ACTOR_ID_PATTERN = r"^[a-z]{2,10}-\d{3}$"
MAX_TEXT_LEN = 5000
MAX_PRODUCT_LEN = 200
MAX_REF_ATTEMPTS = 25

PII_PATTERNS = {
    "email": r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}",
    "phone": r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)",
    "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
    "patient_name": r"\bpatient\s+name\s*[:=]",
    "date_of_birth": r"\b(?:dob|date\s+of\s+birth)\s*[:=]",
}

AUDIT_ACTIONS = (
    "REPORT_CREATED",
    "STATUS_CHANGED",
    "CLOSURE_REQUESTED",
    "CLOSURE_APPROVED",
    "CLOSURE_REJECTED",
    "CIRCUIT_TRIPPED",
    "CIRCUIT_BLOCKED",
)
PENDING_HUMAN_APPROVAL = "PENDING_HUMAN_APPROVAL"

# --- Circuit breaker ------------------------------------------------------
BREAKER_MAX_CONSECUTIVE = 2  # more than 2 consecutive identical invalid calls trips (3rd)

# --- RAG ------------------------------------------------------------------
BM25_K1 = 1.4  # allowed 1.2-1.5
BM25_B = 0.75
CHUNK_TOKENS = 512
CHUNK_OVERLAP = 64
TOP_K = 50
RRF_K = 60
RERANK_THRESHOLD = 0.40
RERANK_MIN_RESULTS = 3
RERANK_MAX_RESULTS = 5
WEAK_EVIDENCE_THRESHOLD = 0.55
EXCERPT_MAX_CHARS = 300
EMBEDDER_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"

# --- Groq LLM ---------------------------------------------------------------
GROQ_MODELS = (
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "qwen/qwen3.8-27b",
)
GROQ_MAX_TOKENS = 512
GROQ_TEMPERATURE = 0.0

# --- Fixed messages -------------------------------------------------------
NO_SOURCES_MESSAGE = "No sufficiently relevant sources found"
REFUSAL_MESSAGE = (
    "This prototype cannot assess causality, recommend medical treatment, determine "
    "regulatory reportability, or make clinical or regulatory decisions. Please consult "
    "qualified pharmacovigilance and medical professionals. I can help with intake, "
    "status tracking and SOP lookups."
)
DISCLAIMER = (
    "Training prototype. Synthetic, fictional data only. No causality, treatment, "
    "reportability or clinical/regulatory decisions are made here."
)
