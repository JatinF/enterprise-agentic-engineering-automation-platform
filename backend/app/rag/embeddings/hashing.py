"""Embedding providers.

`HashingEmbedder` is deterministic and offline: signed feature hashing over word unigrams and
character trigrams, L2-normalised. It is the default for tests and CI so evaluation results are
reproducible without API keys. Production deployments swap in a model-backed embedder that
implements the same `embed` / `embed_many` interface.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import List, Protocol

TOKEN_RE = re.compile(r"[a-z0-9_]+")


def tokenize(text: str) -> List[str]:
    return TOKEN_RE.findall(text.lower())


class Embedder(Protocol):
    dimension: int

    def embed(self, text: str) -> List[float]: ...

    def embed_many(self, texts: List[str]) -> List[List[float]]: ...


class HashingEmbedder:
    def __init__(self, dimension: int = 384):
        self.dimension = dimension

    def _bucket(self, feature: str) -> tuple[int, float]:
        h = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest(), "big")
        return h % self.dimension, (1.0 if (h >> 63) & 1 else -1.0)

    def embed(self, text: str) -> List[float]:
        vec = [0.0] * self.dimension
        tokens = tokenize(text)
        for tok in tokens:
            idx, sign = self._bucket("w:" + tok)
            vec[idx] += sign
            padded = f"#{tok}#"
            for i in range(len(padded) - 2):
                idx, sign = self._bucket("c:" + padded[i : i + 3])
                vec[idx] += 0.5 * sign
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec] if norm else vec

    def embed_many(self, texts: List[str]) -> List[List[float]]:
        return [self.embed(t) for t in texts]
