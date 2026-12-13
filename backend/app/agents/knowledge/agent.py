"""Knowledge Agent backed by EnterpriseRAGManager and configured VectorStore backend."""

from __future__ import annotations

from typing import Any, Dict, Optional

from ...config import settings
from ...rag.embeddings.hashing import HashingEmbedder
from ...rag.enterprise import EnterpriseRAGManager
from ...rag.pipeline import HybridRAGPipeline
from ...vectorstores.factory import create_vector_store


class KnowledgeAgent:
    name = "knowledge-agent"

    def __init__(
        self,
        pipeline: Optional[HybridRAGPipeline] = None,
        backend: Optional[str] = None,
    ):
        resolved_backend = backend or settings.vector_backend
        if pipeline is None:
            embedder = HashingEmbedder(settings.embedding_dimension)
            store = create_vector_store(
                resolved_backend,
                settings.vector_collection,
                embedder.dimension,
                embedder,
            )
            pipeline = HybridRAGPipeline(store, embedder)
        self.backend = resolved_backend
        self.pipeline = pipeline
        self.rag = EnterpriseRAGManager(pipeline=self.pipeline)

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        op = context.get("operation", "answer")
        tenant_id = str(context.get("tenant_id") or (context.get("metadata") or {}).get("tenant_id") or (context.get("filter") or {}).get("tenant_id") or "default")

        if op == "ingest":
            res = await self.rag.ingest_document(
                source=context["source"],
                raw_content=context["text"],
                tenant_id=tenant_id,
                fmt=context.get("format", "text"),
                metadata=context.get("metadata"),
            )
            return {"status": "completed", **res, "rag_status": res["status"]}

        if op == "delete":
            res = await self.rag.delete_document(source=context["source"], tenant_id=tenant_id)
            return {"status": "completed", **res}

        if op in ("answer", "retrieve"):
            return await self.rag.generative_answer(
                query=context["query"],
                tenant_id=tenant_id,
                top_k=context.get("top_k", 5),
                mode=context.get("mode", "hybrid"),
                extra_filter=context.get("filter"),
            )

        raise ValueError(f"Unknown operation: {op}")
