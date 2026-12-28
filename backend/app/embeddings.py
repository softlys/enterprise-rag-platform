"""Embedding and pairwise reranking adapters."""

import hashlib
import math
import re
from collections import Counter
from collections.abc import Sequence
from functools import lru_cache
from typing import Protocol

import httpx

from . import observability as obs
from .config import settings


class ProviderError(Exception):
    """Sanitized error suitable for API clients."""


def terms(text: str) -> list[str]:
    return re.findall(r"[^\W_]{1,64}", text.casefold())


def headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"} if key else {}


class Encoder(Protocol):
    def encode(self, texts: list[str]) -> list[list[float]]: ...


class FeatureHash:
    """L2-normalized signed bag of words for reproducible offline testing."""

    def encode(self, texts: list[str]) -> list[list[float]]:
        result = []
        for text in texts:
            vector = [0.0] * settings.embedding_dim
            for term, count in Counter(terms(text)).items():
                digest = hashlib.blake2b(term.encode(), digest_size=8).digest()
                idx = int.from_bytes(digest[1:], "big") % len(vector)
                vector[idx] += (1.0 if digest[0] & 1 else -1.0) * (1.0 + math.log(count))
            if not any(vector):
                vector[0] = 1.0
            result.append(vector)
        return result


class RemoteEncoder:
    def encode(self, texts: list[str]) -> list[list[float]]:
        result = httpx.post(
            settings.embedding_url.rstrip("/") + "/embeddings",
            headers=headers(settings.embedding_api_key.get_secret_value()),
            json={"model": settings.embedding_model, "input": texts},
            timeout=60,
        )
        result.raise_for_status()
        items = sorted(result.json()["data"], key=lambda x: x["index"])
        if [item["index"] for item in items] != list(range(len(texts))):
            raise ProviderError("Embedding provider returned invalid batch indexes")
        return [item["embedding"] for item in items]


class LocalEncoder:
    def __init__(self):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(settings.embedding_model, trust_remote_code=False)

    def encode(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(texts, batch_size=32, show_progress_bar=False).tolist()


@lru_cache(maxsize=1)
def encoder(provider: str, model: str) -> Encoder:
    if provider == "hash":
        return FeatureHash()
    if provider == "openai":
        return RemoteEncoder()
    return LocalEncoder()


def normalize(vector: Sequence[float]) -> list[float]:
    if len(vector) != settings.embedding_dim:
        raise ProviderError("Embedding dimension mismatch. Verify EMBEDDING_DIM and reindex")
    length = math.hypot(*vector)
    if not math.isfinite(length) or length <= 0:
        raise ProviderError("Embedding provider returned a zero or non-finite vector")
    return [float(v) / length for v in vector]


@obs.embedding.time()
def embed(texts: list[str]) -> list[list[float]]:
    try:
        # A document-scoped cache avoids retaining private text after deletion.
        by_text: dict[str, list[float]] = {}
        unique = list(dict.fromkeys(texts))
        model = encoder(settings.embedding_provider, settings.embedding_model)
        for offset in range(0, len(unique), 32):
            batch = unique[offset : offset + 32]
            vectors = model.encode(batch)
            if len(vectors) != len(batch):
                raise ProviderError("Embedding provider returned the wrong batch size")
            for text, vector in zip(batch, vectors, strict=True):
                by_text[text] = normalize(vector)
        return [by_text[text] for text in texts]
    except ProviderError:
        raise
    except Exception as error:
        raise ProviderError(
            "Embedding request failed. Check model, credentials and ML dependencies"
        ) from error


@lru_cache(maxsize=1)
def cross_encoder(model: str):
    from sentence_transformers import CrossEncoder

    return CrossEncoder(model, trust_remote_code=False)


@obs.reranking.time()
def rerank(query: str, passages: list[str]) -> list[float]:
    if not settings.reranker_model:
        raise ProviderError("Set RERANKER_MODEL and install the ml extra to enable reranking")
    try:
        pairs = [(query, p) for p in passages]
        values = [
            float(v)
            for v in cross_encoder(settings.reranker_model).predict(pairs, show_progress_bar=False)
        ]
        if len(values) != len(pairs) or not all(math.isfinite(v) for v in values):
            raise ValueError
        return values
    except Exception as error:
        raise ProviderError(
            "Cross-encoder scoring failed. Check model and ML dependencies"
        ) from error
