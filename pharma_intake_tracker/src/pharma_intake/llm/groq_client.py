"""Stage 5 LLM generation via Groq. Optional — falls back to extractive if disabled."""
from __future__ import annotations

from typing import TYPE_CHECKING

from .. import config

if TYPE_CHECKING:
    from ..rag.pipeline import Citation

_GENERATION_SYSTEM = (
    "You are a pharmacovigilance knowledge assistant for a training system (synthetic data only).\n"
    "Answer ONLY from the numbered context chunks provided in the user message. "
    "Cite chunk IDs inline, e.g. [chunk-sop1-0].\n\n"
    "If the context does not contain enough information, reply exactly:\n"
    '  "Insufficient evidence in the available sources."\n\n'
    "Never assess causality, recommend treatment, or determine regulatory reportability.\n\n"
    "--- Examples ---\n"
    "Context: [chunk-sop1-0] (SOP-001) Operators must log all mandatory fields within 24 hours.\n"
    "Q: What is the intake deadline?\n"
    "A: Operators must log all mandatory fields within 24 hours of receipt [chunk-sop1-0].\n\n"
    "Context: [chunk-sop2-1] (SOP-002) Quality complaints require batch lot verification.\n"
    "Q: What caused the patient's rash?\n"
    "A: Insufficient evidence in the available sources.\n"
    "--- End Examples ---"
)


def call_groq(
    query: str,
    citations: list[Citation],
    groq_token: str,
    model: str,
    weak: bool = False,
) -> str:
    """Generate a grounded answer from reranked context chunks using the Groq API.

    weak=True appends a low-confidence note so the model is more likely to abstain.
    """
    try:
        import groq as _groq
    except ImportError:
        return "[Groq SDK not installed — pip install groq]"

    context = "\n".join(f"[{c.chunk_id}] ({c.source}) {c.excerpt}" for c in citations)
    max_score = max((c.score for c in citations), default=0.0)
    user_msg = f"Context:\n{context}\n\nQuestion: {query}"
    if weak:
        user_msg += (
            f"\n\nNote: retrieved evidence confidence is LOW (max score {max_score:.2f}). "
            "Abstain if the context is insufficient."
        )

    try:
        client = _groq.Groq(api_key=groq_token)
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": _GENERATION_SYSTEM},
                {"role": "user", "content": user_msg},
            ],
            max_tokens=config.GROQ_MAX_TOKENS,
            temperature=config.GROQ_TEMPERATURE,
        )
        return resp.choices[0].message.content.strip()
    except Exception as exc:
        return f"[LLM generation failed: {exc}]"
