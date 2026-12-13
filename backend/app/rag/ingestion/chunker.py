"""Document chunking with overlap, preserving source metadata for citations."""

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


def chunk_document(text: str, source: str, max_words: int = 120, overlap_words: int = 20,
                   metadata: Dict[str, Any] | None = None) -> List[Chunk]:
    """Pack sentences into chunks of at most `max_words`, carrying `overlap_words` into the next chunk."""
    if overlap_words >= max_words:
        raise ValueError("overlap_words must be smaller than max_words")
    chunks: List[Chunk] = []
    current: List[str] = []

    def flush() -> None:
        body = " ".join(current).strip()
        if not body:
            return
        digest = hashlib.sha1(f"{source}:{len(chunks)}:{body}".encode()).hexdigest()[:16]
        chunks.append(Chunk(id=f"{source}#{len(chunks)}-{digest}", text=body, source=source,
                            position=len(chunks), metadata={**(metadata or {}), "source": source}))

    for sentence in _split_sentences(text):
        words = sentence.split()
        # Very long sentences are hard-split so no chunk exceeds max_words.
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
