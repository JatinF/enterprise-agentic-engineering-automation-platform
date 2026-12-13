"""Durable SQLAlchemy repository for workflow ownership, execution records, approvals, and document metadata."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from ..config import settings
from .models import ApprovalRecordRow, Base, KnowledgeDocumentRow, WorkflowExecutionRow


class DuplicateExecutionError(ValueError):
    """Raised when a caller attempts to reuse an existing workflow execution_id."""


class PersistenceRepository:
    """Transactional repository backed by SQLAlchemy (PostgreSQL or SQLite)."""

    def __init__(self, database_url: Optional[str] = None) -> None:
        url = database_url or settings.database_url or "sqlite:///:memory:"
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        kwargs: Dict[str, Any] = {"future": True, "connect_args": connect_args}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
        self.database_url = url
        self.engine = create_engine(url, **kwargs)
        Base.metadata.create_all(self.engine)
        self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

    def ping(self) -> bool:
        with self.engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
        return True

    def register_workflow(
        self,
        execution_id: str,
        thread_id: str,
        workflow: str,
        framework: str,
        tenant_id: str,
        owner: str,
        status: str = "running",
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Persist workflow ownership BEFORE execution begins; reject duplicate execution_id."""
        now = datetime.now(timezone.utc)
        row = WorkflowExecutionRow(
            execution_id=execution_id,
            thread_id=thread_id,
            workflow=workflow,
            framework=framework,
            tenant_id=tenant_id,
            owner=owner,
            status=status,
            payload_json=json.dumps(payload or {}, default=str),
            created_at=now,
            updated_at=now,
        )
        with self._session_factory() as session:
            try:
                session.add(row)
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                raise DuplicateExecutionError(f"Execution ID already exists: {execution_id}") from exc
        return self._workflow_to_dict(row)

    def get_workflow(self, execution_id: str) -> Optional[Dict[str, Any]]:
        with self._session_factory() as session:
            row = session.get(WorkflowExecutionRow, execution_id)
            return self._workflow_to_dict(row) if row is not None else None

    def update_workflow_status(
        self,
        execution_id: str,
        status: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> None:
        with self._session_factory() as session:
            row = session.get(WorkflowExecutionRow, execution_id)
            if row is None:
                return
            row.status = status
            if payload is not None:
                row.payload_json = json.dumps(payload, default=str)
            row.updated_at = datetime.now(timezone.utc)
            session.commit()

    def list_workflows(self, tenant_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        with self._session_factory() as session:
            q = session.query(WorkflowExecutionRow)
            if tenant_id:
                q = q.filter(WorkflowExecutionRow.tenant_id == tenant_id)
            rows = q.order_by(WorkflowExecutionRow.created_at.desc()).limit(limit).all()
            return [self._workflow_to_dict(r) for r in rows]

    def record_approval(
        self,
        execution_id: str,
        tenant_id: str,
        requester: str,
        approver: str,
        decision: str,
        comment: Optional[str] = None,
    ) -> str:
        aid = f"appr_{uuid.uuid4().hex[:12]}"
        row = ApprovalRecordRow(
            approval_id=aid,
            execution_id=execution_id,
            tenant_id=tenant_id,
            requester=requester,
            approver=approver,
            decision=decision,
            comment=comment,
            created_at=datetime.now(timezone.utc),
        )
        with self._session_factory() as session:
            session.add(row)
            session.commit()
        return aid

    def record_document_version(
        self,
        tenant_id: str,
        source: str,
        version: int,
        content_sha256: str,
        fmt: str,
        chunk_count: int,
    ) -> str:
        did = f"doc_{uuid.uuid4().hex[:12]}"
        row = KnowledgeDocumentRow(
            doc_id=did,
            tenant_id=tenant_id,
            source=source,
            version=version,
            content_sha256=content_sha256,
            fmt=fmt,
            chunk_count=chunk_count,
            created_at=datetime.now(timezone.utc),
        )
        with self._session_factory() as session:
            session.add(row)
            session.commit()
        return did

    def close(self) -> None:
        self.engine.dispose()

    @staticmethod
    def _workflow_to_dict(row: WorkflowExecutionRow) -> Dict[str, Any]:
        return {
            "execution_id": row.execution_id,
            "thread_id": row.thread_id,
            "workflow": row.workflow,
            "framework": row.framework,
            "tenant_id": row.tenant_id,
            "owner": row.owner,
            "status": row.status,
            "payload": json.loads(row.payload_json or "{}"),
            "created_at": row.created_at.isoformat() if row.created_at else "",
            "updated_at": row.updated_at.isoformat() if row.updated_at else "",
        }


_REPOSITORY: Optional[PersistenceRepository] = None


def get_repository() -> PersistenceRepository:
    global _REPOSITORY
    if _REPOSITORY is None:
        _REPOSITORY = PersistenceRepository()
    return _REPOSITORY


def reset_repository(database_url: Optional[str] = None) -> PersistenceRepository:
    global _REPOSITORY
    if _REPOSITORY is not None:
        _REPOSITORY.close()
    _REPOSITORY = PersistenceRepository(database_url=database_url)
    return _REPOSITORY
