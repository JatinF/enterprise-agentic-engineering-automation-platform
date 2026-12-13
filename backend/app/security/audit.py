"""Append-only audit trail persisted to SQLite (or in-memory SQLite) for governance & compliance."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class AuditEntry(BaseModel):
    id: str = Field(default_factory=lambda: f"aud_{uuid.uuid4().hex[:12]}")
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    actor: str
    tenant_id: str = "default"
    action: str
    resource: str
    outcome: Literal["success", "failure", "denied"] = "success"
    details: Dict[str, Any] = Field(default_factory=dict)


class AuditLogger:
    """Thread-safe SQLite-backed immutable audit trail."""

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
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resource TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    details_json TEXT NOT NULL
                )
                """
            )
            self._conn.commit()

    def record(
        self,
        actor: str,
        action: str,
        resource: str,
        outcome: Literal["success", "failure", "denied"] = "success",
        tenant_id: str = "default",
        details: Optional[Dict[str, Any]] = None,
    ) -> AuditEntry:
        entry = AuditEntry(
            actor=actor,
            tenant_id=tenant_id,
            action=action,
            resource=resource,
            outcome=outcome,
            details=details or {},
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO audit_log (id, timestamp, actor, tenant_id, action, resource, outcome, details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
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
                ),
            )
            self._conn.commit()
        return entry

    def list_entries(
        self,
        tenant_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[AuditEntry]:
        query = "SELECT id, timestamp, actor, tenant_id, action, resource, outcome, details_json FROM audit_log"
        params: List[Any] = []
        if tenant_id:
            query += " WHERE tenant_id = ?"
            params.append(tenant_id)
        query += " ORDER BY timestamp DESC LIMIT ?"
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
