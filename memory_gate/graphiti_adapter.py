"""Optional ingestion through documented Graphiti public methods."""
from __future__ import annotations

import json
import os
from datetime import datetime
from hashlib import sha256

from .models import Context, Memory, timestamp
from .store import MemoryStore


def namespace(memory: Memory) -> str:
    # Hash a structured tuple, so punctuation inside an identifier cannot collide.
    scope_key = [memory.user_id, memory.scope, memory.trip_id]
    return "memory_" + sha256(json.dumps(scope_key).encode()).hexdigest()


async def export_active(client, store: MemoryStore, context: Context, now: datetime,
                        episode_type) -> int:
    exported = 0
    for memory in store.active(context, now):
        if memory.scope == "session":
            continue
        await client.add_episode(
            name=memory.memory_id,
            episode_body=json.dumps(memory.as_dict()),
            source=episode_type,
            source_description=f"approved memory; source={memory.source_id}; scope={memory.scope}",
            reference_time=timestamp(memory.created_at),
            group_id=namespace(memory),
        )
        exported += 1
    return exported


async def export_to_graphiti(store: MemoryStore, context: Context, now: datetime) -> int:
    from graphiti_core import Graphiti
    from graphiti_core.nodes import EpisodeType

    client = Graphiti(os.environ["NEO4J_URI"], os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    try:
        await client.build_indices_and_constraints()
        return await export_active(client, store, context, now, EpisodeType.json)
    finally:
        await client.close()
