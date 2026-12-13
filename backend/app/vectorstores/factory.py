"""Select a vector store backend by name. Backends are swappable behind the VectorStore interface."""

from __future__ import annotations

from typing import Any

from .base import VectorStore, VectorStoreConfig

SUPPORTED_BACKENDS = ("memory", "pinecone", "weaviate", "milvus")


def create_vector_store(backend: str, collection_name: str, dimension: int,
                        embedder=None, **options: Any) -> VectorStore:
    backend = backend.lower()
    if backend == "memory":
        from .adapters.memory import InMemoryVectorStore

        return InMemoryVectorStore(VectorStoreConfig(collection_name=collection_name, dimension=dimension), embedder)
    if backend == "pinecone":
        from .adapters.pinecone_store import PineconeConfig, PineconeVectorStore

        return PineconeVectorStore(PineconeConfig(collection_name=collection_name, dimension=dimension, **options), embedder)
    if backend == "weaviate":
        from .adapters.weaviate_store import WeaviateConfig, WeaviateVectorStore

        return WeaviateVectorStore(WeaviateConfig(collection_name=collection_name, dimension=dimension, **options), embedder)
    if backend == "milvus":
        from .adapters.milvus_store import MilvusConfig, MilvusVectorStore

        return MilvusVectorStore(MilvusConfig(collection_name=collection_name, dimension=dimension, **options), embedder)
    raise ValueError(f"unsupported vector backend {backend!r}; choose one of {SUPPORTED_BACKENDS}")
