"""Okapi BM25 lexical index — exact-term matching for part numbers, error codes and signal names."""

from __future__ import annotations

import math
from collections import Counter
from typing import Dict, List, Tuple

from ..embeddings.hashing import tokenize


class BM25Index:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self._tf: Dict[str, Counter] = {}
        self._len: Dict[str, int] = {}
        self._df: Counter = Counter()

    def add(self, doc_id: str, text: str) -> None:
        if doc_id in self._tf:
            self.remove(doc_id)
        tf = Counter(tokenize(text))
        self._tf[doc_id] = tf
        self._len[doc_id] = sum(tf.values())
        self._df.update(tf.keys())

    def remove(self, doc_id: str) -> None:
        tf = self._tf.pop(doc_id, None)
        if tf is None:
            return
        self._len.pop(doc_id, None)
        self._df.subtract(tf.keys())
        self._df += Counter()  # drop zero counts

    def __len__(self) -> int:
        return len(self._tf)

    def search(self, query: str, top_k: int = 10) -> List[Tuple[str, float]]:
        n = len(self._tf)
        if n == 0:
            return []
        avgdl = sum(self._len.values()) / n
        terms = tokenize(query)
        scores: Dict[str, float] = {}
        for term in set(terms):
            df = self._df.get(term, 0)
            if not df:
                continue
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            for doc_id, tf in self._tf.items():
                f = tf.get(term, 0)
                if f:
                    denom = f + self.k1 * (1 - self.b + self.b * self._len[doc_id] / avgdl)
                    scores[doc_id] = scores.get(doc_id, 0.0) + idf * f * (self.k1 + 1) / denom
        return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
