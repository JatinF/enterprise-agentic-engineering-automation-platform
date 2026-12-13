"""Rerankers. `TermOverlapReranker` is a deterministic stand-in for a cross-encoder."""

from __future__ import annotations

from typing import List, Protocol, Tuple

from ..embeddings.hashing import tokenize


class Reranker(Protocol):
    def rerank(self, query: str, candidates: List[Tuple[str, str]], top_k: int) -> List[Tuple[str, float]]: ...


class TermOverlapReranker:
    """Scores by query-term coverage plus a bonus for adjacent query bigrams appearing in order."""

    def rerank(self, query: str, candidates: List[Tuple[str, str]], top_k: int) -> List[Tuple[str, float]]:
        q = tokenize(query)
        if not q:
            return [(cid, 0.0) for cid, _ in candidates[:top_k]]
        q_set = set(q)
        q_bigrams = set(zip(q, q[1:]))
        scored = []
        for cid, text in candidates:
            toks = tokenize(text)
            coverage = len(q_set & set(toks)) / len(q_set)
            bigram = len(q_bigrams & set(zip(toks, toks[1:]))) / len(q_bigrams) if q_bigrams else 0.0
            scored.append((cid, round(0.7 * coverage + 0.3 * bigram, 6)))
        scored.sort(key=lambda kv: -kv[1])
        return scored[:top_k]
