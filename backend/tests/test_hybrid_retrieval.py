import asyncio
import json
from pathlib import Path

import numpy as np
import pytest

from app.models.db import Message, create_engine, create_sessionmaker, ensure_schema_columns
from app.models.schemas import SearchRequest
from app.services.demo import DemoDeepseekService, DemoTavilyService, pick_demo_sources
from app.services.embeddings import EmbeddingService
from app.services.hybrid_retrieval import bm25_scores, retrieve_candidates, tokenize
from app.services.source_processing import canonicalize_url, classify_source, process_sources
from app.services.synthesis import chunk_text, run_search_pipeline
from app.utils.prompts import audit_citations, build_citation_notice, extract_citation_numbers


def test_multilingual_lexical_tokens_and_bm25():
    assert tokenize("ＲＡＧ 数据检索") == ["rag", "数据", "据检", "检索"]
    scores = bm25_scores("FAISS 数据检索", ["FAISS 数据检索 FAISS", "饮食和健康", "其他检索系统"])
    assert scores[0] > scores[2] > scores[1] == 0
    assert bm25_scores("x", []) == []


def test_chunk_size_not_exceeded_and_last_text_kept():
    long = "ABC sentence. " * 100 + "END"
    chunks = chunk_text(long, chunk_size=100, overlap=20)
    assert max(map(len, chunks)) <= 100
    assert chunks[-1].endswith("END")
    assert chunk_text("abc", chunk_size=1, overlap=1) == ["a", "b", "c"]


class SemanticEmbedding:
    backend = "learned_fake"

    def encode(self, texts):
        return np.array([[0.1, 0.995] if "FAISS" in value else [1., 0.] if "synonym" in value else [-1., 0.]
                         for value in texts], dtype=np.float32)

    def encode_single(self, text):
        return np.array([1., 0.], dtype=np.float32)


def test_hybrid_combines_exact_and_semantic_channels():
    docs = ["FAISS exact term", "synonym relevant paraphrase", "no-match negative"]
    meta = [{"url": x} for x in ("a", "b", "c")]
    lexical, _ = retrieve_candidates("FAISS", docs, meta, SemanticEmbedding(), strategy="lexical")
    dense, _ = retrieve_candidates("FAISS", docs, meta, SemanticEmbedding(), strategy="dense", top_k=1)
    hybrid, info = retrieve_candidates("FAISS", docs, meta, SemanticEmbedding(), strategy="hybrid", top_k=2)
    assert [d["metadata"]["url"] for d in lexical] == ["a"]
    assert [d["metadata"]["url"] for d in dense] == ["b"]
    assert {d["metadata"]["url"] for d in hybrid} == {"a", "b"}
    assert info["lexical_count"] == 1
    assert info["dense_count"] == 2


def test_dense_failure_keeps_lexical_results_but_not_fake_dense():
    def unavailable():
        raise RuntimeError("offline")
    docs = ["FAISS index", "cooking"]
    metadata = [{"url": "a"}, {"url": "b"}]
    hybrid, info = retrieve_candidates("FAISS", docs, metadata, unavailable)
    assert info["dense_unavailable"]
    assert len(hybrid) == 1 and hybrid[0]["retrieval_method"] == "lexical"
    dense, _ = retrieve_candidates("FAISS", docs, metadata, unavailable, strategy="dense")
    assert dense == []


def test_hash_collision_alone_does_not_create_hybrid_evidence():
    class Collision:
        backend = "hash"
        def encode(self, texts):
            return np.ones((len(texts), 1), dtype=np.float32)
        def encode_single(self, query):
            return np.ones(1, dtype=np.float32)

    docs = ["cooking rice", "hiking gear"]
    meta = [{"url": "a"}, {"url": "b"}]
    hybrid, info = retrieve_candidates("volcano", docs, meta, Collision())
    assert hybrid == []
    assert info["dense_count"] == 2 and info["hash_guard"]
    dense, _ = retrieve_candidates("volcano", docs, meta, Collision(), strategy="dense")
    assert len(dense) == 2


def test_diversity_and_determinism():
    docs = ["RAG document"] * 5 + ["RAG other source"]
    meta = [{"url": "same"}] * 5 + [{"url": "other"}]
    first, _ = retrieve_candidates("RAG", docs, meta, strategy="lexical")
    second, _ = retrieve_candidates("RAG", docs, meta, strategy="lexical")
    assert first == second
    assert [doc["metadata"]["url"] for doc in first].count("same") == 2
    assert any(doc["metadata"]["url"] == "other" for doc in first)


def test_invalid_retrieval_strategy_and_metadata():
    with pytest.raises(ValueError):
        retrieve_candidates("x", ["x"], [], strategy="bogus")
    with pytest.raises(ValueError):
        retrieve_candidates("x", ["x"], [], strategy="hybrid")


def test_embedding_cache_is_bounded():
    service = EmbeddingService(backend="hash")
    service.cache_limit = 3
    vector = service.encode(["A", "B", "C", "D"])
    assert vector.shape == (4, 384)
    assert len(service._cache) == 3
    assert np.array_equal(vector[0], service.encode_single("A"))
    assert len(service._cache) == 3


def test_query_validation():
    assert SearchRequest(query="  RAG   ", retrieval_strategy="lexical").query == "RAG"
    with pytest.raises(ValueError):
        SearchRequest(query="   ")
    with pytest.raises(ValueError):
        SearchRequest(query="q" * 1001)
    with pytest.raises(ValueError):
        SearchRequest(query="RAG", retrieval_strategy="unknown")


