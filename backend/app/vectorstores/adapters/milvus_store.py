"""Milvus adapter (distributed / large-scale profile)."""

from __future__ import annotations

import asyncio

import json
from typing import Any, Dict, List, Optional

from ..base import SearchResult, VectorDocument, VectorStore, VectorStoreConfig


class MilvusConfig(VectorStoreConfig):
    uri: str = "http://localhost:19530"
    token: str = ""
    index_type: str = "HNSW"


_METRIC = {"cosine": "COSINE", "dot_product": "IP", "euclidean": "L2"}


def _quote(v: Any) -> str:
    return json.dumps(v) if isinstance(v, str) else str(v).lower() if isinstance(v, bool) else str(v)


def to_milvus_expr(flt: Optional[Dict[str, Any]]) -> str:
    """Translate an equality/membership filter into a Milvus boolean expression on the JSON `metadata` field."""
    if not flt:
        return ""
    parts = []
    for k, v in flt.items():
        field = f'metadata["{k}"]'
        if isinstance(v, (list, tuple, set)):
            parts.append(f"{field} in [{', '.join(_quote(x) for x in v)}]")
        else:
            parts.append(f"{field} == {_quote(v)}")
    return " and ".join(parts)


class MilvusVectorStore(VectorStore):
    def __init__(self, config: MilvusConfig, embedder=None):
        super().__init__(config)
        self.config: MilvusConfig = config
        self.embedder = embedder
        self._client = None

    async def initialize(self) -> None:
        from pymilvus import MilvusClient  # lazy: optional dependency

        self._client = await asyncio.to_thread(lambda: MilvusClient(uri=self.config.uri, token=self.config.token or None))
        if not await asyncio.to_thread(self._client.has_collection, self.config.collection_name):
            await self.create_collection(self.config.collection_name, self.config.dimension, self.config.metric)
        self._initialized = True

    async def close(self) -> None:
        if self._client:
            await asyncio.to_thread(lambda: self._client.close())
        self._initialized = False

    async def upsert(self, documents: List[VectorDocument], batch_size: int = 100) -> List[str]:
        rows = [
            {
                "id": d.id,
                "vector": d.embedding if d.embedding is not None else self.embedder.embed(d.content),
                "content": d.content,
                "metadata": d.metadata,
            }
            for d in documents
        ]
        for i in range(0, len(rows), batch_size):
            await asyncio.to_thread(lambda: self._client.upsert(collection_name=self.config.collection_name, data=rows[i : i + batch_size]))
        return [d.id for d in documents]

    async def delete(self, ids: List[str]) -> None:
        await asyncio.to_thread(lambda: self._client.delete(collection_name=self.config.collection_name, ids=ids))

    async def search(self, query_vector, top_k=10, filter=None, include_metadata=True):
        res = await asyncio.to_thread(lambda: self._client.search(
            collection_name=self.config.collection_name,
            data=[query_vector],
            limit=top_k,
            filter=to_milvus_expr(filter),
            output_fields=["content", "metadata"],
        ))
        return [
            SearchResult(
                document=VectorDocument(
                    id=hit["id"], content=hit["entity"].get("content", ""),
                    metadata=hit["entity"].get("metadata") or {},
                ),
                score=hit["distance"],
            )
            for hit in res[0]
        ]

    async def search_by_text(self, query_text, top_k=10, filter=None, include_metadata=True):
        return await self.search(self.embedder.embed(query_text), top_k, filter, include_metadata)

    async def get(self, ids: List[str]) -> List[VectorDocument]:
        rows = await asyncio.to_thread(lambda: self._client.get(collection_name=self.config.collection_name, ids=ids,
                                output_fields=["content", "metadata", "vector"]))
        return [VectorDocument(id=r["id"], content=r["content"], metadata=r["metadata"], embedding=r.get("vector"))
                for r in rows]

    async def list_collections(self) -> List[str]:
        return await asyncio.to_thread(lambda: self._client.list_collections())

    async def create_collection(self, name: str, dimension: int, metric: str = "cosine") -> None:
        from pymilvus import DataType, MilvusClient

        schema = MilvusClient.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.VARCHAR, is_primary=True, max_length=512)
        schema.add_field("vector", DataType.FLOAT_VECTOR, dim=dimension)
        schema.add_field("content", DataType.VARCHAR, max_length=65535)
        schema.add_field("metadata", DataType.JSON)
        index = await asyncio.to_thread(lambda: self._client.prepare_index_params())
        index.add_index(field_name="vector", index_type=self.config.index_type, metric_type=_METRIC[metric])
        await asyncio.to_thread(lambda: self._client.create_collection(collection_name=name, schema=schema, index_params=index))

    async def delete_collection(self, name: str) -> None:
        await asyncio.to_thread(lambda: self._client.drop_collection(name))

    async def count(self, filter=None) -> int:
        res = await asyncio.to_thread(lambda: self._client.query(collection_name=self.config.collection_name,
                                 filter=to_milvus_expr(filter) or 'id != ""', output_fields=["count(*)"]))
        return res[0]["count(*)"]

    async def health_check(self) -> bool:
        try:
            await asyncio.to_thread(lambda: self._client.list_collections())
            return True
        except Exception:
            return False
