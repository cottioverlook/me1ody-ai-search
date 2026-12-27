"""Fixed synthetic retrieval benchmark. No network or API key is used.

Run from backend: python scripts/evaluate_retrieval.py [--output FILE]
"""
import argparse
import json
import math
import sys
from pathlib import Path
from statistics import mean

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))


def metrics(ranked, relevant, k=5):
    relevant = set(relevant)
    selected = ranked[:k]
    if not relevant:
        return {"abstained": not ranked}
    hits = [1 if doc in relevant else 0 for doc in selected]
    ideal = sum(1 / math.log2(i + 2) for i in range(min(k, len(relevant))))
    return {
        "hit_at_1": float(bool(selected) and selected[0] in relevant),
        "recall_at_3": len(set(ranked[:3]) & relevant) / len(relevant),
        "recall_at_5": len(set(selected) & relevant) / len(relevant),
        "mrr_at_5": next((1 / (i + 1) for i, hit in enumerate(hits) if hit), 0.0),
        "ndcg_at_5": sum(hit / math.log2(i + 2) for i, hit in enumerate(hits)) / ideal,
    }


def run(data):
    from app.services.embeddings import EmbeddingService
    from app.services.hybrid_retrieval import retrieve_candidates
    from app.services.vector_store import VectorStore

    docs = data["documents"]
    texts = [doc["text"] for doc in docs]
    meta = [{"title": doc["title"], "url": f"https://example.invalid/{doc['id']}", "id": doc["id"]}
            for doc in docs]
    embed = EmbeddingService(backend="hash")
    original = VectorStore(embed)
    original.add(texts, meta)
    results = {strategy: [] for strategy in ("legacy_dense", "lexical", "dense", "hybrid")}
    for case in data["queries"]:
        query = case["query"]
        for strategy in results:
            if strategy == "legacy_dense":
                candidates = original.search(query, 5)
            else:
                candidates, _info = retrieve_candidates(query, texts, meta, embed, 5, strategy)
            ranked = [item["metadata"]["id"] for item in candidates]
            results[strategy].append({"id": case["id"], "query": query, "expected": case["relevant"],
                                      "ranked": ranked, **metrics(ranked, case["relevant"])})
    aggregate = {}
    for strategy, rows in results.items():
        positive = [row for row in rows if row["expected"]]
        negative = [row for row in rows if not row["expected"]]
        aggregate[strategy] = {
            key: round(mean(row[key] for row in positive), 4)
            for key in ("hit_at_1", "recall_at_3", "recall_at_5", "mrr_at_5", "ndcg_at_5")
        }
        aggregate[strategy]["negative_abstain_count"] = sum(row["abstained"] for row in negative)
        aggregate[strategy]["negative_count"] = len(negative)
    return {"fixture": data["description"], "embedding": "hash (character bigrams, not learned semantic model)",
            "documents": len(docs), "queries": len(data["queries"]),
            "aggregate": aggregate, "results": results}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = json.loads((BASE / "evals/retrieval_cases.json").read_text(encoding="utf-8"))
    report = run(data)
    print(json.dumps(report["aggregate"], indent=2))
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
