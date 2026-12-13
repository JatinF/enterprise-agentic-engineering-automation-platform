"""Base vector store interface for the enterprise platform."""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field, ConfigDict
from dataclasses import dataclass


@dataclass
class VectorDocument:
    """Document with vector embedding."""
    id: str
    content: str
    metadata: Dict[str, Any]
    embedding: Optional[List[float]] = None


@dataclass
class SearchResult:
    """Search result with score."""
    document: VectorDocument
    score: float


class VectorStoreConfig(BaseModel):
    """Base configuration for vector stores."""

    collection_name: str = Field(..., description="Collection/index name")
    dimension: int = Field(1536, description="Embedding dimension")
    metric: str = Field("cosine", description="Distance metric: cosine, euclidean, dot_product")

    model_config = ConfigDict(arbitrary_types_allowed=True)


class VectorStore(ABC):
    """Abstract base class for vector store implementations."""

    def __init__(self, config: VectorStoreConfig):
        self.config = config
        self._initialized = False

    @abstractmethod
    async def initialize(self) -> None:
        """Initialize the vector store connection."""
        pass

    @abstractmethod
    async def close(self) -> None:
        """Close the vector store connection."""
        pass

    @abstractmethod
    async def upsert(
        self,
        documents: List[VectorDocument],
        batch_size: int = 100,
    ) -> List[str]:
        """Insert or update documents.

        Returns:
            List of document IDs that were upserted.
        """
        pass

    @abstractmethod
    async def delete(self, ids: List[str]) -> None:
        """Delete documents by IDs."""
        pass

    @abstractmethod
    async def search(
        self,
        query_vector: List[float],
        top_k: int = 10,
        filter: Optional[Dict[str, Any]] = None,
        include_metadata: bool = True,
    ) -> List[SearchResult]:
        """Search for similar vectors.

        Args:
            query_vector: Query embedding vector
            top_k: Number of results to return
            filter: Metadata filter
            include_metadata: Whether to include metadata in results

        Returns:
            List of search results with scores
        """
        pass

    @abstractmethod
    async def search_by_text(
        self,
        query_text: str,
        top_k: int = 10,
        filter: Optional[Dict[str, Any]] = None,
        include_metadata: bool = True,
    ) -> List[SearchResult]:
        """Search by text (requires embedding model)."""
        pass

    @abstractmethod
    async def get(self, ids: List[str]) -> List[VectorDocument]:
        """Get documents by IDs."""
        pass

    @abstractmethod
    async def list_collections(self) -> List[str]:
        """List all collections/indexes."""
        pass

    @abstractmethod
    async def create_collection(self, name: str, dimension: int, metric: str = "cosine") -> None:
        """Create a new collection/index."""
        pass

    @abstractmethod
    async def delete_collection(self, name: str) -> None:
        """Delete a collection/index."""
        pass

    @abstractmethod
    async def count(self, filter: Optional[Dict[str, Any]] = None) -> int:
        """Count documents in collection."""
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """Check if vector store is healthy."""
        pass


class HybridSearchMixin:
    """Mixin for hybrid search (vector + lexical)."""

    @abstractmethod
    async def hybrid_search(
        self,
        query_text: str,
        query_vector: List[float],
        top_k: int = 10,
        alpha: float = 0.5,
        filter: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        """Hybrid search combining vector and lexical search.

        Args:
            query_text: Query text for lexical search
            query_vector: Query vector for semantic search
            top_k: Number of results
            alpha: Weight for vector search (1-alpha for lexical)
            filter: Metadata filter

        Returns:
            List of search results
        """
        pass