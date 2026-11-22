"""Render docs/workflow.png from the workflow in docs/WORKFLOW.md."""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

out = Path(sys.argv[1])

phases = [
    ("Phase I", "Persistent Guidance", "1. CLAUDE.md", "#4C78A8"),
    ("Phase II", "Plan Mode", "2. PLAN.md +\nACCEPTANCE.md", "#72B7B2"),
    ("Phase III", "Incremental Build",
     "3. A Skeleton\n4. B Intake & schemas\n5. C Validation & persistence\n"
     "6. D Dashboard & lifecycle\n7. Agent control plane\n8. Hybrid RAG", "#54A24B"),
    ("Phase IV", "Review Skill", "9. pharma-intake-review\n+ 4 checklists\n-> review-evidence.md", "#F58518"),
    ("Phase V", "Governance Hook", "10. PostToolUse hook\n-> edit_audit.log", "#B279A2"),
    ("Delivery", "Verify & Demo", "11. pytest -q\n12. Demo script\n13. Defense + matrix", "#E45756"),
]

fig, (ax, ax2) = plt.subplots(2, 1, figsize=(16, 10), height_ratios=[1.1, 1])
fig.patch.set_facecolor("white")

# --- Top: project phases
ax.set_xlim(-1, 101)
ax.set_ylim(0, 40)
ax.axis("off")
ax.text(50, 38, "Pharma Safety Intake & Triage Tracker - Project Workflow",
        ha="center", va="center", fontsize=17, fontweight="bold")
w, gap = 14.2, 2.4
for i, (tag, title, body, c) in enumerate(phases):
    x = 1 + i * (w + gap)
    ax.add_patch(FancyBboxPatch((x, 4), w, 28, boxstyle="round,pad=0.2,rounding_size=1.2",
                                fc="#f7f7f7", ec=c, lw=2.5))
    ax.add_patch(FancyBboxPatch((x, 25), w, 7, boxstyle="round,pad=0.2,rounding_size=1.2",
                                fc=c, ec=c))
    ax.text(x + w / 2, 30, tag, ha="center", va="center", color="white", fontsize=11, fontweight="bold")
    ax.text(x + w / 2, 26.8, title, ha="center", va="center", color="white", fontsize=9.5)
    ax.text(x + w / 2, 14.5, body, ha="center", va="center", fontsize=8.6, linespacing=1.6)
    if i < len(phases) - 1:
        ax.annotate("", xy=(x + w + gap - 0.3, 18), xytext=(x + w + 0.3, 18),
                    arrowprops=dict(arrowstyle="-|>", color="#555", lw=2))

# --- Bottom: runtime flow
ax2.set_xlim(-1, 101)
ax2.set_ylim(0, 30)
ax2.axis("off")
ax2.text(50, 28, "Runtime flow - one user message", ha="center", fontsize=14, fontweight="bold")
steps = [
    ("User input", "#888"),
    ("Guardrail\n(no causality /\ntreatment /\nreportability)", "#E45756"),
    ("Router\nDirect | RAG |\nIntake | Status", "#4C78A8"),
    ("Pydantic tool\nvalidation\n(repair or error)", "#72B7B2"),
    ("Circuit breaker\n3rd identical\ninvalid call halts", "#F58518"),
    ("Execute\nworkflow / repo / RAG\nIn Review->Closed\n= HITL approval", "#54A24B"),
    ("Audit row\n(same transaction)\n+ cited response", "#B279A2"),
]
n = len(steps)
bw, bg = 10.8, 3.5
for i, (txt, c) in enumerate(steps):
    x = 1 + i * (bw + bg)
    ax2.add_patch(FancyBboxPatch((x, 16), bw, 8, boxstyle="round,pad=0.2,rounding_size=1",
                                 fc="white", ec=c, lw=2.5))
    ax2.text(x + bw / 2, 20, txt, ha="center", va="center", fontsize=8, linespacing=1.4)
    if i < n - 1:
        ax2.annotate("", xy=(x + bw + bg - 0.2, 20), xytext=(x + bw + 0.2, 20),
                     arrowprops=dict(arrowstyle="-|>", color="#555", lw=2))

# RAG pipeline
ax2.text(50, 11.5, "Hybrid RAG pipeline", ha="center", fontsize=11, fontweight="bold")
rag = ["BM25\ntop-50\n(k1 1.4, b 0.75)", "Dense bi-encoder\ntop-50\n(512/64 chunks)",
       "RRF fusion\nk = 60", "Cross-encoder\nscore >= 0.40", "Top 3-5 chunks\n+ citations"]
rw, rg = 15, 4.5
for i, t in enumerate(rag):
    x = 2 + i * (rw + rg)
    ax2.add_patch(FancyBboxPatch((x, 1), rw, 8, boxstyle="round,pad=0.2,rounding_size=1",
                                 fc="#eef6ee", ec="#54A24B", lw=2))
    ax2.text(x + rw / 2, 5, t, ha="center", va="center", fontsize=8.5, linespacing=1.4)
    if i < len(rag) - 1:
        ax2.annotate("", xy=(x + rw + rg - 0.2, 5), xytext=(x + rw + 0.2, 5),
                     arrowprops=dict(arrowstyle="-|>", color="#555", lw=2))

fig.tight_layout()
fig.savefig(out, dpi=150, facecolor="white")
print(out)
