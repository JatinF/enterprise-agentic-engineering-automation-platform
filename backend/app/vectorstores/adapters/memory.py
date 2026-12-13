"""In-memory vector store used for tests, local development and benchmarks baselines."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from ..base import SearchResult, VectorDocument, VectorStore, VectorStoreConfig


def _cosine(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def matches_filter(metadata: Dict[str, Any], flt: Optional[Dict[str, Any]]) -> bool:
    """Equality / membership filter shared by adapters that filter client-side."""
    if not flt:
        return True
    for key, expected in flt.items():
        value = metadata.get(key)
        if isinstance(expected, (list, tuple, set)):
            if value not in expected:
                return False
        elif value != expected:
            return False
    return True


class InMemoryVectorStore(VectorStore):
    """Exact (brute-force) cosine search. Deterministic, dependency-free."""

    def __init__(self, config: VectorStoreConfig, embedder=None):
        super().__init__(config)
        self.embedder = embedder
        self._collections: Dict[str, Dict[str, VectorDocument]] = {}

    @property
    def _docs(self) -> Dict[str, VectorDocument]:
        return self._collections.setdefault(self.config.collection_name, {})

    async def initialize(self) -> None:
        self._collections.setdefault(self.config.collection_name, {})
        self._initialized = True

    async def close(self) -> None:
        self._initialized = False

    async def upsert(self, documents: List[VectorDocument], batch_size: int = 100) -> List[str]:
        for doc in documents:
            if doc.embedding is None:
                if self.embedder is None:
                    raise ValueError(f"document {doc.id} has no embedding and no embedder configured")
                doc.embedding = self.embedder.embed(doc.content)
            if len(doc.embedding) != self.config.dimension:
                raise ValueError(
                    f"dimension mismatch for {doc.id}: {len(doc.embedding)} != {self.config.dimension}"
                )
            self._docs[doc.id] = doc
        return [d.id for d in documents]

    async def delete(self, ids: List[str]) -> None:
        for i in ids:
            self._docs.pop(i, None)

    async def search(self, query_vector, top_k=10, filter=None, include_metadata=True):
        scored = [
            SearchResult(document=d, score=_cosine(query_vector, d.embedding or []))
            for d in self._docs.values()
            if matches_filter(d.metadata, filter)
        ]
        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:top_k]

    async def search_by_text(self, query_text, top_k=10, filter=None, include_metadata=True):
        if self.embedder is None:
            raise ValueError("search_by_text requires an embedder")
        return await self.search(self.embedder.embed(query_text), top_k, filter, include_metadata)

    async def get(self, ids: List[str]) -> List[VectorDocument]:
        return [self._docs[i] for i in ids if i in self._docs]

    async def list_collections(self) -> List[str]:
        return list(self._collections)

    async def create_collection(self, name: str, dimension: int, metric: str = "cosine") -> None:
        self._collections.setdefault(name, {})

    async def delete_collection(self, name: str) -> None:
        self._collections.pop(name, None)

    async def count(self, filter=None) -> int:
        return sum(1 for d in self._docs.values() if matches_filter(d.metadata, filter))

    async def health_check(self) -> bool:
        return True
