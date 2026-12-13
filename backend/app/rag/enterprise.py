"""Enterprise RAG manager: multi-format ingestion, deduplication, versioning, synchronized deletion,
multi-query RRF fusion, and claim-level evidence attribution without fabricated citations.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from ..llm.gateway import ModelGateway, get_default_gateway
from ..llm.models import LLMMessage, LLMRequest
from .embeddings.hashing import tokenize
from .pipeline import Citation, HybridRAGPipeline, RetrievalResult
from .retrieval.fusion import reciprocal_rank_fusion

_STOP_WORDS = {
    "the", "a", "an", "of", "to", "in", "is", "and", "or", "for", "on", "with", "by", "be", "it", "this", "that", "are",
}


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
    """Generate multi-query variants for engineering terminology recall."""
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


def attribute_claims(
    answer_text: str,
    contexts: List[Dict[str, Any]],
    citations: List[Citation],
    min_overlap: float = 0.45,
) -> Dict[str, Any]:
    """Verify each claim sentence against retrieved evidence chunks without fabricating citations.

    Returns supported claims with matched citation markers, unsupported claims, and support ratio.
    """
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\[\d+\]", "", answer_text)) if s.strip()]
    if not sentences:
        return {"supported_claims": [], "unsupported_claims": [], "support_ratio": 0.0, "attributed_answer": None}

    ctx_token_sets = [
        (cit.marker, set(w for w in tokenize(ctx["text"]) if w not in _STOP_WORDS))
        for cit, ctx in zip(citations, contexts)
    ]

    supported: List[Dict[str, Any]] = []
    unsupported: List[str] = []
    attributed_sentences: List[str] = []

    for sentence in sentences:
        words = [w for w in tokenize(sentence) if w not in _STOP_WORDS]
        if not words:
            continue
        best_marker = None
        best_ratio = 0.0
        for marker, ctx_words in ctx_token_sets:
            ratio = sum(1 for w in words if w in ctx_words) / len(words)
            if ratio > best_ratio:
                best_ratio = ratio
                best_marker = marker
        if best_marker is not None and best_ratio >= min_overlap:
            supported.append({"claim": sentence, "citation": best_marker, "support_score": round(best_ratio, 4)})
            attributed_sentences.append(f"{sentence.rstrip('.')} [{best_marker}].")
        else:
            unsupported.append(sentence)

    total = len(supported) + len(unsupported)
    support_ratio = round(len(supported) / total, 4) if total else 0.0
    return {
        "supported_claims": supported,
        "unsupported_claims": unsupported,
        "support_ratio": support_ratio,
        "attributed_answer": " ".join(attributed_sentences) if attributed_sentences else None,
    }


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
    """Enterprise RAG layer with tenant-isolated versioning, deduplication, synchronized deletion,
    multi-query RRF fusion, and claim-level evidence attribution.
    """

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

        if history and history[-1].content_sha256 == digest:
            latest = history[-1]
            return {
                "status": "deduplicated",
                "source": source,
                "tenant_id": tenant_id,
                "version": latest.version,
                "chunks": len(latest.chunk_ids),
                "chunk_ids": list(latest.chunk_ids),
                "content_sha256": digest,
            }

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
            "tenant_id": tenant_id,
            "version": version,
            "chunks": len(chunk_ids),
            "chunk_ids": chunk_ids,
            "content_sha256": digest,
        }

    async def delete_document(self, source: str, tenant_id: str = "default") -> Dict[str, Any]:
        """Synchronized tenant-scoped deletion across both BM25 lexical index and vector store."""
        key = (tenant_id, source)
        history = self.documents.pop(key, None)
        if not history:
            return {"deleted": False, "source": source, "tenant_id": tenant_id, "removed_chunks": 0}
        latest = history[-1]
        await self._delete_chunks(latest.chunk_ids)
        return {
            "deleted": True,
            "source": source,
            "tenant_id": tenant_id,
            "removed_chunks": len(latest.chunk_ids),
        }

    async def _delete_chunks(self, chunk_ids: List[str]) -> None:
        if not chunk_ids:
            return
        await self.pipeline.store.delete(chunk_ids)
        for cid in chunk_ids:
            self.pipeline.bm25.remove(cid)
            self.pipeline._text.pop(cid, None)

    async def multi_query_retrieve(
        self,
        query: str,
        tenant_id: str = "default",
        top_k: int = 5,
        mode: str = "hybrid",
        extra_filter: Optional[Dict[str, Any]] = None,
    ) -> Tuple[RetrievalResult, List[str]]:
        """Execute multi-query retrieval and fuse rankings via Reciprocal Rank Fusion."""
        queries = expand_queries(query)
        flt = {**(extra_filter or {}), "tenant_id": tenant_id}
        per_query_rankings: List[List[str]] = []
        chunk_lookup: Dict[str, Dict[str, Any]] = {}

        for q in queries:
            res = await self.pipeline.retrieve(q, top_k=top_k * 2, mode=mode, filter=flt)
            positive_hits = [c for c in res.contexts if c["score"] > 0]
            if positive_hits:
                per_query_rankings.append([c["id"] for c in positive_hits])
                for c in positive_hits:
                    if c["id"] not in chunk_lookup or c["score"] > chunk_lookup[c["id"]]["score"]:
                        chunk_lookup[c["id"]] = c

        if not per_query_rankings:
            return RetrievalResult(query=query, contexts=[], citations=[], mode=mode), queries

        fused = reciprocal_rank_fusion(per_query_rankings)[:top_k]
        contexts: List[Dict[str, Any]] = []
        citations: List[Citation] = []
        for idx, (cid, _rrf_score) in enumerate(fused, start=1):
            info = chunk_lookup[cid]
            effective_score = info["score"]
            contexts.append({**info, "score": effective_score})
            citations.append(
                Citation(
                    marker=str(idx),
                    chunk_id=cid,
                    source=info["source"],
                    snippet=info["text"][:200],
                    score=effective_score,
                )
            )
        return RetrievalResult(query=query, contexts=contexts, citations=citations, mode=mode), queries

    async def generative_answer(
        self,
        query: str,
        tenant_id: str = "default",
        top_k: int = 5,
        mode: str = "hybrid",
        extra_filter: Optional[Dict[str, Any]] = None,
        min_score: float = 0.01,
        use_llm_synthesis: bool = True,
    ) -> Dict[str, Any]:
        """Multi-query hybrid retrieval + evidence-grounded synthesis with claim-level attribution.

        Never fabricates citations: abstains with `status="insufficient_context"` when retrieved
        documents do not support the claims.
        """
        retrieval, queries = await self.multi_query_retrieve(
            query=query,
            tenant_id=tenant_id,
            top_k=top_k,
            mode=mode,
            extra_filter=extra_filter,
        )
        if not retrieval.contexts or retrieval.contexts[0]["score"] < min_score:
            return {
                "status": "insufficient_context",
                "query": query,
                "expanded_queries": queries,
                "answer": None,
                "citations": [],
                "attribution": {"supported_claims": [], "unsupported_claims": [], "support_ratio": 0.0},
            }

        q_terms = set(w for w in tokenize(query) if w not in _STOP_WORDS)
        extractive_sentences: List[str] = []
        for ctx in retrieval.contexts[:3]:
            best = max(ctx["text"].split(". "), key=lambda s: len(q_terms & set(tokenize(s))))
            if best.strip():
                extractive_sentences.append(best.strip().rstrip(".") + ".")
        candidate_text = " ".join(extractive_sentences)

        model_id = "extractive-local"
        execution_mode = "offline_deterministic"

        if use_llm_synthesis and self.gateway.llm_mode == "live":
            llm_resp = await self.gateway.generate(
                LLMRequest(
                    messages=[
                        LLMMessage(
                            role="system",
                            content=(
                                "Answer strictly from the provided numbered evidence blocks. "
                                "Do not extrapolate or invent facts not present in the evidence."
                            ),
                        ),
                        LLMMessage(role="user", content=f"Question: {query}\n\nEvidence:\n{retrieval.context_block()}"),
                    ],
                    tenant_id=tenant_id,
                )
            )
            candidate_text = llm_resp.content
            model_id = llm_resp.model_id
            execution_mode = llm_resp.execution_mode

        attribution = attribute_claims(candidate_text, retrieval.contexts, retrieval.citations)
        if not attribution["supported_claims"]:
            return {
                "status": "insufficient_context",
                "query": query,
                "expanded_queries": queries,
                "answer": None,
                "citations": [],
                "attribution": attribution,
                "message": "Abstained: no claims could be grounded in retrieved evidence.",
            }

        return {
            "status": "completed",
            "query": query,
            "expanded_queries": queries,
            "answer": attribution["attributed_answer"],
            "citations": [c.__dict__ for c in retrieval.citations],
            "attribution": {
                "supported_claims": attribution["supported_claims"],
                "unsupported_claims": attribution["unsupported_claims"],
                "support_ratio": attribution["support_ratio"],
            },
            "retrieval_mode": mode,
            "model_id": model_id,
            "execution_mode": execution_mode,
        }
