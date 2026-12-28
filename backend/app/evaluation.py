"""Transparent ranking metrics and lexical overlap proxies, with per-case traces."""

import re
from math import log2
from statistics import fmean
from typing import Any

from .contracts import Example
from .generation import ABSTAIN
from .retrieval import keywords


def measure(
    case: Example, sources: list[dict[str, Any]], answer: str, top_k: int
) -> dict[str, float]:
    sources = sources[:top_k]
    expected = set(case.expected_document_ids)
    documents = list(dict.fromkeys(source["document_id"] for source in sources))
    ranks = [rank for rank, key in enumerate(documents, 1) if key in expected]
    dcg = sum(1 / log2(rank + 1) for rank in ranks)
    ideal = sum(1 / log2(rank + 1) for rank in range(1, min(top_k, len(expected)) + 1))
    evidence = keywords(" ".join(source["excerpt"] for source in sources))
    reference = keywords(case.expected_answer)
    output = keywords(re.sub(r"\[\d+\]", "", answer)) if answer != ABSTAIN else set()
    return {
        "recall": len(ranks) / len(expected),
        "mrr": 1 / ranks[0] if ranks else 0.0,
        "ndcg": dcg / ideal,
        "context_precision": sum(item["document_id"] in expected for item in sources)
        / max(len(sources), 1),
        "context_recall": len(reference & evidence) / max(len(reference), 1),
        "faithfulness": len(output & evidence) / max(len(output), 1),
        "answer_relevance": 2 * len(output & reference) / max(len(output) + len(reference), 1),
    }


def aggregate(results: list[dict[str, Any]]) -> dict[str, float]:
    return {name: fmean(row["metrics"][name] for row in results) for name in results[0]["metrics"]}
