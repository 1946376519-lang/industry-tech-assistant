# 新检索专利闭环可靠性实施计划

> **For agentic workers:** Use superpowers:subagent-driven-development or superpowers:executing-plans to implement task-by-task. Steps use checkbox syntax.

**Goal:** 修复重复源站读取和引用数组超限，用新检索材料实际完成技术简报。

**Architecture:** app实例内持有仅由官方响应填充的受限正文快照；生成层通过可选source_resolver注入；模型内部固定引用槽严格转换到既有1.1。界面流程与持久数据协议保留。

**Tech Stack:** 既有FastAPI/httpx/Pydantic、原生JS、DeepSeek Flash、本地BGE、pytest/Node。

**Spec:** ../specs/2026-10-25-fresh-patent-brief-reliability.md

## Global Constraints

TTL1800s、32条/总8MiB/单条512KiB；单飞最多8route/获取并发2；无客户端缓存写入，无过期或刷新失败回退；原文取得时间和原引用校验保持；不自动重试付费调用；不使用历史底稿作新验收。

## Review Focus

- 同公开号跨route或预期hash不一致不可误用正文。
- 显式刷新失败/新版本及TTL过期后不可退旧快照。
- 客户端取消/并发刷新/退出不得泄漏任务或恢复旧缓存。
- 新wire无效不得退旧解析、截断ID或放松逐字引用。
- 真实新项目刷新后矩阵、采用路线和简报仍有效。

### Task 1: 官方正文快照服务

Files: 新增app/patent_source_cache.py、tests/test_patent_source_cache.py。

Interfaces: OfficialPatentSnapshots(transport=None,fetcher=None,clock=...)；async refresh(body)->dict；async resolve(body,*,expected_hash)->dict；diagnostics()->dict；async aclose()。

- [x] 先写TTL、route/hash、复制隔离、刷新失败不回退、新版本、容量、单飞/取消/关闭失败用例并确认RED。
- [x] 仅缓存官方成功响应，按spec实现并完成定向GREEN。

### Task 2: 固定引用槽模型格式

Files: app/patent_evidence_models.py、app/patent_evidence.py及专属tests。

Interfaces: 新内部固定槽DTO→现PatentEvidenceSelection；generate_patent_evidence原参数后增加keyword-only source_resolver=None，存在时await source_resolver(source_body,expected_hash=body.expected_source_hash)，随后仍走原check_source/hash校验。

- [x] 合法固定槽、第四槽/重复/未知/坏JSON拒收、旧wire兼容、单次调用边界先RED。
- [x] 实现验证后DTO转换、紧凑提示和可选resolver；公开1.1保持，完成GREEN。

### Task 3: 应用装配与条件对照

Files: app/main.py、app/patent_comparison.py、tests/test_patent_snapshot_integration.py。

- [x] 先写fulltext→evidence→comparison共用官方快照、跨app隔离、显式刷新与改hash阻止模型的集成RED。
- [x] 每app实例化服务，全文用refresh，证据/条件注入resolve，退出aclose；加无正文/密钥/查询的GET /api/patent-source-status诊断。
- [x] 定向及全量离线GREEN、独立审查后加载正式8000。

### Task 3a: 真实首测发现的条目约定与简报入口修复

2026-10-25实测追加：1.0固定引用槽已工作，但首张新专利卡因模型列出超过3项技术要点而整稿拒收。将内部2.0的类别条目和待验证问题也改为固定必填槽，空位明确为null；仍严格转换至原1.1，不删减模型输出、不放宽出处验证、不自动重试。1.0与既有unit_ids合法响应保留兼容。

专利简报原入口在专利页内；在“产业技术简报”导航中增加同一份已生成简报的只读镜像，srcdoc与sandbox一致，绑定原文回看，切项目/过期/刷新同步，不新增生成请求，不替代联合分析简报。

- [x] 2.0完整槽、额外/缺失/空技术要点/错误引用先RED后GREEN，并独立复核。
- [x] 只读简报桥接先RED后GREEN，包含引用展开、混合共存、过期、切项目、刷新及零POST增长。

### Task 4: 本次新检索真实闭环

- [x] 记录用量基线、另存新验收项目、重新实际查询并读取2件官方正文。
- [x] 证据×2、相同条件×2、矩阵0调用、候选路线1次并采用、简报0调用。
- [x] 检查引用/未完成项/费用，保存刷新并展示新简报。
- [x] 更新D063日志、来源采用说明、技术交接、易读说明与部署源码包。
