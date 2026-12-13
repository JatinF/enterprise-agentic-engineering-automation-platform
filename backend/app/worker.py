"""Celery background worker entrypoint for siliconforge-ai.

Referenced by docker-compose.yml (`celery -A backend.app.worker:celery_app worker`).
Degrades cleanly when Celery is not installed in lightweight local test environments.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, Dict

REDIS_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/1")
REDIS_RESULT_BACKEND = os.getenv("REDIS_URL", "redis://localhost:6379/0")

try:
    from celery import Celery

    celery_app = Celery(
        "siliconforge",
        broker=REDIS_BROKER_URL,
        backend=REDIS_RESULT_BACKEND,
    )
    celery_app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
    )

    @celery_app.task(name="siliconforge.execute_workflow")
    def execute_workflow_task(workflow: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Execute an orchestration workflow asynchronously inside a Celery worker."""
        from .orchestration import create_orchestrator

        orchestrator = create_orchestrator()
        return asyncio.run(orchestrator.execute(workflow, context))

except ImportError:  # pragma: no cover - optional runtime dependency
    celery_app = None  # type: ignore[assignment]
