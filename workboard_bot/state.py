from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class DashboardMessage:
    key: str
    channel_id: int
    message_id: int
    updated_at: str


class WorkboardState:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._ensure_schema()

    def load_dashboard(self, key: str = "main") -> DashboardMessage | None:
        with self._connect() as connection:
            row = connection.execute(
                "select key, channel_id, message_id, updated_at from dashboard_messages where key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        return DashboardMessage(
            key=str(row[0]),
            channel_id=int(row[1]),
            message_id=int(row[2]),
            updated_at=str(row[3]),
        )

    def save_dashboard(self, channel_id: int, message_id: int, key: str = "main") -> None:
        updated_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            connection.execute(
                """
                insert into dashboard_messages (key, channel_id, message_id, updated_at)
                values (?, ?, ?, ?)
                on conflict(key) do update set
                    channel_id = excluded.channel_id,
                    message_id = excluded.message_id,
                    updated_at = excluded.updated_at
                """,
                (key, channel_id, message_id, updated_at),
            )

    def _ensure_schema(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """
                create table if not exists dashboard_messages (
                    key text primary key,
                    channel_id integer not null,
                    message_id integer not null,
                    updated_at text not null
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path)

