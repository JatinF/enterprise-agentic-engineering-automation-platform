"""Document chunking with overlap and tenant-namespaced deterministic chunk identifiers."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class Chunk:
    id: str
    text: str
    source: str
    position: int
    metadata: Dict[str, Any] = field(default_factory=dict)


def _split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n{2,}", text.strip())
    return [p.strip() for p in parts if p.strip()]


def chunk_document(
    text: str,
    source: str,
    max_words: int = 120,
    overlap_words: int = 20,
    metadata: Dict[str, Any] | None = None,
) -> List[Chunk]:
    """Pack sentences into chunks of at most `max_words` with tenant-isolated chunk IDs."""
    if overlap_words >= max_words:
        raise ValueError("overlap_words must be smaller than max_words")
    meta = dict(metadata or {})
    tenant_id = str(meta.get("tenant_id", "default"))
    chunks: List[Chunk] = []
    current: List[str] = []

    def flush() -> None:
        body = " ".join(current).strip()
        if not body:
            return
        pos = len(chunks)
        # Tenant identity participates directly in hash & ID so identical docs across tenants never collide
        digest = hashlib.sha256(f"{tenant_id}:{source}:{pos}:{body}".encode("utf-8")).hexdigest()[:16]
        chunk_id = f"{tenant_id}:{source}#{pos}-{digest}"
        chunks.append(
            Chunk(
                id=chunk_id,
                text=body,
                source=source,
                position=pos,
                metadata={**meta, "source": source, "tenant_id": tenant_id},
            )
        )

    for sentence in _split_sentences(text):
        words = sentence.split()
        while len(words) > max_words:
            if current:
                flush()
                current = []
            current = words[:max_words]
            flush()
            current = words[max_words - overlap_words : max_words]
            words = words[max_words:]
        if len(current) + len(words) > max_words and current:
            flush()
            current = current[-overlap_words:] if overlap_words else []
        current.extend(words)
    flush()
    return chunks
