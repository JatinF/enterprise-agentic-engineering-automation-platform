"""Hybrid RAG pipeline: ingest -> (vector + BM25) retrieve -> RRF fuse -> rerank -> cited context."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..vectorstores.base import VectorDocument, VectorStore
from .embeddings.hashing import Embedder
from .ingestion.chunker import chunk_document
from .reranking.reranker import Reranker, TermOverlapReranker
from .retrieval.bm25 import BM25Index
from .retrieval.fusion import reciprocal_rank_fusion


@dataclass
class Citation:
    marker: str
    chunk_id: str
    source: str
    snippet: str
    score: float


@dataclass
class RetrievalResult:
    query: str
    contexts: List[Dict[str, Any]]
    citations: List[Citation] = field(default_factory=list)
    mode: str = "hybrid"

    def context_block(self) -> str:
        return "\n\n".join(f"[{c.marker}] ({c.source}) {ctx['text']}"
                           for c, ctx in zip(self.citations, self.contexts))


class HybridRAGPipeline:
    def __init__(self, store: VectorStore, embedder: Embedder, reranker: Optional[Reranker] = None,
                 vector_weight: float = 1.0, lexical_weight: float = 1.0):
        self.store = store
        self.embedder = embedder
        self.reranker = reranker or TermOverlapReranker()
        self.bm25 = BM25Index()
        self.vector_weight, self.lexical_weight = vector_weight, lexical_weight
        self._text: Dict[str, Dict[str, Any]] = {}

    async def ingest(self, text: str, source: str, metadata: Optional[Dict[str, Any]] = None,
                     max_words: int = 120, overlap_words: int = 20) -> List[str]:
        chunks = chunk_document(text, source, max_words, overlap_words, metadata)
        docs = [VectorDocument(id=c.id, content=c.text, metadata=c.metadata,
                               embedding=self.embedder.embed(c.text)) for c in chunks]
        await self.store.upsert(docs)
        for c in chunks:
            self.bm25.add(c.id, c.text)
            self._text[c.id] = {"text": c.text, "source": c.source, "metadata": c.metadata}
        return [c.id for c in chunks]

    async def retrieve(self, query: str, top_k: int = 5, mode: str = "hybrid", candidates: int = 20,
                       filter: Optional[Dict[str, Any]] = None, rerank: bool = True) -> RetrievalResult:
        if mode not in ("hybrid", "vector", "lexical"):
            raise ValueError("mode must be hybrid, vector or lexical")
        rankings, weights = [], []
        if mode in ("hybrid", "vector"):
            hits = await self.store.search(self.embedder.embed(query), top_k=candidates, filter=filter)
            for h in hits:  # stores may hold chunks this process did not ingest
                self._text.setdefault(h.document.id, {"text": h.document.content,
                                                      "source": h.document.metadata.get("source", "unknown"),
                                                      "metadata": h.document.metadata})
            rankings.append([h.document.id for h in hits]); weights.append(self.vector_weight)
        if mode in ("hybrid", "lexical"):
            lex = [d for d, _ in self.bm25.search(query, top_k=candidates * 2)
                   if self._passes(d, filter)][:candidates]
            rankings.append(lex); weights.append(self.lexical_weight)

        fused = reciprocal_rank_fusion(rankings, weights=weights)[:candidates]
        if rerank and fused:
            ranked = self.reranker.rerank(query, [(d, self._text[d]["text"]) for d, _ in fused], top_k)
        else:
            ranked = fused[:top_k]

        contexts, citations = [], []
        for i, (doc_id, score) in enumerate(ranked, start=1):
            info = self._text[doc_id]
            contexts.append({"id": doc_id, "text": info["text"], "source": info["source"], "score": score})
            citations.append(Citation(marker=str(i), chunk_id=doc_id, source=info["source"],
                                      snippet=info["text"][:200], score=score))
        return RetrievalResult(query=query, contexts=contexts, citations=citations, mode=mode)

    def _passes(self, doc_id: str, flt: Optional[Dict[str, Any]]) -> bool:
        if not flt:
            return True
        meta = self._text.get(doc_id, {}).get("metadata", {})
        return all((meta.get(k) in v) if isinstance(v, (list, tuple, set)) else meta.get(k) == v
                   for k, v in flt.items())
