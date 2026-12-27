# me1ody-ai-search 合并前检查

**待 Silva 决定是否合并。** [查看完整差异](https://github.com/cottioverlook/me1ody-ai-search/compare/main...refactor/portfolio) · [查看分支说明](../README.md)

## 合并范围与风险

- [README.md](../README.md) 增加引用核对示例、搜索分支图和 Docker Demo 配置命令。
- [流程封面](flow.svg) 描述检索到引用检查的过程。文档不会改动搜索、模型配置或依赖。

**风险**　预置回答不能证明在线搜索质量。首次构建需联网，启动前确认演示模式，避免产生外部 API 费用。保留 README 顶部的 Spaces 元数据。

- [ ] 在 GitHub 检查 SVG、Mermaid 与“本地 Demo”锚点，点开样例预测和评测报告。
- [ ] 使用独立工作副本，按 README 的 Docker Compose 段创建演示配置。已有配置不要覆盖。确认 DEMO_MODE=true，再执行 `docker compose up --build`。
- [ ] 打开 `http://localhost:8000/api/ready` 确认就绪，再打开 `http://localhost:8080`。演示后在同一目录执行 `docker compose down`，保留数据卷。

## 截图缺口

缺少真实 Demo 的来源列表和完成后的引用检查画面。输入“RAG 是什么，为什么适合 AI 搜索？”，先截来源卡片，再等回答结束，截取回答、引用编号与检查结果。保留 Demo 标识，若界面未显示则在图注注明预置数据。不要把五组离线样例分数写成在线准确率。

当前没有把插图当作截图。真实画面须去除密钥、个人数据和无关窗口，记录运行版本、环境和步骤，复核后另行提交。未补拍时保留文字与示意图。

## 合并决定

- [ ] 对照基线 `cad1216b99`，确认差异仅包含上述文件和本清单。若 main 已更新，重新检查完整差异和冲突。
- [ ] 查看 CI 结果，未执行的测试按未验证记录。确认是否接受暂缺截图，选择合并、暂缓或退回修改。
- [ ] 获批后如用 PR 合并，建议 squash 为一个文档提交并记录合并后的 SHA。合并前无需改动 main。

## 回滚

未合并时关闭 PR 或保留分支即可。合并后在已合并 PR 上选择 **Revert**，核对反向差异后通过新 PR 恢复。若按钮不可用，从最新 main 建立回滚分支，对 squash 提交执行 `git revert <实际提交SHA>`，对双亲合并提交先确认第一父提交为原 main，再用 `git revert -m 1 <合并SHA>`。提交回滚 PR，复核 README 和资源引用，保留后续无关修改。不要强推。
