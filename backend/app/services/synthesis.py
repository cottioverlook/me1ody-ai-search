import asyncio
import json
import logging
import re
import uuid
from collections.abc import Callable
from time import perf_counter
from math import isfinite
from typing import TYPE_CHECKING, Any

from app.models.db import AsyncSession, Conversation, Message
from app.services.deepseek_client import DeepseekService
from app.services.embeddings import EmbeddingService
from app.services.source_processing import process_sources
from app.services.tavily_client import TavilyService
from app.services.hybrid_retrieval import MAX_CHUNKS_PER_SOURCE, retrieve_candidates
from app.utils.prompts import audit_citations, build_citation_notice, build_no_sources_answer

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from app.services.reranker import RerankerService
else:
    RerankerService = Any


def chunk_text(text: str, chunk_size: int = 512, overlap: int = 50) -> list[str]:
    """将长文本按固定大小分块，支持重叠。

    面试话术：
    - 为什么需要分块：Embedding 模型对输入长度有限制（通常 512 token），
      长文本直接编码会丢失细节，分块后每个 chunk 独立编码，检索粒度更细。
    - overlap 的作用：避免在 chunk 边界处切断关键信息，
      比如一个句子被切成两半，overlap 能保证上下文完整性。
    """
    text = text.strip()
    if not text:
        return []
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    overlap = max(0, min(overlap, chunk_size - 1))

    if len(text) <= chunk_size:
        return [text]

    # Prefer sentence endings within the last third of each window. The next
    # window overlaps by at most overlap characters; never double the overlap.
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            min_end = start + max(overlap + 1, chunk_size * 2 // 3)
            boundaries = [m.end() + start for m in re.finditer(r"[。！？.!?\n]", text[start:end])
                          if m.end() + start >= min_end]
            if boundaries:
                end = boundaries[-1]
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == len(text):
            break
        start = end - overlap
    return chunks



def build_rag_context(reranked_docs: list[dict]) -> list[dict]:
    """将 rerank 后的文档转为 sources 格式（供 DeepSeek 使用）。

    去重来源 URL，保留最相关的片段。
    """
    source_by_url: dict[str, dict] = {}
    sources = []

    for doc in reranked_docs:
        meta = doc.get("metadata", {})
        url = meta.get("url", "")
        text = doc["text"].strip()
        if not text:
            continue

        if url and url in source_by_url:
            source = source_by_url[url]
            if text not in source["snippet"]:
                source["snippet"] = f"{source['snippet']} ... {text}"[:900]
            source["score"] = max(source.get("score", 0), doc.get("rerank_score", doc.get("score", 0)))
            continue

        source = {
            "citation_index": len(sources) + 1,
            "title": meta.get("title", ""),
            "url": url,
            "snippet": text,
            "score": doc.get("rerank_score", doc.get("score", 0)),
        }
        if "quality_score" in meta:
            source["quality_score"] = meta["quality_score"]
        if "quality_label" in meta:
            source["quality_label"] = meta["quality_label"]
        if "source_score" in meta:
            source["source_score"] = meta["source_score"]
        if "source_type" in meta:
            source["source_type"] = meta["source_type"]
        if "source_type_label" in meta:
            source["source_type_label"] = meta["source_type_label"]

        for key in ("retrieval_method", "lexical_score", "dense_score", "fusion_score"):
            if doc.get(key) is not None:
                source[key] = doc[key]
        sources.append(source)
        if url:
            source_by_url[url] = source

    return sources


def resolve_service(service_or_factory):
    if callable(service_or_factory):
        return service_or_factory()
    return service_or_factory


def sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def save_turn(
    db_session: AsyncSession,
    conversation_id: str | None,
    query: str,
    answer: str,
    sources: list[dict],
    user_id: str = "anonymous",
    diagnostics: dict | None = None,
) -> str:
    if not conversation_id:
        conversation_id = str(uuid.uuid4())
        conv = Conversation(id=conversation_id, user_id=user_id, title=query[:60])
        db_session.add(conv)

    user_msg = Message(
        conversation_id=conversation_id,
        role="user",
        content=query,
    )
    db_session.add(user_msg)

    assistant_msg = Message(
        conversation_id=conversation_id,
        role="assistant",
        content=answer,
        sources=json.dumps(sources, ensure_ascii=False),
        diagnostics=json.dumps(diagnostics, ensure_ascii=False) if diagnostics is not None else None,
    )
    db_session.add(assistant_msg)
    await db_session.commit()
    return conversation_id


async def run_search_pipeline(
    query: str,
    conversation_id: str | None,
    tavily: TavilyService,
    deepseek: DeepseekService,
    db_session: AsyncSession,
    embedding: EmbeddingService | Callable[[], EmbeddingService | None] | None = None,
    reranker: RerankerService | Callable[[], RerankerService | None] | None = None,
    retrieval_strategy: str = "hybrid",
    user_id: str = "anonymous",
):
    """Orchestrate: search -> chunk -> embed -> rerank -> synthesize -> followup -> save.

    RAG 流程（面试话术）：
    1. Tavily 粗召回：从全网获取 Top-N 搜索结果
    2. 分块：将长文本按语义切分为小 chunk（chunk_size=512, overlap=50）
    3. BM25 关键词与 Embedding/FAISS 独立召回候选
    4. 通过倒数排名融合（RRF）合并候选，限制重复 URL
    5. 可选 Cross-Encoder 精排并选择最多五个来源
    6. 生成：将 Top-K 作为上下文送入 DeepSeek 生成回答
    """
    stage_started: dict[str, float] = {}

    def stage_payload(stage: str, status: str, label: str) -> dict:
        payload: dict[str, Any] = {"stage": stage, "status": status, "label": label}
        if status == "running":
            stage_started.setdefault(stage, perf_counter())
        elif status == "done" and stage in stage_started:
            payload["duration_ms"] = round((perf_counter() - stage_started[stage]) * 1000, 1)
        return payload

    # 1. Search via Tavily
    yield sse_event("stage", stage_payload("search", "running", "Tavily 搜索召回"))
    try:
        sources = process_sources(query, await tavily.search(query))
    except Exception:
        logger.warning("Search provider unavailable")
        yield sse_event("error", {"message": "搜索服务暂不可用，未生成或保存回答。请稍后重试。"})
        return
    yield sse_event("stage", stage_payload("search", "done", "Tavily 搜索召回"))
    yield sse_event("stage", stage_payload("process", "done", "结果清洗与质量评分"))
    preview_keys = {"title", "url", "snippet", "score", "quality_score", "quality_label",
                    "source_type", "source_type_label"}
    yield sse_event("sources", {"sources": [
        {key: value for key, value in source.items() if key in preview_keys} for source in sources
    ]})

    if not sources:
        retrieval = {"strategy": retrieval_strategy, "chunk_count": 0, "lexical_count": 0,
                     "dense_count": 0, "candidate_count": 0, "source_count": 0,
                     "dense_unavailable": False, "hash_guard": False, "reranked": False}
        yield sse_event("retrieval", retrieval)
        yield sse_event("stage", stage_payload("answer", "done", "无可靠来源兜底"))
        full_answer = build_no_sources_answer(query)
        yield sse_event("token", {"text": full_answer})
        conversation_id = await save_turn(db_session, conversation_id, query, full_answer, sources, user_id,
                                          {"retrieval": retrieval, "refusal": True})
        yield sse_event("done", {"conversation_id": conversation_id})
        return

    # 2-5. Local hybrid RAG: BM25 + embeddings + reciprocal rank fusion;
    # optional learned reranking. No model/network dependency in lexical mode.
    yield sse_event("stage", stage_payload("rag", "running", "BM25 + 向量混合检索"))
    all_chunks: list[str] = []
    all_metadata: list[dict] = []
    for src in sources:
        text = src.get("content") or src.get("snippet", "")
        if not text:
            continue
        # Bounded per-source input. Prevent huge pages from exhausting memory or
        # crowding out the other candidates.
        for chunk in chunk_text(text[:24000])[:MAX_CHUNKS_PER_SOURCE]:
            all_chunks.append(chunk)
            all_metadata.append({
                "title": src.get("title", ""),
                "url": src.get("url", ""),
                "source_score": src.get("score", 0),
                "quality_score": src.get("quality_score", 0),
                "quality_label": src.get("quality_label", "medium"),
                "source_type": src.get("source_type", "general"),
                "source_type_label": src.get("source_type_label", "普通网页"),
            })
    candidates, retrieval = await asyncio.to_thread(
        retrieve_candidates, query, all_chunks, all_metadata, embedding, 10, retrieval_strategy
    )
    ranked_docs = candidates
    retrieval["reranked"] = False
    if reranker and candidates and retrieval_strategy != "lexical":
        yield sse_event("stage", stage_payload("rag", "running", "加载精排模型"))
        try:
            reranker_service = await asyncio.to_thread(resolve_service, reranker)
            if reranker_service:
                ranked_docs = await asyncio.to_thread(
                    reranker_service.rerank, query, candidates, len(candidates)
                )
                ranked_docs = [doc for doc in ranked_docs if isfinite(doc.get("rerank_score", 0))]
                if not ranked_docs:
                    ranked_docs = candidates
                else:
                    retrieval["reranked"] = True
        except Exception:
            logger.warning("Reranker unavailable; retaining fused candidates")
            ranked_docs = candidates

    # Keep the top five distinct URLs, not merely five chunks from a single page.
    sources = build_rag_context(ranked_docs)[:5]
    retrieval["source_count"] = len(sources)
    yield sse_event("retrieval", retrieval)
    yield sse_event("sources", {"sources": sources})
    yield sse_event("stage", stage_payload("rag", "done",
                    "向量检索不可用" if retrieval["dense_unavailable"] and retrieval_strategy == "dense" else
                    "关键词检索（向量不可用）" if retrieval["dense_unavailable"]
                    and retrieval_strategy == "hybrid" else
                    "BM25 关键词检索" if retrieval_strategy == "lexical" else
                    "向量检索" if retrieval_strategy == "dense" else "混合检索与重排序"))

    if not sources:
        full_answer = build_no_sources_answer(query)
        yield sse_event("token", {"text": full_answer})
        yield sse_event("stage", stage_payload("answer", "done", "无相关片段兜底"))
        conversation_id = await save_turn(db_session, conversation_id, query, full_answer, sources, user_id,
                                          {"retrieval": retrieval, "refusal": True})
        yield sse_event("done", {"conversation_id": conversation_id})
        return

    # 6. Load conversation history if continuing
    conversation_history: list[dict] = []
    if conversation_id:
        from sqlalchemy import select

        result = await db_session.execute(
            select(Message)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .where(Message.conversation_id == conversation_id)
            .where(Conversation.user_id == user_id)
            .order_by(Message.created_at.desc())
            .limit(12)
        )
        for msg in reversed(list(result.scalars())):
            conversation_history.append({"role": msg.role, "content": msg.content[:2500]})

    # 7. Stream Deepseek answer via LangChain
    yield sse_event("stage", stage_payload("answer", "running", "DeepSeek 综合生成"))
    full_answer = ""
    try:
        async for token in deepseek.stream_answer(query, sources, conversation_history):
            full_answer += token
            yield sse_event("token", {"text": token})
    except Exception:
        logger.warning("Answer stream unavailable; not persisting partial answer")
        yield sse_event("error", {"message": "回答生成中断，未保存不完整回答。请重试。"})
        return
    if not full_answer.strip():
        yield sse_event("error", {"message": "模型返回空回答，未保存。请重试。"})
        return
    yield sse_event("stage", stage_payload("answer", "done", "DeepSeek 综合生成"))

    yield sse_event("stage", stage_payload("audit", "running", "引用审计"))
    citation_audit = audit_citations(full_answer, sources, include_coverage=True)
    citation_notice = build_citation_notice(citation_audit)
    if citation_notice:
        full_answer += citation_notice
        yield sse_event("token", {"text": citation_notice})
    yield sse_event("citation_audit", citation_audit)
    yield sse_event("stage", stage_payload("audit", "done", "引用审计"))

    # 8. Generate follow-ups
    try:
        followups = await deepseek.suggest_followups(query, full_answer)
    except Exception:
        logger.warning("Follow-up generation unavailable")
        followups = []
    yield sse_event("followup", {"questions": followups})

    # 9. Save to database
    conversation_id = await save_turn(db_session, conversation_id, query, full_answer, sources, user_id,
                                      {"retrieval": retrieval, "citation_audit": citation_audit})

    yield sse_event("done", {"conversation_id": conversation_id})
