"""SQLAlchemy ORM models for durable workflow metadata, approvals, changes, and tenant-scoped documents."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Integer, String, Text
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class WorkflowExecutionRow(Base):
    __tablename__ = "workflow_executions"

    execution_id = Column(String(64), primary_key=True)
    thread_id = Column(String(128), nullable=False, index=True)
    workflow = Column(String(128), nullable=False)
    framework = Column(String(32), nullable=False)
    tenant_id = Column(String(64), nullable=False, index=True)
    owner = Column(String(128), nullable=False)
    status = Column(String(32), nullable=False, default="pending")
    payload_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class ApprovalRecordRow(Base):
    __tablename__ = "approval_records"

    approval_id = Column(String(64), primary_key=True)
    execution_id = Column(String(64), nullable=False, index=True)
    tenant_id = Column(String(64), nullable=False, index=True)
    requester = Column(String(128), nullable=False)
    approver = Column(String(128), nullable=True)
    decision = Column(String(32), nullable=False, default="pending")
    comment = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class EngineeringChangeRow(Base):
    __tablename__ = "engineering_changes"

    change_id = Column(String(64), primary_key=True)
    tenant_id = Column(String(64), nullable=False, index=True)
    title = Column(String(256), nullable=False)
    requester = Column(String(128), nullable=False)
    state = Column(String(32), nullable=False, default="draft")
    risk = Column(String(32), nullable=False, default="low")
    components_json = Column(Text, nullable=False, default="[]")
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)


class KnowledgeDocumentRow(Base):
    __tablename__ = "knowledge_documents"

    doc_id = Column(String(64), primary_key=True)
    tenant_id = Column(String(64), nullable=False, index=True)
    source = Column(String(256), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    content_sha256 = Column(String(64), nullable=False)
    fmt = Column(String(32), nullable=False, default="text")
    chunk_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), default=_utcnow, nullable=False)
