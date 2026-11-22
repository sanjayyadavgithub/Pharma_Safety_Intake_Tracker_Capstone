"""Load the two fictional demo reports (and one status transition) for the walkthrough.

Usage: python data/seed.py
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pharma_intake import db  # noqa: E402
from pharma_intake.schemas import Actor, Role  # noqa: E402
from pharma_intake.tools import ToolBox  # noqa: E402


def seed(conn) -> dict[str, str]:
    tools = ToolBox(conn, Actor(actor_id="op-001", role=Role.OPERATOR))
    received = date.today()
    pqc = tools.submit_intake_report(
        {
            "category": "Product Quality Complaint",
            "product_name": "Product Alpha",
            "batch_id": "LOT-88392",
            "date_received": received.isoformat(),
            "reporter_type": "Consumer",
            "description": "Tablet found cracked in blister pack (fictional).",
        }
    )
    ae = tools.submit_intake_report(
        {
            "category": "Suspected Adverse Event",
            "product_name": "Product Beta",
            "batch_id": "LOT-45120",
            "date_received": received.isoformat(),
            "reporter_type": "Healthcare Professional",
            "description": "Reporter described a reaction after a dose (fictional).",
            "event_description": "Reported difficulty breathing after dose (fictional).",
            "event_onset_date": (received - timedelta(days=1)).isoformat(),
        }
    )
    refs = {"pqc": pqc.data.get("ref_id", ""), "ae": ae.data.get("ref_id", "")}
    if refs["pqc"]:
        tools.update_status({"ref_id": refs["pqc"], "to_status": "In Review"})
    return refs


if __name__ == "__main__":
    connection = db.connect()
    print(seed(connection))
