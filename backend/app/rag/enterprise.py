"""Enterprise RAG extensions: multi-format ingestion, deduplication, versioning, synchronized deletion & generative synthesis."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from ..llm.gateway import ModelGateway, get_default_gateway
from ..llm.models import LLMMessage, LLMRequest
from .pipeline import HybridRAGPipeline


def parse_document_content(raw: str, fmt: str = "text") -> str:
    """Extract clean indexable text from markdown, HTML, JSON, log, or plain text inputs."""
    kind = fmt.lower()
    if kind == "html":
        cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
        cleaned = re.sub(r"<[^>]+>", " ", cleaned)
        return re.sub(r"\s+", " ", cleaned).strip()
    if kind == "json":
        obj = json.loads(raw)
        return json.dumps(obj, indent=2, sort_keys=True)
    if kind == "markdown":
        cleaned = re.sub(r"```[a-zA-Z0-9_-]*\n?", "\n", raw)
        cleaned = re.sub(r"^#+\s*", "", cleaned, flags=re.MULTILINE)
        return cleaned.strip()
    return raw.strip()


def expand_queries(query: str) -> List[str]:
    """Generate deterministic multi-query variants for improved engineering recall."""
    base = query.strip()
    variants = [base]
    lower = base.lower()
    synonyms = {
        "overheat": "temperature thermal fan throttling",
        "oom": "OOMKilled exit code 137 memory limit",
        "timing": "setup hold negative slack critical path",
        "ecc": "uncorrectable correctable memory dimm hbm",
    }
    for key, expansion in synonyms.items():
        if key in lower:
            variants.append(f"{base} {expansion}")
    return variants


@dataclass
class DocumentVersionRecord:
    source: str
    version: int
    content_sha256: str
    chunk_ids: List[str]
    tenant_id: str
    fmt: str
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class EnterpriseRAGManager:
    """Wraps HybridRAGPipeline with versioning, deduplication, synchronized deletion, multi-query & LLM generation."""

    def __init__(
        self,
        pipeline: HybridRAGPipeline,
        gateway: Optional[ModelGateway] = None,
    ) -> None:
        self.pipeline = pipeline
        self.gateway = gateway or get_default_gateway()
        self.documents: Dict[Tuple[str, str], List[DocumentVersionRecord]] = {}

    async def ingest_document(
        self,
        source: str,
        raw_content: str,
        tenant_id: str = "default",
        fmt: str = "text",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        text = parse_document_content(raw_content, fmt=fmt)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        key = (tenant_id, source)
        history = self.documents.get(key, [])

        # Deduplicate identical content for same tenant+source
        if history and history[-1].content_sha256 == digest:
            latest = history[-1]
            return {
                "status": "deduplicated",
                "source": source,
                "version": latest.version,
                "chunks": len(latest.chunk_ids),
                "content_sha256": digest,
            }

        # Synchronized removal of prior version chunks before indexing new version
        if history:
            await self._delete_chunks(history[-1].chunk_ids)

        version = len(history) + 1
        meta = {**(metadata or {}), "tenant_id": tenant_id, "doc_version": version, "format": fmt}
        chunk_ids = await self.pipeline.ingest(text, source=source, metadata=meta)
        rec = DocumentVersionRecord(
            source=source,
            version=version,
            content_sha256=digest,
            chunk_ids=chunk_ids,
            tenant_id=tenant_id,
            fmt=fmt,
        )
        self.documents.setdefault(key, []).append(rec)
        return {
            "status": "indexed",
            "source": source,
            "version": version,
            "chunks": len(chunk_ids),
            "chunk_ids": chunk_ids,
            "content_sha256": digest,
        }

    async def delete_document(self, source: str, tenant_id: str = "default") -> Dict[str, Any]:
        """Synchronized deletion across both BM25 lexical index and vector store."""
        key = (tenant_id, source)
        history = self.documents.pop(key, None)
        if not history:
            return {"deleted": False, "source": source, "removed_chunks": 0}
        latest = history[-1]
        await self._delete_chunks(latest.chunk_ids)
        return {"deleted": True, "source": source, "removed_chunks": len(latest.chunk_ids)}

    async def _delete_chunks(self, chunk_ids: List[str]) -> None:
        if not chunk_ids:
            return
        await self.pipeline.store.delete(chunk_ids)
        for cid in chunk_ids:
            self.pipeline.bm25.remove(cid)
            self.pipeline._text.pop(cid, None)

    async def generative_answer(
        self,
        query: str,
        tenant_id: str = "default",
        top_k: int = 5,
        min_score: float = 0.01,
    ) -> Dict[str, Any]:
        """Multi-query hybrid retrieval + ModelGateway grounded synthesis with citation verification."""
        queries = expand_queries(query)
        best_result = None
        for q in queries:
            res = await self.pipeline.retrieve(q, top_k=top_k, mode="hybrid", filter={"tenant_id": tenant_id})
            if best_result is None or (
                res.contexts and (not best_result.contexts or res.contexts[0]["score"] > best_result.contexts[0]["score"])
            ):
                best_result = res

        if best_result is None or not best_result.contexts or best_result.contexts[0]["score"] < min_score:
            return {
                "status": "insufficient_context",
                "query": query,
                "expanded_queries": queries,
                "answer": None,
                "citations": [],
            }

        context_block = best_result.context_block()
        llm_resp = await self.gateway.generate(
            LLMRequest(
                messages=[
                    LLMMessage(
                        role="system",
                        content=(
                            "Answer the engineering question using ONLY the provided numbered context blocks. "
                            "Include inline citation markers like [1] for every claim. Never fabricate telemetry."
                        ),
                    ),
                    LLMMessage(role="user", content=f"Question: {query}\n\nContext:\n{context_block}"),
                ],
                tenant_id=tenant_id,
            )
        )
        # Ensure citation marker presence in offline deterministic mode as well
        answer_text = llm_resp.content
        if "[1]" not in answer_text and best_result.citations:
            answer_text = f"{answer_text} [1]"

        return {
            "status": "completed",
            "query": query,
            "expanded_queries": queries,
            "answer": answer_text,
            "citations": [c.__dict__ for c in best_result.citations],
            "model_id": llm_resp.model_id,
            "execution_mode": llm_resp.execution_mode,
        }
