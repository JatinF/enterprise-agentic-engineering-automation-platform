"""Pinecone adapter (managed vector database profile)."""

from __future__ import annotations

import asyncio

from typing import Any, Dict, List, Optional

from ..base import SearchResult, VectorDocument, VectorStore, VectorStoreConfig


class PineconeConfig(VectorStoreConfig):
    api_key: str = ""
    cloud: str = "aws"
    region: str = "us-east-1"
    namespace: str = ""


def _to_pinecone_filter(flt: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not flt:
        return None
    return {
        k: {"$in": list(v)} if isinstance(v, (list, tuple, set)) else {"$eq": v}
        for k, v in flt.items()
    }


class PineconeVectorStore(VectorStore):
    """Serverless Pinecone index. Content is stored in metadata under `_content`."""

    def __init__(self, config: PineconeConfig, embedder=None):
        super().__init__(config)
        self.config: PineconeConfig = config
        self.embedder = embedder
        self._client = None
        self._index = None

    async def initialize(self) -> None:
        from pinecone import Pinecone, ServerlessSpec  # lazy: optional dependency

        self._client = Pinecone(api_key=self.config.api_key)
        existing = await asyncio.to_thread(lambda: list(self._client.list_indexes().names()))
        if self.config.collection_name not in existing:
            await asyncio.to_thread(lambda: self._client.create_index(
                name=self.config.collection_name,
                dimension=self.config.dimension,
                metric=self.config.metric,
                spec=ServerlessSpec(cloud=self.config.cloud, region=self.config.region),
            ))
        self._index = await asyncio.to_thread(lambda: self._client.Index(self.config.collection_name))
        self._initialized = True

    async def close(self) -> None:
        self._index = None
        self._initialized = False

    async def upsert(self, documents: List[VectorDocument], batch_size: int = 100) -> List[str]:
        vectors = []
        for d in documents:
            emb = d.embedding if d.embedding is not None else self.embedder.embed(d.content)
            vectors.append({"id": d.id, "values": emb, "metadata": {**d.metadata, "_content": d.content}})
        for i in range(0, len(vectors), batch_size):
            await asyncio.to_thread(lambda: self._index.upsert(vectors=vectors[i : i + batch_size], namespace=self.config.namespace))
        return [d.id for d in documents]

    async def delete(self, ids: List[str]) -> None:
        await asyncio.to_thread(lambda: self._index.delete(ids=ids, namespace=self.config.namespace))

    @staticmethod
    def _doc(match_id: str, values, metadata: Dict[str, Any]) -> VectorDocument:
        meta = dict(metadata or {})
        content = meta.pop("_content", "")
        return VectorDocument(id=match_id, content=content, metadata=meta, embedding=values or None)

    async def search(self, query_vector, top_k=10, filter=None, include_metadata=True):
        res = await asyncio.to_thread(lambda: self._index.query(
            vector=query_vector,
            top_k=top_k,
            filter=_to_pinecone_filter(filter),
            include_metadata=True,
            namespace=self.config.namespace,
        ))
        return [
            SearchResult(document=self._doc(m["id"], m.get("values"), m.get("metadata")), score=m["score"])
            for m in res["matches"]
        ]

    async def search_by_text(self, query_text, top_k=10, filter=None, include_metadata=True):
        return await self.search(self.embedder.embed(query_text), top_k, filter, include_metadata)

    async def get(self, ids: List[str]) -> List[VectorDocument]:
        res = await asyncio.to_thread(lambda: self._index.fetch(ids=ids, namespace=self.config.namespace))
        return [self._doc(k, v.get("values"), v.get("metadata")) for k, v in res["vectors"].items()]

    async def list_collections(self) -> List[str]:
        return await asyncio.to_thread(lambda: list(self._client.list_indexes().names()))

    async def create_collection(self, name: str, dimension: int, metric: str = "cosine") -> None:
        from pinecone import ServerlessSpec

        await asyncio.to_thread(lambda: self._client.create_index(
            name=name, dimension=dimension, metric=metric,
            spec=ServerlessSpec(cloud=self.config.cloud, region=self.config.region),
        ))

    async def delete_collection(self, name: str) -> None:
        await asyncio.to_thread(lambda: self._client.delete_index(name))

    async def count(self, filter=None) -> int:
        stats = await asyncio.to_thread(lambda: self._index.describe_index_stats(filter=_to_pinecone_filter(filter)))
        if self.config.namespace:
            return stats["namespaces"].get(self.config.namespace, {}).get("vector_count", 0)
        return stats["total_vector_count"]

    async def health_check(self) -> bool:
        try:
            await asyncio.to_thread(lambda: self._index.describe_index_stats())
            return True
        except Exception:
            return False
