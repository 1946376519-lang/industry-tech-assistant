# 论文检索主动诊断与本地恢复 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox syntax.

**Goal:** 空推荐和额度失败可在页面解释与恢复，已有论文无需重新下载就能重排。

**Architecture:** app持有OpenAlexAccess状态；现有流水线可注入其page_fetcher；独立batch重排API只复用BGE。前端默认主题/诊断/逐批进度保持现有记录和保存方式。

**Tech Stack:** FastAPI/httpx/Pydantic、原生JS、现有本地BGE、pytest/Node/Playwright。

**Spec:** ../specs/2026-10-25-paper-recovery-design.md

## Global Constraints

- BGE权重/revision/分值阈值保持；新增付费生成和自动重试均0。
- 原文及来源取得时间保持，获取上限仍5000条/64MiB/600秒。
- 重排每批1—30件、请求4MiB，历史仅保留2轮评分摘要；未完成不混入旧分。
- 不自动覆盖人工主题；不更改专利默认输入；不申请或显示密钥。

## Review Focus

- 429恶意正文/缺字段不能误报额度0或泄露provider内容。
- 冷却到期/不同app隔离；新实例不得继承其他key状态。
- 改query后重排旧论文不能冒充新查询来源；不改retrieved_at。
- 中途失败/取消、缺摘要/坏batch不能继承旧评分冒充完成。
- 旧项目恢复、长人工输入和保存事务不丢数据；本地重排不发源站或生成请求。

### Task 1: 来源状态与冷却

Files: app/openalex.py，新增app/openalex_access.py及专属测试。接口OpenAlexAccess(transport=None,api_key=None,clock=...)；async fetch_page(query,page=1,byte_limit=None)->(payload,size)，snapshot()->safe dict。

- [x] 用MockTransport验证预算明确耗尽、普通429、无/坏headers、恶意响应不泄露、状态冷却/到期/隔离/并发，确认RED。
- [x] 仅完整可信字段分类预算失败，保存有限恢复时间与安全状态，实现0自动重试及GREEN。

### Task 2: 本地重排批次

Files: 新增app/paper_rerank.py及专属测试，不改main。接口PaperRerankInput、PaperRerankBodyLimitMiddleware、async rerank_paper_batch(body,settings,transport=None)。成功返回schema_version=paper-rerank-batch/1.0,status=succeeded,scores=[原评分字段],metadata；失败抛安全RetrievalError。

- [x] 用合成MockTransport先证实唯一ID/30件/长度/4MiB、失败原分不混合、metadata/ID完整校验和0外部模型/数据源调用，确认RED。
- [x] 原rerank_papers适配本地输入，严格返回并GREEN。

### Task 3: 页面与可恢复状态

Files: app/static/retrieval-state.mjs、retrieval.mjs、index.html，新增纯状态/恢复模块和专属Node/browser测试；需要时修改retrieval-stream.mjs。

- [x] 新用户默认随短query、manual保留、主动重置、旧项目输入/评分分离先RED。
- [x] 诊断具体原因计数与操作、来源状态提示/到期、两类失败不混淆先RED。
- [x] 多批完成/失败/取消/缺摘要、来源时间、历史上限、query变更和保存刷新；重排0源站/0生成调用先RED。
- [x] 实现上述页面/状态并定向GREEN，人工主题与专利行为保持。

### Task 4: 根装配与验收

Files: app/main.py、app/paper_workflow.py、app/retrieval.py、deploy/package.py及集成/资产测试。

- [x] 注入page_fetcher到JSON/NDJSON同一源状态，新增GET来源状态与POST本地批次、middleware，先集成RED后GREEN。
- [x] 独立审查、完整软件回归；仅无在途重启8000，BGE不重启。
- [x] 正式页面用保存的公开材料测试独立本地恢复，检查分数/原因/刷新及调用边界；不反复请求已耗尽OpenAlex或付费API。
- [x] 更新D066、成员说明、技术交接、来源表与最新源码包；保留此前成果和无关修改。
