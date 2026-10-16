"""SQLite persistence with mandatory owner, scope and expiry filtering."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from .models import Context, Memory, timestamp


class MemoryStore:
    def __init__(self, path: str = ":memory:"):
        self.connection = sqlite3.connect(path)
        self.connection.execute("CREATE TABLE IF NOT EXISTS memories (id TEXT PRIMARY KEY, body TEXT NOT NULL)")

    def close(self) -> None:
        self.connection.close()

    def put(self, memory: Memory) -> None:
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO memories VALUES (?, ?)",
                                    (memory.memory_id, json.dumps(memory.as_dict())))

    def active(self, context: Context, now: datetime) -> list[Memory]:
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        result = []
        for (body,) in self.connection.execute("SELECT body FROM memories ORDER BY id"):
            memory = Memory(**json.loads(body))
            if memory.user_id != context.user_id:
                continue
            if memory.expires_at and timestamp(memory.expires_at) <= now:
                continue
            if memory.scope in ("trip", "session") and memory.trip_id != context.trip_id:
                continue
            if memory.scope == "session" and memory.session_id != context.session_id:
                continue
            result.append(memory)
        return result

    def purge_expired(self, now: datetime) -> int:
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        expired = [identifier for identifier, body in self.connection.execute("SELECT id, body FROM memories")
                   if (expiry := json.loads(body)["expires_at"]) and timestamp(expiry) <= now]
        with self.connection:
            self.connection.executemany("DELETE FROM memories WHERE id = ?", ((item,) for item in expired))
        return len(expired)
