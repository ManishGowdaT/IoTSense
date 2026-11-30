"""Small SQLite outbox for reboot-safe, retryable gateway delivery."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from .telemetry import DEVICE_ID, map_firmware_record

MAX_PENDING = 10_000


class OutboxError(RuntimeError):
    """Raised when durable outbox state cannot safely accept the event."""


class TelemetryOutbox:
    def __init__(self, path: str | Path, *, max_pending: int = MAX_PENDING) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.max_pending = max_pending
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    def _initialize(self) -> None:
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS gateway_state (
                    state_key TEXT PRIMARY KEY,
                    integer_value INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO gateway_state(state_key, integer_value)
                    VALUES ('next_backend_sequence', 0);
                INSERT OR IGNORE INTO gateway_state(state_key, integer_value)
                    VALUES ('sequence_initialized', 0);
                CREATE TABLE IF NOT EXISTS telemetry_outbox (
                    backend_sequence INTEGER PRIMARY KEY,
                    source_device TEXT NOT NULL,
                    boot_id TEXT NOT NULL,
                    device_sequence INTEGER NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                    UNIQUE(source_device, boot_id, device_sequence)
                );
                CREATE TABLE IF NOT EXISTS gateway_receipts (
                    source_device TEXT NOT NULL,
                    boot_id TEXT NOT NULL,
                    device_sequence INTEGER NOT NULL,
                    backend_sequence INTEGER NOT NULL UNIQUE,
                    payload_hash TEXT NOT NULL,
                    PRIMARY KEY(source_device, boot_id, device_sequence)
                );
            """)

    def sequence_initialized(self) -> bool:
        with closing(self._connect()) as db:
            row = db.execute("SELECT integer_value FROM gateway_state WHERE state_key='sequence_initialized'").fetchone()
        return bool(row and row[0])

    def enqueue(self, record: dict[str, Any], *, firmware_version: str) -> tuple[int, bool]:
        """Atomically allocate durable API sequence and enqueue one source event.

        Returns (backend_sequence, inserted). Exact source-event replay returns
        its original sequence and is not queued twice. Changed replay is rejected.
        """
        boot_id = record.get("boot_id")
        device_sequence = record.get("sequence")
        if not isinstance(boot_id, str) or isinstance(device_sequence, bool) or not isinstance(device_sequence, int):
            raise OutboxError("source event lacks a valid boot ID or sequence")
        source_hash = hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("""
                SELECT backend_sequence, payload_hash FROM gateway_receipts
                WHERE source_device=? AND boot_id=? AND device_sequence=?
            """, (DEVICE_ID, boot_id, device_sequence)).fetchone()
            if existing is not None:
                if existing["payload_hash"] != source_hash:
                    raise OutboxError("same device boot/sequence was replayed with changed content")
                db.commit()
                return int(existing["backend_sequence"]), False

            count = db.execute("SELECT COUNT(*) FROM telemetry_outbox").fetchone()[0]
            if count >= self.max_pending:
                raise OutboxError("outbox is full; refusing to discard telemetry")
            state = db.execute("SELECT integer_value FROM gateway_state WHERE state_key='next_backend_sequence'").fetchone()
            initialized = db.execute("SELECT integer_value FROM gateway_state WHERE state_key='sequence_initialized'").fetchone()
            if not initialized or not initialized[0]:
                raise OutboxError("sequence baseline has not been synchronized with the API")
            sequence = int(state[0])
            if sequence > 2_147_483_647:
                raise OutboxError("backend sequence range exhausted")
            payload = map_firmware_record(record, gateway_sequence=sequence, firmware_version=firmware_version)
            payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
            db.execute("""
                INSERT INTO telemetry_outbox(backend_sequence, source_device, boot_id, device_sequence, payload_json, payload_hash)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (sequence, DEVICE_ID, boot_id, device_sequence, payload_json, source_hash))
            db.execute("""
                INSERT INTO gateway_receipts(source_device, boot_id, device_sequence, backend_sequence, payload_hash)
                VALUES (?, ?, ?, ?, ?)
            """, (DEVICE_ID, boot_id, device_sequence, sequence, source_hash))
            db.execute("UPDATE gateway_state SET integer_value=? WHERE state_key='next_backend_sequence'", (sequence + 1,))
            db.commit()
            return sequence, True
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize_sequence(self, next_sequence: int) -> None:
        """Seed from the API high-water mark exactly once on a fresh spool."""
        if isinstance(next_sequence, bool) or not isinstance(next_sequence, int) or not 0 <= next_sequence <= 2_147_483_647:
            raise ValueError("next_sequence must fit the backend sequence range")
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            initialized = db.execute("SELECT integer_value FROM gateway_state WHERE state_key='sequence_initialized'").fetchone()
            if initialized and initialized[0]:
                db.commit()
                return
            count = db.execute("SELECT COUNT(*) FROM gateway_receipts").fetchone()[0]
            current = db.execute("SELECT integer_value FROM gateway_state WHERE state_key='next_backend_sequence'").fetchone()[0]
            # Existing local receipt history is authoritative; never reseed it.
            baseline = int(current) if count else max(int(current), next_sequence)
            db.execute("UPDATE gateway_state SET integer_value=? WHERE state_key='next_backend_sequence'", (baseline,))
            db.execute("UPDATE gateway_state SET integer_value=1 WHERE state_key='sequence_initialized'")
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def pending(self, *, limit: int = 100) -> list[dict[str, Any]]:
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        with closing(self._connect()) as db:
            rows = db.execute("""
                SELECT backend_sequence, payload_json, attempts
                FROM telemetry_outbox ORDER BY backend_sequence LIMIT ?
            """, (limit,)).fetchall()
        return [
            {"sequence": int(row["backend_sequence"]), "payload": json.loads(row["payload_json"]),
             "attempts": int(row["attempts"])}
            for row in rows
        ]

    def mark_attempt(self, sequence: int) -> None:
        with closing(self._connect()) as db:
            cursor = db.execute("UPDATE telemetry_outbox SET attempts=attempts+1 WHERE backend_sequence=?", (sequence,))
            if cursor.rowcount != 1:
                raise OutboxError("pending event does not exist")

    def acknowledge(self, sequence: int) -> None:
        with closing(self._connect()) as db:
            cursor = db.execute("DELETE FROM telemetry_outbox WHERE backend_sequence=?", (sequence,))
            if cursor.rowcount != 1:
                raise OutboxError("pending event does not exist")

