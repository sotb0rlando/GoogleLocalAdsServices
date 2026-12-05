"""Small SQLite store that remembers which leads were already pushed to GoHighLevel."""

from __future__ import annotations

import sqlite3
from pathlib import Path


class StateStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS synced_leads (
                   client_key TEXT NOT NULL,
                   lead_id TEXT NOT NULL,
                   contact_id TEXT,
                   status TEXT,
                   credit_state TEXT,
                   conversation_ids TEXT NOT NULL DEFAULT '',
                   synced_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                   PRIMARY KEY (client_key, lead_id)
               )"""
        )
        self._db.commit()

    def get(self, client_key: str, lead_id: str) -> dict | None:
        row = self._db.execute(
            "SELECT contact_id, status, credit_state, conversation_ids FROM synced_leads "
            "WHERE client_key = ? AND lead_id = ?",
            (client_key, lead_id),
        ).fetchone()
        if not row:
            return None
        return {
            "contact_id": row[0],
            "status": row[1],
            "credit_state": row[2],
            "conversation_ids": set(filter(None, row[3].split(","))),
        }

    def save(self, client_key: str, lead_id: str, contact_id: str | None, status: str,
             credit_state: str | None, conversation_ids: set[str]) -> None:
        self._db.execute(
            """INSERT INTO synced_leads
                   (client_key, lead_id, contact_id, status, credit_state, conversation_ids)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT (client_key, lead_id) DO UPDATE SET
                   contact_id = excluded.contact_id,
                   status = excluded.status,
                   credit_state = excluded.credit_state,
                   conversation_ids = excluded.conversation_ids,
                   synced_at = CURRENT_TIMESTAMP""",
            (client_key, lead_id, contact_id, status, credit_state,
             ",".join(sorted(conversation_ids))),
        )
        self._db.commit()

    def close(self) -> None:
        self._db.close()
