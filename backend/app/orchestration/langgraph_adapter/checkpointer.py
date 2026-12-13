"""Durable checkpointer factory for LangGraph (Memory, SQLite, PostgreSQL)."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from typing import Any, AsyncIterator, Optional, Sequence, Tuple

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver


class AsyncBridgeSqliteSaver(SqliteSaver):
    """SqliteSaver subclass with thread-safe async methods for `ainvoke`/`astream`/`aget_state`."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        super().__init__(conn)
        self._async_lock = threading.Lock()
        self.setup()

    async def aget_tuple(self, config: Any) -> Any:
        def _call() -> Any:
            with self._async_lock:
                return self.get_tuple(config)

        return await asyncio.to_thread(_call)

    async def alist(
        self,
        config: Any,
        *,
        filter: Any = None,
        before: Any = None,
        limit: Optional[int] = None,
    ) -> AsyncIterator[Any]:
        def _call() -> list[Any]:
            with self._async_lock:
                return list(self.list(config, filter=filter, before=before, limit=limit))

        for item in await asyncio.to_thread(_call):
            yield item

    async def aput(self, config: Any, checkpoint: Any, metadata: Any, new_versions: Any) -> Any:
        def _call() -> Any:
            with self._async_lock:
                return self.put(config, checkpoint, metadata, new_versions)

        return await asyncio.to_thread(_call)

    async def aput_writes(
        self,
        config: Any,
        writes: Sequence[Tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        def _call() -> None:
            with self._async_lock:
                self.put_writes(config, writes, task_id, task_path)

        await asyncio.to_thread(_call)

    async def adelete_thread(self, thread_id: str) -> None:
        def _call() -> None:
            with self._async_lock:
                self.delete_thread(thread_id)

        await asyncio.to_thread(_call)


def create_checkpointer(
    backend: str = "memory",
    sqlite_path: str = "siliconforge_checkpoints.db",
    postgres_url: str = "",
) -> Tuple[Any, Optional[Any]]:
    """Create a LangGraph checkpointer and return (checkpointer, closable_resource).

    Supports:
    - 'memory': in-process MemorySaver
    - 'sqlite': durable AsyncBridgeSqliteSaver persisted to disk (survives process restarts)
    - 'postgres': durable PostgresSaver when langgraph-checkpoint-postgres & psycopg are available
    """
    kind = backend.lower()
    if kind == "memory":
        return MemorySaver(), None

    if kind == "sqlite":
        conn = sqlite3.connect(sqlite_path, check_same_thread=False)
        saver = AsyncBridgeSqliteSaver(conn)
        return saver, conn

    if kind == "postgres":
        if not postgres_url:
            raise ValueError("postgres_url is required when checkpointer backend='postgres'")
        try:
            import psycopg
            from langgraph.checkpoint.postgres import PostgresSaver
        except ImportError as exc:  # pragma: no cover - optional runtime dependency
            raise ImportError(
                "PostgreSQL checkpointing requires 'langgraph-checkpoint-postgres' and 'psycopg'."
            ) from exc

        class AsyncBridgePostgresSaver(PostgresSaver):
            """PostgresSaver subclass providing non-blocking async checkpoint methods via asyncio.to_thread."""

            def __init__(self, pg_conn: Any) -> None:
                super().__init__(pg_conn)
                self._pg_lock = threading.Lock()
                self.setup()

            async def aget_tuple(self, config: Any) -> Any:
                def _call() -> Any:
                    with self._pg_lock:
                        return self.get_tuple(config)

                return await asyncio.to_thread(_call)

            async def alist(self, config: Any, *, filter: Any = None, before: Any = None, limit: Optional[int] = None) -> AsyncIterator[Any]:
                def _call() -> list[Any]:
                    with self._pg_lock:
                        return list(self.list(config, filter=filter, before=before, limit=limit))

                for item in await asyncio.to_thread(_call):
                    yield item

            async def aput(self, config: Any, checkpoint: Any, metadata: Any, new_versions: Any) -> Any:
                def _call() -> Any:
                    with self._pg_lock:
                        return self.put(config, checkpoint, metadata, new_versions)

                return await asyncio.to_thread(_call)

            async def aput_writes(self, config: Any, writes: Sequence[Tuple[str, Any]], task_id: str, task_path: str = "") -> None:
                def _call() -> None:
                    with self._pg_lock:
                        self.put_writes(config, writes, task_id, task_path)

                await asyncio.to_thread(_call)

        conn = psycopg.connect(postgres_url, autocommit=True)
        saver = AsyncBridgePostgresSaver(conn)
        return saver, conn

    raise ValueError(f"Unsupported checkpointer backend: {backend!r}; choose memory, sqlite, or postgres")
