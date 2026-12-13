"""Evaluation Agent: groundedness, citation validity, tool-call correctness and retrieval metrics.

Deterministic metrics so they can gate CI; an LLM-as-judge scorer can be layered on top.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Sequence

from ...rag.embeddings.hashing import tokenize

STOP = {"the", "a", "an", "of", "to", "in", "is", "and", "or", "for", "on", "with", "by", "be", "it", "this", "that"}


def groundedness(answer: str, contexts: Sequence[str], threshold: float = 0.6) -> Dict[str, Any]:
    """Fraction of answer sentences whose content words are mostly present in the retrieved context."""
    ctx_terms = set(tokenize(" ".join(contexts)))
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\[\d+\]", "", answer)) if s.strip()]
    if not sentences:
        return {"score": 0.0, "unsupported": []}
    unsupported = []
    for s in sentences:
        words = [w for w in tokenize(s) if w not in STOP]
        if words and sum(w in ctx_terms for w in words) / len(words) < threshold:
            unsupported.append(s)
    return {"score": round(1 - len(unsupported) / len(sentences), 4), "unsupported": unsupported}


def citation_validity(answer: str, n_citations: int) -> Dict[str, Any]:
    markers = [int(m) for m in re.findall(r"\[(\d+)\]", answer)]
    invalid = [m for m in markers if not 1 <= m <= n_citations]
    return {"cited": bool(markers), "invalid_markers": invalid, "valid": bool(markers) and not invalid}


def tool_call_correctness(expected: List[Dict[str, Any]], actual: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Exact match on tool name and the expected argument subset, in order."""
    matched = sum(
        1 for e, a in zip(expected, actual)
        if e["tool"] == a.get("tool") and all(a.get("args", {}).get(k) == v for k, v in e.get("args", {}).items())
    )
    denom = max(len(expected), len(actual)) or 1
    return {"score": round(matched / denom, 4), "matched": matched, "expected": len(expected), "actual": len(actual)}


def retrieval_metrics(retrieved: Sequence[str], relevant: Sequence[str], k: int) -> Dict[str, float]:
    top = list(retrieved)[:k]
    rel = set(relevant)
    hits = [1 if d in rel else 0 for d in top]
    recall = sum(hits) / len(rel) if rel else 0.0
    mrr = next((1 / (i + 1) for i, h in enumerate(hits) if h), 0.0)
    dcg = sum(h / math.log2(i + 2) for i, h in enumerate(hits))
    idcg = sum(1 / math.log2(i + 2) for i in range(min(len(rel), k)))
    return {f"recall@{k}": round(recall, 4), "mrr": round(mrr, 4), f"ndcg@{k}": round(dcg / idcg if idcg else 0.0, 4)}


class EvaluationAgent:
    name = "evaluation-agent"

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        op = context.get("operation", "evaluate_answer")
        if op == "evaluate_answer":
            g = groundedness(context["answer"], context["contexts"])
            c = citation_validity(context["answer"], len(context["contexts"]))
            passed = g["score"] >= context.get("min_groundedness", 0.8) and c["valid"]
            return {"status": "completed", "groundedness": g, "citations": c, "passed": passed}
        if op == "evaluate_tools":
            return {"status": "completed", **tool_call_correctness(context["expected"], context["actual"])}
        if op == "evaluate_retrieval":
            return {"status": "completed",
                    **retrieval_metrics(context["retrieved"], context["relevant"], context.get("k", 5))}
        raise ValueError(f"Unknown operation: {op}")
