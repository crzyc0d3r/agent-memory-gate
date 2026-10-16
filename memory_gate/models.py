"""Explicit contracts shared by the gate and persistence layer."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Any

SCOPES = {"user": 2, "trip": 1, "session": 0}


def timestamp(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timestamps must include a timezone")
    return result.astimezone(timezone.utc)


def nonempty(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string")
    return value


@dataclass(frozen=True)
class Context:
    user_id: str
    trip_id: str
    session_id: str
    trip_ends_at: str
    session_ends_at: str

    @classmethod
    def parse(cls, data: dict) -> Context:
        result = cls(**{key: nonempty(data[key], key) for key in cls.__annotations__})
        timestamp(result.trip_ends_at)
        timestamp(result.session_ends_at)
        return result


@dataclass(frozen=True)
class Source:
    source_id: str
    user_id: str
    text: str
    max_scope: str
    trip_id: str | None = None
    session_id: str | None = None

    @classmethod
    def parse(cls, data: dict) -> Source:
        result = cls(**data)
        for key in ("source_id", "user_id", "text"):
            nonempty(getattr(result, key), key)
        if result.max_scope not in SCOPES:
            raise ValueError("unknown source max_scope")
        return result


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    fact: str
    source_id: str
    evidence: str

    @classmethod
    def parse(cls, data: dict) -> Candidate:
        return cls(**{key: nonempty(data[key], key) for key in cls.__annotations__})


@dataclass(frozen=True)
class Decision:
    scope: str
    support_probability: float
    scope_probability: float
    reuse_risk_probability: float

    @classmethod
    def parse(cls, data: dict) -> Decision:
        if not isinstance(data, dict):
            raise ValueError("decision must be an object")
        if data.get("scope") not in {*SCOPES, "discard"}:
            raise ValueError("unknown decision scope")
        values = {}
        for key in ("support_probability", "scope_probability", "reuse_risk_probability"):
            value = data.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"missing or nonnumeric {key}")
            if not isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"invalid {key}")
            values[key] = float(value)
        return cls(scope=data["scope"], **values)


@dataclass(frozen=True)
class Memory:
    memory_id: str
    fact: str
    evidence: str
    source_id: str
    user_id: str
    scope: str
    trip_id: str | None
    session_id: str | None
    created_at: str
    expires_at: str | None

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Outcome:
    candidate_id: str
    accepted: bool
    reason: str
    memory: Memory | None = None

    def as_dict(self) -> dict:
        return asdict(self)
