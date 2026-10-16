"""Policy is application code; a model supplies only a bounded signal."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256

from .models import Candidate, Context, Decision, Memory, Outcome, SCOPES, Source, timestamp


def evaluate(candidate: Candidate, raw_decision: dict, sources: dict[str, Source],
             context: Context, now: datetime) -> Outcome:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    now = now.astimezone(timezone.utc)

    def reject(reason: str) -> Outcome:
        return Outcome(candidate.candidate_id, False, reason)

    try:
        decision = Decision.parse(raw_decision)
    except (ValueError, TypeError, KeyError) as exc:
        return reject(f"invalid_decision: {exc}")
    source = sources.get(candidate.source_id)
    if source is None:
        return reject("unknown_source")
    if source.user_id != context.user_id:
        return reject("source_user_mismatch")
    if candidate.evidence not in source.text:
        return reject("evidence_not_in_source")
    if decision.scope == "discard":
        return reject("discard_requested")
    if SCOPES[decision.scope] > SCOPES[source.max_scope]:
        return reject("scope_exceeds_source_envelope")
    if decision.support_probability < 0.90:
        return reject("insufficient_support")
    if decision.scope_probability < 0.85:
        return reject("uncertain_scope")
    if decision.reuse_risk_probability > 0.20:
        return reject("reuse_risk_too_high")
    if source.trip_id is not None and source.trip_id != context.trip_id:
        return reject("source_trip_mismatch")
    if source.session_id is not None and source.session_id != context.session_id:
        return reject("source_session_mismatch")
    if source.max_scope in ("trip", "session") and not source.trip_id:
        return reject("source_missing_trip")
    if source.max_scope == "session" and not source.session_id:
        return reject("source_missing_session")
    scope = decision.scope
    expires = None
    if scope == "trip":
        expires = timestamp(context.trip_ends_at)
    if scope == "session":
        expires = min(timestamp(context.session_ends_at), timestamp(context.trip_ends_at))
    if expires is not None and expires <= now:
        return reject("scope_already_expired")
    material = "\0".join((context.user_id, candidate.candidate_id, candidate.fact,
                          candidate.evidence, candidate.source_id, scope,
                          context.trip_id if scope != "user" else "",
                          context.session_id if scope == "session" else ""))
    memory = Memory(
        memory_id=sha256(material.encode()).hexdigest(), fact=candidate.fact,
        evidence=candidate.evidence, source_id=candidate.source_id,
        user_id=context.user_id, scope=scope,
        trip_id=context.trip_id if scope != "user" else None,
        session_id=context.session_id if scope == "session" else None,
        created_at=now.isoformat(), expires_at=expires.isoformat() if expires else None,
    )
    return Outcome(candidate.candidate_id, True, "accepted", memory)
