"""Weaviate adapter (self-hosted profile) with native hybrid (BM25 + vector) search."""

from __future__ import annotations

import asyncio

import uuid
from typing import Any, Dict, List, Optional

from ..base import HybridSearchMixin, SearchResult, VectorDocument, VectorStore, VectorStoreConfig


class WeaviateConfig(VectorStoreConfig):
    host: str = "localhost"
    http_port: int = 8080
    grpc_port: int = 50051


def _uuid(doc_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, doc_id))


class WeaviateVectorStore(VectorStore, HybridSearchMixin):
    """Weaviate v4 client. Stores `doc_id`, `content` and `metadata_json` properties."""

    def __init__(self, config: WeaviateConfig, embedder=None):
        super().__init__(config)
        self.config: WeaviateConfig = config
        self.embedder = embedder
        self._client = None

    @property
    def _col(self):
        return self._client.collections.get(self.config.collection_name)

    async def initialize(self) -> None:
        import weaviate  # lazy: optional dependency

        self._client = await asyncio.to_thread(lambda: weaviate.connect_to_local(
            host=self.config.host, port=self.config.http_port, grpc_port=self.config.grpc_port
        ))
        if not await asyncio.to_thread(self._client.collections.exists, self.config.collection_name):
            await self.create_collection(self.config.collection_name, self.config.dimension, self.config.metric)
        self._initialized = True

    async def close(self) -> None:
        if self._client:
            await asyncio.to_thread(lambda: self._client.close())
        self._initialized = False

    async def upsert(self, documents: List[VectorDocument], batch_size: int = 100) -> List[str]:
        import json

        def _write() -> None:  # sync SDK batch writer runs off the event loop
            with self._col.batch.fixed_size(batch_size=batch_size) as batch:
                for d in documents:
                    emb = d.embedding if d.embedding is not None else self.embedder.embed(d.content)
                    batch.add_object(
                        uuid=_uuid(d.id),
                        properties={"doc_id": d.id, "content": d.content, "metadata_json": json.dumps(d.metadata), **{
                            k: v for k, v in d.metadata.items() if isinstance(v, (str, int, float, bool))
                        }},
                        vector=emb,
                    )
        await asyncio.to_thread(_write)
        return [d.id for d in documents]

    async def delete(self, ids: List[str]) -> None:
        for i in ids:
            await asyncio.to_thread(lambda: self._col.data.delete_by_id(_uuid(i)))

    def _filter(self, flt: Optional[Dict[str, Any]]):
        if not flt:
            return None
        from weaviate.classes.query import Filter

        parts = [
            Filter.by_property(k).contains_any(list(v)) if isinstance(v, (list, tuple, set))
            else Filter.by_property(k).equal(v)
            for k, v in flt.items()
        ]
        out = parts[0]
        for p in parts[1:]:
            out = out & p
        return out

    @staticmethod
    def _result(obj, score: float) -> SearchResult:
        import json

        p = obj.properties
        doc = VectorDocument(
            id=p["doc_id"], content=p.get("content", ""), metadata=json.loads(p.get("metadata_json") or "{}")
        )
        return SearchResult(document=doc, score=score)

    async def search(self, query_vector, top_k=10, filter=None, include_metadata=True):
        from weaviate.classes.query import MetadataQuery

        res = await asyncio.to_thread(lambda: self._col.query.near_vector(
            near_vector=query_vector, limit=top_k, filters=self._filter(filter),
            return_metadata=MetadataQuery(distance=True),
        ))
        return [self._result(o, 1.0 - (o.metadata.distance or 0.0)) for o in res.objects]

    async def search_by_text(self, query_text, top_k=10, filter=None, include_metadata=True):
        return await self.search(self.embedder.embed(query_text), top_k, filter, include_metadata)

    async def hybrid_search(self, query_text, query_vector, top_k=10, alpha=0.5, filter=None):
        from weaviate.classes.query import MetadataQuery

        res = await asyncio.to_thread(lambda: self._col.query.hybrid(
            query=query_text, vector=query_vector, alpha=alpha, limit=top_k,
            filters=self._filter(filter), return_metadata=MetadataQuery(score=True),
        ))
        return [self._result(o, o.metadata.score or 0.0) for o in res.objects]

    async def get(self, ids: List[str]) -> List[VectorDocument]:
        out = []
        for i in ids:
            obj = await asyncio.to_thread(lambda: self._col.query.fetch_object_by_id(_uuid(i)))
            if obj:
                out.append(self._result(obj, 1.0).document)
        return out

    async def list_collections(self) -> List[str]:
        return await asyncio.to_thread(lambda: list(self._client.collections.list_all().keys()))

    async def create_collection(self, name: str, dimension: int, metric: str = "cosine") -> None:
        from weaviate.classes.config import Configure, DataType, Property, VectorDistances

        distance = {"cosine": VectorDistances.COSINE, "dot_product": VectorDistances.DOT,
                    "euclidean": VectorDistances.L2_SQUARED}[metric]
        await asyncio.to_thread(lambda: self._client.collections.create(
            name=name,
            vectorizer_config=Configure.Vectorizer.none(),
            vector_index_config=Configure.VectorIndex.hnsw(distance_metric=distance),
            properties=[
                Property(name="doc_id", data_type=DataType.TEXT),
                Property(name="content", data_type=DataType.TEXT),
                Property(name="metadata_json", data_type=DataType.TEXT),
            ],
        ))

    async def delete_collection(self, name: str) -> None:
        await asyncio.to_thread(lambda: self._client.collections.delete(name))

    async def count(self, filter=None) -> int:
        return await asyncio.to_thread(lambda: self._col.aggregate.over_all(filters=self._filter(filter), total_count=True).total_count)

    async def health_check(self) -> bool:
        try:
            return await asyncio.to_thread(lambda: bool(self._client and self._client.is_ready()))
        except Exception:
            return False