def test_malformed_source_metadata_and_spoofed_host():
    rows = [None, {"url": "https://example.org", "content": 123},
            {"url": "javascript:alert(1)", "content": "workaround" * 8},
            {"url": "https://safe.example:bad", "content": "good words" * 10},
            {"url": "https://arxiv.org.evil.example", "content": "valid text " * 10, "title": 3, "score":"nan"}]
    result = process_sources("valid", rows)
    assert len(result) == 1 and result[0]["title"] == "" and result[0]["score"] == 0
    assert result[0]["source_type"] == "general"
    assert canonicalize_url("https://user:pass@example.net") == ""
    assert classify_source("https://arxiv.org/abs/x") == "academic"


def test_citations_ignore_code_link_labels_and_escaped_markers():
    answer = "Claim [1]\n```python\nprint([9])\n```\n`[8]` [7](https://example.org) \\[6]"
    assert extract_citation_numbers(answer) == [1]
    audit = audit_citations("Fact [1]\nUnreferenced claim", [{}], include_coverage=True)
    assert audit["valid"] and audit["coverage_units"] == 2 and audit["covered_units"] == 1
    assert "编号格式检查不代表事实正确" in build_citation_notice(audit)
    assert audit_citations("Fabricated [0] [9]", [{}])["invalid_citations"] == [0, 9]


def test_demo_unsupported_topic_has_no_fake_sources():
    assert pick_demo_sources("鲸鱼迁徙路线是什么") == []
    assert pick_demo_sources("RAG 检索增强生成")
    assert pick_demo_sources("什么是量子计算")
    assert pick_demo_sources("Me1ody Demo")


class MemoryDB:
    def __init__(self):
        self.items = []
        self.committed = False
    def add(self, item):
        self.items.append(item)
    async def commit(self):
        self.committed = True


def decode(frame):
    lines = frame.strip().splitlines()
    return lines[0][7:], json.loads(lines[1][6:])


def collect(query, tavily, deepseek, db, embedding, strategy="hybrid"):
    async def run():
        return [decode(frame) async for frame in run_search_pipeline(
            query, None, tavily, deepseek, db, embedding=embedding, retrieval_strategy=strategy)]
    return asyncio.run(run())


def test_demo_pipeline_persists_actual_retrieval_diagnostics():
    db = MemoryDB()
    events = collect("RAG 检索增强生成是什么", DemoTavilyService(), DemoDeepseekService(), db,
                     EmbeddingService(backend="hash"))
    diagnostics = next(data for name, data in events if name == "retrieval")
    assert diagnostics["source_count"] > 0 and not diagnostics["reranked"]
    assert events[-1][0] == "done" and db.committed
    assistant = [item for item in db.items if isinstance(item, Message) and item.role == "assistant"][0]
    assert json.loads(assistant.diagnostics)["retrieval"] == diagnostics


def test_demo_unsupported_topic_persists_refusal_and_no_generation():
    class MustNotGenerate:
        async def stream_answer(self, *args):
            pytest.fail("no generation expected")
            yield ""
    db = MemoryDB()
    events = collect("鲸鱼迁徙路线是什么？", DemoTavilyService(), MustNotGenerate(), db, None)
    assert events[-1][0] == "done" and db.committed
    assistant = [item for item in db.items if isinstance(item, Message) and item.role == "assistant"][0]
    assert json.loads(assistant.diagnostics)["refusal"]


def test_stream_failure_does_not_persist_partial_answer():
    class Broken:
        async def stream_answer(self, *args):
            yield "partial [1]"
            raise RuntimeError("network disconnected")
    db = MemoryDB()
    events = collect("RAG", DemoTavilyService(), Broken(), db, EmbeddingService(backend="hash"))
    assert events[-1][0] == "error" and not db.committed
    assert not any(name == "done" for name, _ in events)


def test_provider_failure_is_not_misrepresented_as_no_results():
    class BrokenSearch:
        async def search(self, query):
            raise RuntimeError("down")
    db = MemoryDB()
    events = collect("RAG", BrokenSearch(), DemoDeepseekService(), db, None)
    assert events[-1][0] == "error" and not db.committed


def test_schema_migration_keeps_legacy_messages(tmp_path):
    async def run():
        path = tmp_path / "old.db"
        engine = create_engine(f"sqlite+aiosqlite:///{path.as_posix()}")
        async with engine.begin() as conn:
            await conn.run_sync(lambda sync: sync.exec_driver_sql(
                "CREATE TABLE conversations (id VARCHAR PRIMARY KEY, title VARCHAR, created_at DATETIME)"))
            await conn.run_sync(lambda sync: sync.exec_driver_sql(
                "CREATE TABLE messages (id VARCHAR PRIMARY KEY, conversation_id VARCHAR, role VARCHAR, content TEXT, sources TEXT, created_at DATETIME)"))
            await conn.run_sync(lambda sync: sync.exec_driver_sql(
                "INSERT INTO messages (id, conversation_id, role, content) VALUES ('m','c','assistant','legacy')"))
        await ensure_schema_columns(engine)
        await ensure_schema_columns(engine)
        factory = create_sessionmaker(engine)
        async with factory() as session:
            old = await session.get(Message, "m")
            assert old.content == "legacy" and old.diagnostics is None
        await engine.dispose()
    asyncio.run(run())


def test_fixed_benchmark_labels_have_valid_ids_and_separate_negatives():
    path = Path(__file__).resolve().parents[1] / "evals/retrieval_cases.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    ids = {doc["id"] for doc in data["documents"]}
    assert len(ids) == len(data["documents"]) == 22
    assert len({case["id"] for case in data["queries"]}) == 26
    assert sum(not case["relevant"] for case in data["queries"]) == 4
    assert all(set(case["relevant"]) <= ids for case in data["queries"])
