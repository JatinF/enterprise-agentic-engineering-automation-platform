"""Knowledge Agent: hybrid RAG over engineering documents with grounded, cited answers."""

from __future__ import annotations

from typing import Any, Dict, Optional

from ...rag.embeddings.hashing import HashingEmbedder, tokenize
from ...rag.pipeline import HybridRAGPipeline
from ...vectorstores.factory import create_vector_store


class KnowledgeAgent:
    name = "knowledge-agent"

    def __init__(self, pipeline: Optional[HybridRAGPipeline] = None, backend: str = "memory"):
        if pipeline is None:
            embedder = HashingEmbedder(384)
            store = create_vector_store(backend, "engineering-knowledge", embedder.dimension, embedder)
            pipeline = HybridRAGPipeline(store, embedder)
        self.pipeline = pipeline

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        op = context.get("operation", "answer")
        if op == "ingest":
            ids = await self.pipeline.ingest(context["text"], context["source"], context.get("metadata"))
            return {"status": "completed", "chunks": len(ids), "chunk_ids": ids}
        if op in ("answer", "retrieve"):
            return await self._answer(context["query"], context.get("top_k", 5),
                                      context.get("mode", "hybrid"), context.get("filter"))
        raise ValueError(f"Unknown operation: {op}")

    async def _answer(self, query: str, top_k: int, mode: str, flt) -> Dict[str, Any]:
        result = await self.pipeline.retrieve(query, top_k=top_k, mode=mode, filter=flt)
        if not result.contexts or result.contexts[0]["score"] <= 0:
            # Refuse rather than hallucinate when nothing relevant was retrieved.
            return {"status": "insufficient_context", "query": query, "answer": None, "citations": [],
                    "message": "No grounded evidence found in the knowledge base."}
        q_terms = set(tokenize(query))
        # Extractive answer: the sentences with highest query-term overlap, each tagged with its citation.
        picked = []
        for cit, ctx in zip(result.citations, result.contexts):
            best = max(ctx["text"].split(". "), key=lambda s: len(q_terms & set(tokenize(s))))
            picked.append(f"{best.strip().rstrip('.')}. [{cit.marker}]")
        return {
            "status": "completed",
            "query": query,
            "answer": " ".join(picked[:3]),
            "citations": [c.__dict__ for c in result.citations],
            "retrieval_mode": mode,
        }
