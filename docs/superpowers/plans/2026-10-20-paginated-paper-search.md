# 分页候选获取实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** 取消首批30条即停止的检索限制，提供有覆盖记录的分页获取和分批本机重排。
**Architecture:** OpenAlex普通分页适配产生页面；检索工作流累计去重候选并分批重排，输出NDJSON检查点；前端合并检查点、停止及导出。原JSON接口为同一工作流的聚合包装。
**Tech Stack:** 既有FastAPI/httpx、原生JS、现有本地BGE；无新依赖。
**Spec:** ../specs/2026-10-20-paginated-paper-search-design.md

## Global Constraints

- 每页100；BGE请求最多30，GPU batch3不变。资源保护5000条/64MiB/600秒，均明确记录停止原因。
- DeepSeek、需求卡1.0、固定tanh分数与区间不变；新检索导出3.0。只将检索词传OpenAlex。
- 用户中止或错误保留已取记录与已校验分数；不将部分遍历、动态数量或异常重复页面写为完整。
- 沿用现有隔离工作树feat/paper-search；先离线RED→GREEN，实际外部调用另记，无自动重试。

## Review Focus

- 重复页/空页及报告数量变化能否导致伪完成或无限请求。
- 多批中某批畸形结果、显存/网络失败时是否混入未经校验分数或丢失已验结果。
- 浏览器停止、断流及新旧请求交错是否错配需求快照或覆盖上次记录。
- 大数量渲染/导出/响应上限能否静默遗漏或泄漏原文至外部。
- 分页获取完成与全部相关研究、评分完成是否被界面混淆。

### Task 1: 分页与批量工作流

**Files:** app/openalex.py, app/retrieval.py, app/paper_workflow.py, app/main.py; tests/test_pagination.py及既有接口测试。
**Interfaces:** fetch_work_page(query,page,transport,byte_limit)输出已验证形状的原始页及响应字节数；search_events(body,settings,...)产生start/page/scores/complete/error；search_papers聚合final保持默认JSON，Accept NDJSON走事件流。

- [x] 写多页、跨页去重、分批、全局排序、部分失败、运行上限及完成语义测试；运行观察RED。
- [x] 实现页面适配、覆盖累计、全局去重、批次校验、最终排序与NDJSON路由；保持安全错误和不自动重试。
- [x] 运行新旧非浏览器测试至GREEN；记录结果与实现裁定。

### Task 2: 进度、停止、分段呈现与导出

**Files:** app/static/retrieval-stream.mjs, retrieval-state.mjs, retrieval.mjs, index.html, styles.css; tests/test_retrieval_stream.mjs, test_retrieval_state.mjs, test_pagination_browser.py及旧浏览器。
**Interfaces:** 事件合并器保留已获记录，结束/取消计算分组、覆盖及全局名次；检索状态沿用原需求快照，导出3.0。接收JSON响应兼容旧测试/客户端。

- [x] 新Node状态/断流和浏览器逐页/停止/部分覆盖测试先RED。
- [x] 实现流式读取、可停止控制、覆盖统计和小批呈现；不刷新旧用户页。
- [x] 执行Node与浏览器测试至GREEN，核对下载及窄屏。

### Task 3: 验收、记录与独立审查

**Files:** README.md, docs/verification/paper-search.md, docs/engineering/development-log.md, technical-handoff-2026-10-20.md。

- [x] 使用原有配置启动应用；独立浏览器完成一次真实分页检索及导出，不调用DeepSeek。
- [x] 执行完整pytest、Node与git diff --check，记录实际数量、耗时、失败及边界。
- [x] 请求独立只读审查最终变化；必要修复按RED→GREEN验证。
- [x] 更新简明交接及运行日志；本地提交，不推送/合并或注册系统服务。
