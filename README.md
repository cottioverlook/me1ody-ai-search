---
title: Me1ody AI Search Backend
emoji: 🔎
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 7860
---

# Me1ody AI Search · 带来源的 AI 搜索

输入一个问题，例如「RAG 为什么要先检索再生成？」，页面会逐步展示检索结果和回答。读者可以沿着回答中的引用编号回到来源，核对原文是否支持这个结论。

**体验有两种方式。** 想先了解界面和处理流程，可以按下文开启 Demo，使用预置材料和回答。想查最新资料，需要关闭 Demo，配置 Tavily 和 DeepSeek 的密钥。两种模式都可以从同一个问题开始，比较来源列表和引用。

**技术栈：** FastAPI · Vue · SQLite · RAG · Tavily · DeepSeek

## 系统架构概览

```mermaid
flowchart LR
  U["Vue 搜索界面"] --> A["FastAPI 搜索接口"]
  A --> B["网页检索 / Demo 来源"]
  B --> C["来源清洗与去重"]
  C --> D["BM25 + FAISS RRF 混合检索"]
  D --> E["回答生成与引用审计"]
  E --> F["流式回答及来源"]
  E --> H[("SQLite 会话历史")]
  F --> U
```

重点是从用户问题到可回溯的引用，而非仅展示模型回答。Demo 使用预置来源和回答。

## 一次搜索经过哪些步骤

1. [搜索接口](backend/app/routers/search.py) 接收问题。[来源处理](backend/app/services/source_processing.py) 清理网页文本、去除跟踪参数，并限制单个域名占据的结果数量。
2. [BM25 与 RRF 混合检索](backend/app/services/hybrid_retrieval.py) 合并关键词与 [FAISS 向量检索](backend/app/services/vector_store.py) 两路结果，[重排模块](backend/app/services/reranker.py) 调整证据顺序。这是检索增强生成（RAG）中为回答准备上下文的部分。
3. [回答生成](backend/app/services/synthesis.py) 组织资料并输出回答。[流式展示组件](frontend/src/components/StreamingAnswer.vue) 让用户在回答完成前就能开始阅读。
4. [离线评测报告](docs/evaluation_report.md) 解释了关键词覆盖、引用编号有效性等指标。编号有效只说明能找到对应来源，结论是否准确仍需对照原文。报告中的五组样例用于检查评测流程，不能据此推算真实搜索准确率。

## 本地开发

首次运行需要 Python 3.11+、Node.js 和 npm。先按下文配置 `backend/.env`，再从仓库根目录分别打开两个 PowerShell 终端。创建虚拟环境和安装依赖的命令只需在首次运行或依赖变更时执行。


后端：

```powershell
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -e ".[dev]"
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

前端：

```powershell
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

访问：

- 前端：http://127.0.0.1:5173
- 后端健康检查：http://127.0.0.1:8000/api/health
- 后端就绪检查：http://127.0.0.1:8000/api/ready

## 环境变量

后端需要在 `backend/.env` 中配置：

```env
TAVILY_API_KEY=tvly-your-api-key
DEEPSEEK_API_KEY=sk-your-api-key
DATABASE_URL=sqlite+aiosqlite:///./me1ody.db
CORS_ORIGINS=["http://127.0.0.1:5173","http://localhost:5173"]
LOG_LEVEL=INFO
APP_ENV=local
EMBEDDING_BACKEND=sentence_transformers
RERANK_ENABLED=true
DEMO_MODE=false
SESSION_SECRET=replace-with-a-random-secret-at-least-32-bytes
```

不要提交 `.env` 或数据库文件。`SESSION_SECRET` 用于签名 HttpOnly 匿名会话；已保存的搜索历史只会向持有对应签名会话 Cookie 的浏览器开放。

Docker Compose 默认使用 `EMBEDDING_BACKEND=hash`，避免在容器构建时下载 PyTorch 和 HuggingFace 模型；本地开发默认仍使用 `sentence_transformers`。

如需复试现场稳定演示，可临时设置：

```env
DEMO_MODE=true
EMBEDDING_BACKEND=hash
```

Demo 模式使用本地双语预置来源并展示检索片段，不冒充实时模型生成。支持 RAG、量子计算、React Server Components、Me1ody Demo；超出覆盖范围时返回来源不足提示。完整流程不消耗 Tavily / DeepSeek API 额度，也不会尝试下载精排模型。

## 实验式搜索与证据核查

- 搜索后可选择「混合 / BM25 / 向量」策略，用相同问题比较关键词命中、向量正分、候选与最终来源。
- 默认混合策略用倒数排名融合（RRF）合并 BM25 与 FAISS 候选。向量服务失败时保留关键词结果；轻量 hash 向量不具备语义理解能力，混合模式在无关键词支持时不会仅凭哈希碰撞提供来源。
- 引用审计分开报告编号范围、正文行覆盖率和引用来源。页面标注不代表事实正确，也不宣称已校准可信度；请沿引用核对原文。
- 新检索诊断保存在当前匿名会话的本地数据库中，刷新后仍可查看；旧记录保留，旧库启动时自动添加可空的诊断字段。
- 评测采用独立于 Demo 预置问答的固定合成双语语料，支持四种检索算法对照；详见 [检索升级评测报告](docs/retrieval_upgrade_report.md)。

## 验收命令

```powershell
cd backend
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe scripts\evaluate_demo.py
.\venv\Scripts\python.exe scripts\evaluate_retrieval.py
.\venv\Scripts\python.exe -m compileall -q app scripts

cd ..\frontend
npm run build
# E2E 需让 Playwright 使用已安装后端依赖的虚拟环境 Python
$env:ME1ODY_TEST_PYTHON = (Resolve-Path ..\backend\venv\Scripts\python.exe).Path
npm run test:e2e
```

## Docker Compose

确认 `backend/.env` 已存在后：

```powershell
docker compose up --build
```

访问：

- 前端：http://localhost:8080
- 后端：http://localhost:8000/api/ready

Compose 会把 SQLite 数据放到 `backend-data` volume，并把 HuggingFace 模型缓存放到 `hf-cache` volume，避免每次重新下载模型。

## 复试展示

- 讲解稿与架构说明：`docs/interview_guide.md`
- 离线评测报告：`docs/evaluation_report.md`
- 现场兜底方案：开启 `DEMO_MODE=true`

## Render 上线

项目已提供 `render.yaml`，可通过 Render Blueprint 部署：

- 后端：Docker Web Service
- 前端：Static Site

部署步骤见：`docs/render_deployment.md`

## 无银行卡上线

如果不想使用 Render 绑卡验证，可使用：

- 后端：Hugging Face Spaces Docker
- 前端：Vercel Static Site

部署步骤见：`docs/free_deployment_no_card.md`


## 其他公开项目

[JavaWeb Travel Project](https://github.com/cottioverlook/JavaWeb-Travel-Project) 展示了 Vue、Spring Boot 和 MySQL 如何配合完成旅行查询、下单与模拟支付。
