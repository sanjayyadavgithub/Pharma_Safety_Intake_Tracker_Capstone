"""Shared fixtures: temp DBs, synthetic actors, fictional payloads, offline guard."""
from __future__ import annotations

import socket
from datetime import date, timedelta
from pathlib import Path

import pytest

from pharma_intake import db
from pharma_intake.schemas import Actor, Role
from pharma_intake.tools import ToolBox

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PROJECT_ROOT.parent  # holds CLAUDE.md, docs/, .claude/
LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}


@pytest.fixture(autouse=True)
def offline_guard(monkeypatch):
    """No network in any test: block every non-loopback socket connect."""
    real_connect = socket.socket.connect

    def guarded(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) else str(address)
        if host not in LOCAL_HOSTS:
            raise AssertionError(f"network access blocked in tests: {host}")
        return real_connect(self, address, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "tracker.db")
    yield connection
    connection.close()


@pytest.fixture
def op() -> Actor:
    return Actor(actor_id="op-001", role=Role.OPERATOR)


@pytest.fixture
def reviewer() -> Actor:
    return Actor(actor_id="rev-001", role=Role.REVIEWER)


@pytest.fixture
def reviewer2() -> Actor:
    return Actor(actor_id="rev-002", role=Role.REVIEWER)


@pytest.fixture
def tools(conn, op) -> ToolBox:
    return ToolBox(conn, op)


@pytest.fixture
def payload():
    """Factory for a valid fictional Product Quality Complaint; override any field."""

    def make(**overrides):
        data = {
            "category": "Product Quality Complaint",
            "product_name": "Product Alpha",
            "batch_id": "LOT-88392",
            "date_received": date.today().isoformat(),
            "reporter_type": "Consumer",
            "description": "Tablet found cracked in blister pack (fictional).",
        }
        data.update(overrides)
        return {k: v for k, v in data.items() if v is not None}

    return make


@pytest.fixture
def ae_payload(payload):
    def make(**overrides):
        base = {
            "category": "Suspected Adverse Event",
            "product_name": "Product Beta",
            "batch_id": "LOT-45120",
            "reporter_type": "Healthcare Professional",
            "description": "Reporter described a reaction after a dose (fictional).",
            "event_description": "Reported difficulty breathing after dose (fictional).",
            "event_onset_date": (date.today() - timedelta(days=1)).isoformat(),
        }
        base.update(overrides)
        return payload(**base)

    return make


def count(conn, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # test-only, fixed names
