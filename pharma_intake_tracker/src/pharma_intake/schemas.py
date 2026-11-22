"""Pydantic v2 schemas. Strict, ``extra="forbid"``, no patient-identifier fields."""
from __future__ import annotations

import re
from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from . import config

_BATCH_RE = re.compile(config.BATCH_PATTERN, re.ASCII)
_REF_RE = re.compile(config.REF_PATTERN, re.ASCII)
_PII_RES = {name: re.compile(p, re.IGNORECASE) for name, p in config.PII_PATTERNS.items()}


class Category(str, Enum):
    AE = config.CATEGORIES[0]
    PQC = config.CATEGORIES[1]


class ReporterType(str, Enum):
    CONSUMER = config.REPORTER_TYPES[0]
    HCP = config.REPORTER_TYPES[1]
    DISTRIBUTOR = config.REPORTER_TYPES[2]
    OTHER = config.REPORTER_TYPES[3]


class Status(str, Enum):
    NEW = config.STATUSES[0]
    IN_REVIEW = config.STATUSES[1]
    CLOSED = config.STATUSES[2]


class Role(str, Enum):
    OPERATOR = config.ROLES[0]
    REVIEWER = config.ROLES[1]


class Decision(str, Enum):
    APPROVE = config.DECISIONS[0]
    REJECT = config.DECISIONS[1]


def find_pii(text: str) -> list[str]:
    """Names of PII-like patterns found in ``text`` (never the matched text)."""
    return [name for name, rx in _PII_RES.items() if rx.search(text)]


def _no_pii(field: str, value: Optional[str]) -> Optional[str]:
    if value is None:
        return value
    hits = find_pii(value)
    if hits:
        raise ValueError(
            f"{field} contains PII-like content ({', '.join(hits)}); remove personal "
            "identifiers and use synthetic data only"
        )
    return value


class Actor(BaseModel):
    """Synthetic operator id and role only."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    actor_id: str
    role: Role

    @field_validator("actor_id")
    @classmethod
    def _actor_id(cls, v: str) -> str:
        if not re.fullmatch(config.ACTOR_ID_PATTERN, v, re.ASCII):
            raise ValueError("actor_id must be a synthetic id like 'op-001' (letters, dash, 3 digits)")
        return v


class IntakeReport(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category: Category
    product_name: str = Field(min_length=1, max_length=config.MAX_PRODUCT_LEN)
    batch_id: str
    date_received: date
    reporter_type: ReporterType
    description: str = Field(min_length=1, max_length=config.MAX_TEXT_LEN)
    event_description: Optional[str] = Field(
        default=None, max_length=config.MAX_TEXT_LEN, validate_default=True
    )
    event_onset_date: Optional[date] = Field(default=None, validate_default=True)

    @field_validator("event_description", "event_onset_date", mode="before")
    @classmethod
    def _blank_to_none(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("batch_id")
    @classmethod
    def _batch(cls, v: str) -> str:
        if not _BATCH_RE.fullmatch(v):
            raise ValueError(
                "batch_id must match LOT-NNNNN (the prefix LOT- followed by exactly 5 digits, "
                "e.g. LOT-88392)"
            )
        return v

    @field_validator("date_received")
    @classmethod
    def _received_not_future(cls, v: date) -> date:
        if v > date.today():
            raise ValueError("date_received must not be in the future")
        return v

    @field_validator("product_name")
    @classmethod
    def _product_pii(cls, v: str) -> str:
        return _no_pii("product_name", v) or v

    @field_validator("description")
    @classmethod
    def _description_pii(cls, v: str) -> str:
        return _no_pii("description", v) or v

    @field_validator("event_description")
    @classmethod
    def _event_description(cls, v: Optional[str], info: ValidationInfo) -> Optional[str]:
        category = info.data.get("category")
        if category is Category.AE and v is None:
            raise ValueError(
                "event_description is required for a Suspected Adverse Event "
                "(describe the event, without patient identifiers)"
            )
        if category is Category.PQC and v is not None:
            raise ValueError(
                "event_description applies only to a Suspected Adverse Event; "
                "remove it for a Product Quality Complaint"
            )
        return _no_pii("event_description", v)

    @field_validator("event_onset_date")
    @classmethod
    def _event_onset(cls, v: Optional[date], info: ValidationInfo) -> Optional[date]:
        category = info.data.get("category")
        if category is Category.AE and v is None:
            raise ValueError(
                "event_onset_date is required for a Suspected Adverse Event "
                "(the date the event started, on or before date_received)"
            )
        if category is Category.PQC and v is not None:
            raise ValueError(
                "event_onset_date applies only to a Suspected Adverse Event; "
                "remove it for a Product Quality Complaint"
            )
        if v is not None:
            if v > date.today():
                raise ValueError("event_onset_date must not be in the future")
            received = info.data.get("date_received")
            if received is not None and v > received:
                raise ValueError("event_onset_date must be on or before date_received")
        return v


class UpdateStatusArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    ref_id: str
    to_status: Status

    @field_validator("ref_id")
    @classmethod
    def _ref(cls, v: str) -> str:
        if not _REF_RE.fullmatch(v):
            raise ValueError("ref_id must match REF-YYYY-NNNN (e.g. REF-2026-0001)")
        return v


class ReviewClosureArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    ref_id: str
    decision: Decision

    @field_validator("ref_id")
    @classmethod
    def _ref(cls, v: str) -> str:
        if not _REF_RE.fullmatch(v):
            raise ValueError("ref_id must match REF-YYYY-NNNN (e.g. REF-2026-0001)")
        return v
