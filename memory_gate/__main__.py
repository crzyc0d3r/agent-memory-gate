"""Run synthetic demonstrations or evaluate application-provided candidates."""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from .gate import evaluate
from .models import Candidate, Context, Source, timestamp
from .store import MemoryStore


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate scoped, evidence-backed memory candidates")
    parser.add_argument("command", choices=["demo", "evaluate", "recall", "purge"])
    parser.add_argument("--input", type=Path, help="Candidate fixture including trusted context and source envelopes")
    parser.add_argument("--db", default=":memory:", help="SQLite path; default is ephemeral")
    parser.add_argument("--now", help="Timezone-aware ISO timestamp; demo defaults to its fixed fixture time")
    parser.add_argument("--export-graphiti", action="store_true", help="Explicitly ingest active user/trip memories to configured Graphiti")
    parser.add_argument("--live-jev", action="store_true", help="Replace fixture decisions with live TypeSafe Jev results")
    args = parser.parse_args()
    if args.live_jev and args.command not in ("demo", "evaluate"):
        parser.error("--live-jev is only available for demo/evaluate")
    if args.export_graphiti and args.command in ("purge", "recall"):
        parser.error("--export-graphiti is only available for demo/evaluate")
    if args.command != "demo" and not args.input:
        parser.error("--input is required for context")
    source_path = args.input or Path(__file__).resolve().parent.parent / "examples" / "travel.json"
    data = json.loads(source_path.read_text(encoding="utf-8"))
    context = Context.parse(data["context"])
    now = timestamp(args.now) if args.now else (timestamp(data["demo_now"]) if args.command == "demo" else datetime.now(timezone.utc))
    store = MemoryStore(args.db)
    try:
        result = {"now": now.isoformat()}
        if args.command in ("demo", "evaluate"):
            sources = {}
            for raw_source in data["sources"]:
                source = Source.parse(raw_source)
                if source.source_id in sources:
                    raise ValueError("duplicate source_id")
                sources[source.source_id] = source
            outcomes = []
            seen = set()
            for raw_candidate in data["candidates"]:
                candidate = Candidate.parse({key: value for key, value in raw_candidate.items() if key != "decision"})
                if candidate.candidate_id in seen:
                    raise ValueError("duplicate candidate_id")
                seen.add(candidate.candidate_id)
                decision = raw_candidate.get("decision", {})
                if args.live_jev:
                    from .jev_adapter import evaluate_live
                    source = sources.get(candidate.source_id)
                    decision = evaluate_live(candidate, source, context) if source else {}
                outcome = evaluate(candidate, decision, sources, context, now)
                outcomes.append(outcome.as_dict())
                if outcome.memory:
                    store.put(outcome.memory)
            result["outcomes"] = outcomes
            if args.export_graphiti:
                from .graphiti_adapter import export_to_graphiti
                result["graphiti_episodes"] = asyncio.run(export_to_graphiti(store, context, now))
        if args.command == "purge":
            result["purged"] = store.purge_expired(now)
        result["active"] = [memory.as_dict() for memory in store.active(context, now)]
        print(json.dumps(result, indent=2))
    finally:
        store.close()


if __name__ == "__main__":
    main()
