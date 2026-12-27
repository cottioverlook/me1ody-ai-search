# Me1ody 检索与证据工程升级验收

日期：2026-12-27。独立开发分支，保留原 main 与既有重构修复，不部署线上服务。

## 设计

本轮将原本单路向量召回升级为可切换的 **BM25 关键词 / FAISS 向量 / RRF 混合检索**。英文/数字按词、中文按重叠双字词切分，BM25 使用词频饱和、逆文档频率与文档长度归一化。两路候选分别排序后，融合分数为：

`RRF(d) = Σ 1/(60 + rank_i(d))`

用排名而非直接加和不同量纲的分数；每个 URL 最多占两个候选片段，并最终保留最多 5 个来源。模型编码及精排在工作线程运行，缓存限制为 2048 项；向量/精排失败时采用可用结果，不假造分数。轻量 hash 模型不是语义模型，因此混合模式在完全无关键词支持时，不把正向量碰撞当作证据（显式选择纯向量策略则仍可观察其结果）。真实 BGE 语义模式不套用此 hash 特有保护。

引用核查现在区分有效编号、异常编号、已引用来源和正文行引用覆盖，不把代码块或 Markdown 链接的数字误判作引用。它**不判断事实蕴含、来源真伪或语义支持**。前端提供真实检索诊断、引用链接和来源展示，并将诊断随匿名会话保存，旧库只新增可空字段。网页片段被明确标记为不可信数据；这是一层提示约束，不是已验证完备的提示注入防护。

Demo 采用预置双语资料并展示实际命中的片段，超出范围拒答；不声称实时搜索或在线模型生成。修复了 SSE 跨分包导致事件丢失、模型流中断被误当完成、可选追问失败导致正文丢失、异常检索源与不正确的域名子串识别等问题。

## 可复现检索对照

固定 fixture：[22 份合成文档与 26 条查询](../backend/evals/retrieval_cases.json)。22 条标注可回答，4 条明确无相关文档，覆盖英文技术词、中文术语、混合语言、多相关文档与无关问题。由开发者人工构造和标注，与 Demo 预置样例分离；不是第三方盲测、实际互联网语料或学术公开基准。对照在同一文档集、同一 hash 向量下进行，关闭学习精排。

```powershell
cd backend
python scripts/evaluate_retrieval.py --output evals/retrieval_results.json
```

| 方法 | Hit@1（有答案22条） | Recall@3 | Recall@5 | MRR@5 | nDCG@5 | 无关问题拒答 |
|---|---:|---:|---:|---:|---:|---:|
| 原向量 Top-5 | 95.45% | 96.97% | 96.97% | 0.9773 | 0.9680 | 0/4 |
| BM25 | 100% | 100% | 100% | 1.0000 | 0.9964 | 4/4 |
| 正分向量 | 95.45% | 96.97% | 96.97% | 0.9773 | 0.9680 | 0/4 |
| 默认 RRF（含 hash guard） | 100% | 98.48% | 100% | 1.0000 | 0.9957 | 4/4 |

完整逐例排名与标签见 [原始计算结果](../backend/evals/retrieval_results.json)。Hit@1 为首个结果相关的比例；Recall@K 为前 K 条覆盖相关文档的比例；MRR@5 为前 5 条首个相关结果倒数排名平均；nDCG@5 为排名折扣累计增益。

**诚实的限制：** 在首次固定集运行时，未加 hash guard 的 RRF 对无关问题也是 0/4 拒答，发现全为碰撞/无共享关键词的风险后才增加上述保守保护并重跑同一固定集。因此结果不是独立留出集，不能作为泛化准确率。BM25 单独在这批术语匹配素材上有更高的 Recall@3 与 nDCG@5，混合模式并不是所有场景都更强。采用学习向量模型和真实检索源时，需要新增独立人工标注语料、做模型消融与语义引证验证；本轮未测 BGE、Cross-Encoder 在线下载或 Tavily / DeepSeek 真实调用。

## 工程验收

真实 Windows 环境，Python 3.12.10、Node 22.17.0、Playwright 1.66.1 与本机已安装的 Edge。所有测试均使用合成数据、隔离数据库或模拟服务。

| 检查 | 实测结果 |
| --- | --- |
| 合入既有去重修复后的基线 | 39/39 后端测试，前端构建成功 |
| 升级后后端 pytest | 57/57，通过（+18 项；FAISS 的三个已存在 SWIG 警告） |
| Ruff | All checks passed |
| Vue / TypeScript 生产构建 | 成功 |
| Playwright | 5/5，通过：2 项 SSE 分片解析测试 + 3 项真实浏览器 E2E |
| E2E 关键路径 | Windows Edge 无头浏览器，经 Vite 页面→本机 Uvicorn HTTP→实际 SQLite：首次搜索、结果来源链接、诊断、刷新历史、策略切换、未知问题拒答、不同匿名会话访问 404 |
| 数据迁移和故障注入 | 旧消息保留，向量故障降级，搜索服务错误与无资料拒答区分，模型部分流失败不保存 |

实际离线页面截图（合成 RAG 问题；不含个人数据、API Key 或真实账户）：

![离线 Demo 检索证据与诊断](images/offline-search.png)

### 复验指南

见 [README](../README.md)。从 backend 运行 `python -m pytest -q` 与 `python -m ruff check app scripts tests`。安装前端锁定依赖后从 frontend 执行 `npm run build` 和 `npm run test:e2e`。Windows 默认使用已装 Edge；其他系统安装 Playwright Chromium（`npx playwright install chromium`，按提示安装系统依赖），可设置 `PLAYWRIGHT_CHANNEL=chromium`。如果后端依赖在虚拟环境，通过 `ME1ODY_TEST_PYTHON` 指定该 Python 的绝对路径或激活环境后运行。测试自动启动独立的 18127 / 15127 本机端口及临时 Demo 数据库，可通过 `ME1ODY_TEST_BACKEND_PORT` 与 `ME1ODY_TEST_FRONTEND_PORT` 调整；本地生成的 `.me1ody-e2e-*.db`、报告和图片不包含真实用户数据，默认不进入 Git。前端截图也可按测试生成。

尚未验证线上部署、真实 API 服务、语义模型回归、移动端实机或生产负载。未使用真实 API Key，未发生模型费用。

## 前端依赖安全补丁（单独提交）

推送后 GitHub 提示 main 有 12 条开放的 Dependabot 告警（1 critical、2 high、5 moderate、4 low）。读取告警的明确依赖范围后，本分支将 Vite 更新至 6.4.6、DOMPurify 至 3.5.0、source-map-js 至 1.2.2，并依照现有 Dependabot 修复方案将仅开发期的 vue-tsc 升至 3.4.1，消除旧版 minimatch/brace-expansion 传递依赖（brace-expansion override 同时更新到 2.1.7）。官方 npm 安全咨询另外指出 Vue 3.5.34 及其服务端渲染包范围存在高危告警，采用同主版本修复 Vue 3.5.42。

最终锁文件经 `npm ci --no-audit --no-fund` 干净重装、Vue / TS 生产构建及上述 Playwright **5/5** 重新验收通过（27.1 秒，实际本机离线后端和 Windows Edge）。`npm audit --registry=https://registry.npmjs.org` 官方咨询返回 **0 个已知前端依赖漏洞**（critical、高、中、低均 0）。这只是当时依赖咨询库的结果，不意味着整体系统已安全审计；main 未合并，GitHub 的默认分支告警仍保留，后端 Python 依赖未做联网漏洞审计。
