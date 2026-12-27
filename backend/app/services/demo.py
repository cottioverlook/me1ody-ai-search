import asyncio
from collections.abc import AsyncIterator


DEMO_SOURCES = {
    "rag": [
        {
            "title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
            "url": "https://arxiv.org/abs/2005.11401",
            "snippet": "RAG combines a retriever with a generator so answers can be grounded in retrieved documents.",
            "content": (
                "Retrieval-Augmented Generation combines parametric generation with non-parametric "
                "retrieval. The retriever supplies relevant passages, and the generator uses them as "
                "grounding context for knowledge-intensive tasks. "
                "检索增强生成让检索器提供相关段落，生成器使用这些上下文来回答知识密集型问题。"
            ),
            "score": 0.94,
        },
        {
            "title": "LangChain RAG concepts",
            "url": "https://python.langchain.com/docs/concepts/rag/",
            "snippet": "RAG applications retrieve external context before asking a language model to answer.",
            "content": (
                "A RAG application retrieves relevant information from external sources, inserts it "
                "into the model prompt, and asks the model to answer using that context. "
                "RAG 先检索外部知识，再把找到的资料放进提示词供模型生成答案。"
            ),
            "score": 0.88,
        },
    ],
    "react server components": [
        {
            "title": "React Server Components",
            "url": "https://react.dev/reference/rsc/server-components",
            "snippet": "Server Components run on the server and can read server-side data sources directly.",
            "content": (
                "React Server Components are rendered before bundling and can run on the server. "
                "They can access server-side data sources and reduce client-side JavaScript. React 服务端组件可以访问服务端数据源并减少浏览器的 JavaScript。"
            ),
            "score": 0.93,
        },
        {
            "title": "Next.js Server and Client Components",
            "url": "https://nextjs.org/docs/app/getting-started/server-and-client-components",
            "snippet": "Next.js uses Server Components by default in the App Router.",
            "content": (
                "In the Next.js App Router, components are Server Components by default. Client "
                "Components are used when interactivity, browser APIs, or client state are needed. Next.js 的 App Router 默认使用服务端组件，交互和客户端状态需要客户端组件。"
            ),
            "score": 0.87,
        },
    ],
    "quantum": [
        {
            "title": "IBM Quantum Computing",
            "url": "https://www.ibm.com/quantum",
            "snippet": "Quantum computing uses quantum mechanics to process information in new ways.",
            "content": (
                "Quantum computing uses principles such as superposition and entanglement. Qubits "
                 "can represent richer state than classical bits, which may help with some simulation "
                "and optimization problems. 量子计算利用叠加和纠缠等量子力学原理，量子比特可表示更丰富的状态。"
            ),
            "score": 0.9,
        },
        {
            "title": "Microsoft Azure Quantum overview",
            "url": "https://azure.microsoft.com/products/quantum",
            "snippet": "Quantum systems are explored for chemistry, optimization, and materials problems.",
            "content": (
                "Quantum computing is being explored for chemistry simulation, optimization, and "
                "materials science. Current hardware is still developing, so practical applications "
                "often combine classical and quantum workflows. 量子计算正用于探索化学、优化和材料科学问题；实际应用经常结合经典与量子计算工作流。"
            ),
            "score": 0.84,
        },
    ],
}


DEFAULT_DEMO_SOURCES = [
    {
        "title": "Me1ody AI Search demo source",
        "url": "https://example.com/me1ody-demo",
        "snippet": "Demo mode uses local prepared sources so the full search pipeline can be shown offline.",
        "content": (
            "Demo mode returns prepared local sources, runs the same cleaning, RAG, citation audit, "
            "history saving, and frontend streaming flow, and avoids consuming external API quota. Demo 演示模式使用本地预置资料，不调用外部 API。"
        ),
        "score": 0.8,
    }
]


def pick_demo_sources(query: str) -> list[dict]:
    normalized = query.lower()
    if "react server components" in normalized or "server component" in normalized:
        return DEMO_SOURCES["react server components"]
    if "量子" in query or "quantum" in normalized:
        return DEMO_SOURCES["quantum"]
    if "rag" in normalized or "检索增强" in query:
        return DEMO_SOURCES["rag"]
    if any(word in normalized for word in ("demo", "me1ody", "演示", "这个项目", "本项目")):
        return DEFAULT_DEMO_SOURCES
    return []


class DemoTavilyService:
    async def search(self, query: str) -> list[dict]:
        await asyncio.sleep(0.05)
        return pick_demo_sources(query)


class DemoDeepseekService:
    async def stream_answer(
        self,
        query: str,
        sources: list[dict],
        conversation_history: list[dict] | None = None,
    ) -> AsyncIterator[str]:
        topic = query.strip() or "这个问题"
        # Not a simulated model claim: expose the exact retrieved excerpts.
        sections = [
            f"**Demo 模式：** 当前问题“{topic}”仅使用本地预置资料，没有调用外部 API。"
            "下方是本次检索选中的片段，不是实时搜索或模型事实验证。",
            "## 检索证据",
        ]
        for index, source in enumerate(sources, 1):
            sections.append(f"- **{source['title']}**：{source['snippet']} [{index}]")
        sections.append("## 使用边界\n预置资料只覆盖少量主题；若资料不足，请换用真实检索模式。")
        for section in sections:
            await asyncio.sleep(0.01)
            yield section + "\n\n"

    async def suggest_followups(self, query: str, answer: str) -> list[str]:
        return [
            "这个项目的 RAG 流程如何设计？",
            "如何保证回答不会脱离来源？",
            "Demo 模式和正式搜索模式有什么区别？",
        ]
