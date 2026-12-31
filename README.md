---
title: Me1ody AI Search Backend
emoji: 🔎
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 7860
---

# Me1ody AI Search · 带来源的 AI 搜索

![Query → Sources → Answer → Citation audit](docs/flow.svg)

输入一个问题，例如「RAG 为什么要先检索再生成？」，页面会逐步展示检索结果和回答。读者可以沿着回答中的引用编号回到来源，核对原文是否支持这个结论。

**体验有两种方式。** 想先了解界面和处理流程，可以按下文开启 Demo，使用预置材料和回答。想查最新资料，需要关闭 Demo，配置 Tavily 和 DeepSeek 的密钥。两种模式都可以从同一个问题开始，比较来源列表和引用。

**技术栈：** FastAPI · Vue · SQLite · RAG · Tavily · DeepSeek

## 本地运行截图

![Demo 回答、引用编号、两条来源和引用审计结果](docs/screenshots/demo-rag.png)

2026-12-28 在 Windows 上用 Chromium 156 实测，前端端口 5173，后端端口 8000。输入「RAG 为什么要先检索再生成？」后截取结果页。这里使用 `DEMO_MODE=true` 和 `EMBEDDING_BACKEND=hash`，来源及回答来自预置材料，页面中的耗时不能用来衡量线上模型性能。

## 先试一次引用核对

在 [本地 Demo](#docker-compose) 中输入「RAG 是什么，为什么适合 AI 搜索？」。找到回答中的 `[1]`，对照来源卡片，再打开原文。可以从 [预置材料](backend/app/services/demo.py) 了解演示数据如何生成。

| 检查哪一层 | 如何判断 |
| --- | --- |
| 引用编号 | 编号是否指向本次返回的来源？若只有两个来源，`[3]` 就越界了。 |
| 证据内容 | 原文说检索能提供外部上下文，能否据此推出“检索能消除所有幻觉”？这一步需要阅读原文。 |
| 评测范围 | 对照 [评测输入](backend/evals/demo_cases.json) 和 [样例预测](backend/evals/sample_predictions.json)，区分固定样例得分与实时搜索表现。 |

## 搜索流程

```mermaid
flowchart TD
  A[Vue 提问] --> B[FastAPI 搜索接口]
  B --> C[在线检索或预置资料]
  C --> D{清洗后有来源吗}
  D -->|没有| E[返回缺少可靠来源的提示]
  D -->|有| F[按配置检索片段与重排]
  F --> G[流式返回回答]
  G --> H[检查引用编号并返回追问]
  H --> I[(SQLite 会话记录)]
  E --> I
```

[搜索流程源码](backend/app/services/synthesis.py) 中的 `run_search_pipeline` 会依次发出阶段、来源和文本事件。没有可靠来源时会提前结束，避免把缺少证据的结果作为正常回答展示。

## 一次搜索经过哪些步骤

1. [搜索接口](backend/app/routers/search.py) 接收问题。[来源处理](backend/app/services/source_processing.py) 清理网页文本、去除跟踪参数，并限制单个域名占据的结果数量。
2. [向量检索](backend/app/services/vector_store.py) 从候选材料中寻找相关片段，[重排模块](backend/app/services/reranker.py) 调整证据顺序。这是检索增强生成（RAG）中为回答准备上下文的部分。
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
DEMO_MODE=false
SESSION_SECRET=replace-with-a-random-secret-at-least-32-bytes
```

不要提交 `.env` 或数据库文件。`SESSION_SECRET` 用于签名匿名会话的 HttpOnly Cookie。私有历史列表和会话详情按签名会话隔离。已分享的会话也可由持有分享链接的人查看，无需原浏览器的 Cookie。请勿分享敏感内容。

Docker Compose 默认使用 `EMBEDDING_BACKEND=hash`，避免在容器构建时下载 PyTorch 和 HuggingFace 模型；本地开发默认仍使用 `sentence_transformers`。

如需复试现场稳定演示，可临时设置：

```env
DEMO_MODE=true
EMBEDDING_BACKEND=hash
```

Demo 模式会使用本地预置来源和预置回答，完整跑通搜索召回、结果处理、RAG、流式回答、引用审计和历史保存流程，但不会消耗 Tavily / DeepSeek API 额度。

## 验收命令

```powershell
cd backend
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe scripts\evaluate_demo.py
.\venv\Scripts\python.exe -m compileall -q app scripts

cd ..\frontend
npm run build
```

## Docker Compose

首次体验只需要 Docker Compose 和 Python 3。下面的命令在仓库根目录运行，用独占创建模式生成本地演示配置。若已有 `backend/.env`，请跳过创建命令，在原文件中确认 `DEMO_MODE=true`，避免意外调用付费接口。

```powershell
python -c "import secrets; f=open('backend/.env','x',encoding='utf-8'); f.write('DEMO_MODE=true\nSESSION_SECRET='+secrets.token_hex(32)+'\n'); f.close()"
```

确认配置后启动两个服务。首次构建需要联网下载依赖。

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

## 可选托管方案（有账号与计费条件）

以下组合不保证免绑卡或免费。个人账号新建 Docker Space 需要 PRO 订阅，CPU Basic 无小时费不代表免订阅。只做演示可使用上面的本地 Demo。

- 后端：Hugging Face Spaces Docker
- 前端：Vercel Static Site

部署步骤见：`docs/free_deployment_no_card.md`

## 其他公开项目

[JavaWeb Travel Project](https://github.com/cottioverlook/JavaWeb-Travel-Project) 展示了 Vue、Spring Boot 和 MySQL 如何配合完成旅行查询、下单与模拟支付。
