"""Local, deterministic BM25 + dense retrieval with rank fusion.

Scores are ranking signals, not confidence or factual verification.
"""
import logging
import math
import re
import unicodedata
from collections import Counter

from app.services.vector_store import VectorStore

logger = logging.getLogger(__name__)
RRF_K = 60
MAX_CHUNKS_PER_SOURCE = 48


def tokenize(text: str) -> list[str]:
    """Latin/numeric terms and overlapping CJK bigrams, without network dictionaries."""
    text = unicodedata.normalize("NFKC", text).casefold()
    tokens = []
    for word in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", text):
        if "\u3400" <= word[0] <= "\u9fff":
            tokens.extend([word] if len(word) == 1 else [word[i:i+2] for i in range(len(word)-1)])
        else:
            tokens.append(word)
    return tokens


def bm25_scores(query: str, documents: list[str], k1: float = 1.2, b: float = 0.75) -> list[float]:
    """Okapi BM25 over the local candidate corpus; no external service required."""
    if not documents:
        return []
    terms = set(tokenize(query))
    tokenized = [tokenize(doc) for doc in documents]
    counts = [Counter(tokens) for tokens in tokenized]
    avgdl = max(1.0, sum(map(len, tokenized)) / len(documents))
    df = Counter(term for count in counts for term in terms if term in count)
    idf = {term: math.log1p((len(documents) - n + 0.5) / (n + 0.5)) for term, n in df.items()}
    scores = []
    for tokens, count in zip(tokenized, counts):
        norm = k1 * (1 - b + b * len(tokens) / avgdl)
        scores.append(sum(idf[term] * count[term] * (k1 + 1) / (count[term] + norm)
                          for term in sorted(terms) if count[term]))
    return scores


def retrieve_candidates(query, texts, metadata, embedding=None, top_k=10, strategy="hybrid"):
    """Fuse ranked BM25/dense channels via reciprocal rank; preserve chunk attribution.

    Dense failure is recoverable. Empty/no-positive-signal candidates remain empty;
    no fabricated score or fixed top-k padding. Limit repeated URLs in the pool.
    """
    if strategy not in {"hybrid", "lexical", "dense"}:
        raise ValueError("invalid retrieval strategy")
    if len(texts) != len(metadata):
        raise ValueError("metadata length must match texts length")
    limit = max(0, min(top_k, len(texts)))
    info = {"strategy": strategy, "chunk_count": len(texts), "lexical_count": 0,
            "dense_count": 0, "candidate_count": 0, "dense_unavailable": False, "hash_guard": False}
    if not limit:
        return [], info

    lexical = {}
    dense = {}
    if strategy != "dense":
        vals = bm25_scores(query, [f"{meta.get('title', '')} {text}"
                                   for meta, text in zip(metadata, texts)])
        lexical = {i: value for i, value in enumerate(vals) if value > 0}

    if strategy != "lexical" and embedding is not None:
        store = None
        try:
            model = embedding() if callable(embedding) else embedding
            if model is None:
                raise ValueError("embedding service unavailable")
            store = VectorStore(model)
            store.add(texts, [{**meta, "_chunk_index": i} for i, meta in enumerate(metadata)])
            dense = {doc["metadata"]["_chunk_index"]: doc["score"]
                     for doc in store.search(query, top_k=len(texts))
                     if math.isfinite(doc["score"]) and doc["score"] > 0}
        except Exception:
            info["dense_unavailable"] = True
            logger.warning("Dense retrieval unavailable; using lexical evidence only")
        finally:
            if store is not None:
                store.clear()
    elif strategy != "lexical":
        info["dense_unavailable"] = True

    # Hash embeddings are lexical approximations, not semantic vectors. In
    # the default hybrid mode, collisions alone must not create evidence when
    # BM25 found no word/CJK-bigram match. Learned dense models are unaffected.
    dense_count = len(dense)
    if strategy == "hybrid" and not lexical and embedding is not None and not info["dense_unavailable"]:
        if getattr(model, "backend", None) == "hash" and dense:
            dense = {}
            info["hash_guard"] = True

    pool_size = max(10, limit * 2)
    lexical_rank = {i: rank for rank, i in enumerate(
        sorted(lexical, key=lambda i: (-lexical[i], i))[:pool_size], 1)}
    dense_rank = {i: rank for rank, i in enumerate(
        sorted(dense, key=lambda i: (-dense[i], i))[:pool_size], 1)}

    if strategy == "dense":
        order = sorted(dense_rank, key=dense_rank.get)
        fusion = {i: 1 / (RRF_K + dense_rank[i]) for i in order}
    elif strategy == "lexical":
        order = sorted(lexical_rank, key=lexical_rank.get)
        fusion = {i: 1 / (RRF_K + lexical_rank[i]) for i in order}
    else:
        ids = lexical_rank.keys() | dense_rank.keys()
        fusion = {i: ((1 / (RRF_K + lexical_rank[i])) if i in lexical_rank else 0)
                     + ((1 / (RRF_K + dense_rank[i])) if i in dense_rank else 0) for i in ids}
        order = sorted(ids, key=lambda i: (-fusion[i], min(lexical_rank.get(i, 10**9),
                                                           dense_rank.get(i, 10**9)), i))

    results = []
    used = Counter()
    for i in order:
        url = metadata[i].get("url") or str(i)
        if used[url] >= 2:
            continue
        used[url] += 1
        method = "hybrid" if i in lexical_rank and i in dense_rank else (
            "lexical" if i in lexical_rank else "dense")
        results.append({"text": texts[i], "metadata": metadata[i],
                        "score": fusion[i], "fusion_score": fusion[i],
                        "lexical_score": lexical.get(i), "dense_score": dense.get(i),
                        "retrieval_method": method})
        if len(results) == limit:
            break

    info.update(lexical_count=len(lexical), dense_count=dense_count, candidate_count=len(results))
    return results, info
