"""Black-box RAG benchmark. Credentials are environment variables, never command arguments."""

import argparse
import json
import math
import os
import statistics
import time
from uuid import uuid4

import httpx


def summary(samples: list[float]) -> dict[str, float]:
    return {
        "mean": round(statistics.fmean(samples), 3),
        "p50": round(statistics.median(samples), 3),
        "p95": round(sorted(samples)[math.ceil(len(samples) * 0.95) - 1], 3),
    }


def run(client: httpx.Client, key: str, args: argparse.Namespace):
    begin = time.perf_counter()
    pending = []
    for i in range(args.documents):
        raw = f"# Team {i}\n\nThe recovery identifier for service svc{i:04d} is K{i + 1234}."
        result = client.post(
            f"bases/{key}/documents", files={"file": (f"service-{i}.md", raw, "text/markdown")}
        )
        pending.append(result.raise_for_status().json()["id"])
    deadline = begin + args.timeout
    while time.perf_counter() < deadline:
        docs = client.get(f"bases/{key}/documents").raise_for_status().json()
        if any(d["status"] == "failed" for d in docs):
            raise RuntimeError("Indexing failed. Inspect worker logs")
        if all(d["status"] == "indexed" for d in docs):
            break
        time.sleep(1)
    else:
        raise TimeoutError("Ingestion deadline exceeded")
    elapsed = time.perf_counter() - begin
    print(
        json.dumps(
            {
                "documents": len(pending),
                "ingestion_seconds": round(elapsed, 3),
                "documents_per_second": round(len(pending) / elapsed, 3),
                "embedding_ms": summary([d["properties"]["embedding_ms"] for d in docs]),
            }
        )
    )
    cases = [
        {
            "question": f"What is the recovery identifier for service svc{i:04d}?",
            "expected_answer": f"K{i + 1234}",
            "expected_document_ids": [doc],
        }
        for i, doc in enumerate(pending)
    ]
    for mode in args.modes:
        for rerank in [False, True] if args.rerank else [False]:
            options = {"mode": mode, "top_k": args.top_k, "rerank": rerank}
            retrieval = []
            reranking = []
            latency = []
            for n in range(args.requests):
                start = time.perf_counter()
                response = client.post(
                    f"bases/{key}/chat",
                    json={**options, "question": cases[n % len(cases)]["question"]},
                )
                data = response.raise_for_status().json()
                latency.append((time.perf_counter() - start) * 1000)
                retrieval.append(data["diagnostics"]["retrieval_ms"])
                reranking.append(data["diagnostics"]["rerank_ms"])
            report = (
                client.post(
                    f"bases/{key}/evaluations",
                    json={**options, "name": "Benchmark", "cases": cases},
                )
                .raise_for_status()
                .json()
            )
            print(
                json.dumps(
                    {
                        **options,
                        "requests": args.requests,
                        "embedding": report["config"]["embedding_model"],
                        "provider": report["config"]["generation_provider"],
                        "retrieval_ms": summary(retrieval),
                        "reranking_ms": summary(reranking),
                        "rag_wall_ms": summary(latency),
                        "quality": report["metrics"],
                    }
                )
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8200")
    parser.add_argument("--documents", type=int, choices=range(1, 51), default=6)
    parser.add_argument("--requests", type=int, default=5)
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument(
        "--modes",
        nargs="+",
        choices=["dense", "bm25", "hybrid"],
        default=["dense", "bm25", "hybrid"],
    )
    parser.add_argument("--rerank", action="store_true")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    if args.requests < 1:
        parser.error("--requests must be positive")
    with httpx.Client(base_url=args.url.rstrip("/") + "/api/v1/", timeout=args.timeout) as client:
        login = client.post(
            "auth/login",
            json={
                "email": os.environ["RAG_TEST_EMAIL"],
                "password": os.environ["RAG_TEST_PASSWORD"],
            },
        )
        client.headers["authorization"] = (
            "Bearer " + login.raise_for_status().json()["access_token"]
        )
        key = (
            client.post("bases", json={"name": "Benchmark " + str(uuid4())})
            .raise_for_status()
            .json()["id"]
        )
        try:
            run(client, key, args)
        finally:
            client.delete(f"bases/{key}").raise_for_status()
            client.post("auth/logout").raise_for_status()


if __name__ == "__main__":
    main()
