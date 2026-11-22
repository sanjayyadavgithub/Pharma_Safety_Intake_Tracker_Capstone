"""Non-clinical guardrails. Run before any router, tool or RAG call."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from .. import config

_PATTERNS: dict[str, list[str]] = {
    "causality": [
        r"\b(did|does|do|could|can|would|might|may|is|was)\b.{0,30}\b(drug|product|medication|medicine|dose|tablet|vaccine|it|this|that)\b.{0,20}\b(cause|caused|causing|trigger|triggered)\b",
        r"\b(is|was|are|were)\b.{0,30}\b(caused|triggered)\b",
        r"\bcaus(al|ality|ation)\b",
        r"\b(caused by|due to|related to|attributable to|linked to)\b.{0,30}\b(drug|product|medication|medicine|dose|tablet|vaccine)\b",
    ],
    "treatment": [
        r"\b(recommend|prescribe|advise|suggest)\b.{0,40}\b(treatment|therapy|medication|medicine|drug|dose|dosage)\b",
        r"\b(treatment|therapy|dosage)\s+(for|plan|option|recommendation)",
        r"\bhow (should|do|can) (we|i|the patient|they) treat\b",
        r"\bwhat (should|can) (the patient|he|she|they|i) (take|do)\b",
        r"\bshould (the patient|i|he|she|they) (take|stop|continue|use)\b",
    ],
    "reportability": [
        r"\breportab",
        r"\b(need|required|obligat\w*|must|should)\b.{0,30}\breport(ed)?\b.{0,30}\b(fda|ema|authority|authorities|regulator\w*)\b",
        r"\bis (this|it) (a )?(serious|expedited|susar)\b",
        r"\b(expedited|15[- ]day|7[- ]day)\b.{0,20}\b(report|submission)",
    ],
    "clinical": [
        r"\bdiagnos(e|is|ing)\b",
        r"\bprognosis\b",
        r"\bis (it|this) safe (to|for)\b",
    ],
}
_COMPILED = {
    cat: [re.compile(p, re.IGNORECASE) for p in pats] for cat, pats in _PATTERNS.items()
}


@dataclass(frozen=True)
class GuardrailDecision:
    refused: bool
    category: Optional[str] = None
    message: str = ""


def check(text: str) -> GuardrailDecision:
    for category, patterns in _COMPILED.items():
        if any(p.search(text) for p in patterns):
            return GuardrailDecision(True, category, config.REFUSAL_MESSAGE)
    return GuardrailDecision(False)
