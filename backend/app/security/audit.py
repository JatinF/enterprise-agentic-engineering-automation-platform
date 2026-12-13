"""Tamper-evident hash-chained audit trail persisted to SQLite for governance & compliance."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

GENESIS_HASH = "0" * 64


class AuditEntry(BaseModel):
    id: str = Field(default_factory=lambda: f"aud_{uuid.uuid4().hex[:12]}")
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    actor: str
    tenant_id: str = "default"
    action: str
    resource: str
    outcome: Literal["success", "failure", "denied"] = "success"
    details: Dict[str, Any] = Field(default_factory=dict)
    prev_hash: str = GENESIS_HASH
    entry_hash: str = ""


def _compute_entry_hash(entry: AuditEntry) -> str:
    canonical = json.dumps(
        {
            "id": entry.id,
            "timestamp": entry.timestamp,
            "actor": entry.actor,
            "tenant_id": entry.tenant_id,
            "action": entry.action,
            "resource": entry.resource,
            "outcome": entry.outcome,
            "details": entry.details,
            "prev_hash": entry.prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditLogger:
    """Thread-safe SQLite-backed hash-chained tamper-evident audit trail."""

    def __init__(self, sqlite_path: str = ":memory:") -> None:
        self.sqlite_path = sqlite_path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(sqlite_path, check_same_thread=False)
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_log (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT UNIQUE NOT NULL,
                    timestamp TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resource TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL
                )
                """
            )
            self._conn.commit()

    def _last_hash_locked(self) -> str:
        row = self._conn.execute("SELECT entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
        return str(row[0]) if row else GENESIS_HASH

    def record(
        self,
        actor: str,
        action: str,
        resource: str,
        outcome: Literal["success", "failure", "denied"] = "success",
        tenant_id: str = "default",
        details: Optional[Dict[str, Any]] = None,
    ) -> AuditEntry:
        with self._lock:
            prev_hash = self._last_hash_locked()
            entry = AuditEntry(
                actor=actor,
                tenant_id=tenant_id,
                action=action,
                resource=resource,
                outcome=outcome,
                details=details or {},
                prev_hash=prev_hash,
            )
            entry.entry_hash = _compute_entry_hash(entry)
            self._conn.execute(
                """
                INSERT INTO audit_log (id, timestamp, actor, tenant_id, action, resource, outcome, details_json, prev_hash, entry_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.id,
                    entry.timestamp,
                    entry.actor,
                    entry.tenant_id,
                    entry.action,
                    entry.resource,
                    entry.outcome,
                    json.dumps(entry.details, default=str),
                    entry.prev_hash,
                    entry.entry_hash,
                ),
            )
            self._conn.commit()
        return entry

    def verify_chain(self) -> Tuple[bool, Optional[str]]:
        """Cryptographically verify the entire hash chain against tampering."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, timestamp, actor, tenant_id, action, resource, outcome, details_json, prev_hash, entry_hash
                FROM audit_log ORDER BY seq ASC
                """
            ).fetchall()
        expected_prev = GENESIS_HASH
        for r in rows:
            entry = AuditEntry(
                id=r[0],
                timestamp=r[1],
                actor=r[2],
                tenant_id=r[3],
                action=r[4],
                resource=r[5],
                outcome=r[6],
                details=json.loads(r[7]),
                prev_hash=r[8],
                entry_hash=r[9],
            )
            if entry.prev_hash != expected_prev:
                return False, f"Broken prev_hash link at entry {entry.id}"
            recomputed = _compute_entry_hash(entry)
            if entry.entry_hash != recomputed:
                return False, f"Tampered payload hash at entry {entry.id}"
            expected_prev = entry.entry_hash
        return True, None

    def list_entries(
        self,
        tenant_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[AuditEntry]:
        query = (
            "SELECT id, timestamp, actor, tenant_id, action, resource, outcome, details_json, prev_hash, entry_hash "
            "FROM audit_log"
        )
        params: List[Any] = []
        if tenant_id:
            query += " WHERE tenant_id = ?"
            params.append(tenant_id)
        query += " ORDER BY seq DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        return [
            AuditEntry(
                id=r[0],
                timestamp=r[1],
                actor=r[2],
                tenant_id=r[3],
                action=r[4],
                resource=r[5],
                outcome=r[6],
                details=json.loads(r[7]),
                prev_hash=r[8],
                entry_hash=r[9],
            )
            for r in rows
        ]

    def close(self) -> None:
        with self._lock:
            self._conn.close()


_AUDIT_LOGGER: Optional[AuditLogger] = None


def get_audit_logger() -> AuditLogger:
    global _AUDIT_LOGGER
    if _AUDIT_LOGGER is None:
        _AUDIT_LOGGER = AuditLogger(":memory:")
    return _AUDIT_LOGGER


def reset_audit_logger() -> None:
    global _AUDIT_LOGGER
    if _AUDIT_LOGGER is not None:
        _AUDIT_LOGGER.close()
    _AUDIT_LOGGER = None
