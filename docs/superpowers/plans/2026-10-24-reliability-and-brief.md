# 阶段性结果与简报补齐 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 修复有效少量证据无法继续的问题，调查排序异常，并让简报提供可回查的比较与后续取证工作表。

**Architecture:** 保留现有冻结快照、严格来源与采用状态协议。独立修改数量限制、安全拒收诊断和确定性简报阅读辅助；BGE以可复现实测定位后修复。

**Tech Stack:** Python/FastAPI/Pydantic、原生ES modules、pytest/node:test、现有本地BGE服务。

**Spec:** docs/superpowers/specs/2026-10-24-reliability-and-brief-design.md

## Global Constraints

- 本单元零付费API；不自动重试或更换正式服务商。
- 选择1—5件且至少1件ready，来源/引用/共同条件/过期检查不降低。
- 原路线和原文档不改写；辅助建议不是新的技术结论。
- 错误诊断不含原始响应、秘密或任意模型文本。
- 不承诺论文链路、工程成功或覆盖全部成果。

## Review Focus

- 只选1件或选2件仅1件ready：阶段标签准确，仍按实际引用区分推断类型。
- 模型返回恶意字段名/内容、坏JSON、漏条件或未知ID：安全拒收且提示可读。
- 原文含公式但摘要丢失：只提供可核对线索，绝不声称自动补齐缺口。
- 无路线、无匹配回查、相近的无关单元：清楚保留空结果，不制造比较或依据。
- 旧快照、超长备注、HTML危险文本、折叠与打印：沿用既有保护与可用性。

### Task 1: 少量有效材料可继续（partial_evidence_recon）
- [x] 先写1/2/3/5、0/6、单来源及2选1ready的失败测试。
- [x] 最小修改multi-patent-state/multi-patent与candidate_routes_models及对应路线展示；加阶段性范围提示。
- [x] 跑相关JS/Python测试并交接，不改industry-brief模块。

### Task 2: 安全的模型拒收诊断（model_failure_diagnostics_recon）
- [x] 先写坏响应、schema字段、未知单元、漏条件与敏感字段不外泄测试。
- [x] 在共享错误类型、main handler与证据/条件调用层增加兼容的结构化诊断和简短提示；澄清提示词，不放宽校验。
- [x] 跑针对性测试并交接，不改candidate_routes或industry-brief模块。

### Task 3: BGE根因验证（bge_relevance_rootcause）
- [x] 用保存的真实查询/正文查分词、ID与模型处理，限定本地探测，不动阈值。
- [x] 有明确根因再提出最小修复与反例测试；否则保留未解决结论和证据。

### Task 4: 简报阅读与取证辅助（root）
- [x] 新建brief-reading-aids.mjs与测试：同源回查、公式范围、无结果、上限与危险文本。
- [x] 新建共同路线表和按原始条件组织的取证任务；保留旧验证建议、原输入和引用表。
- [x] 接入industry-brief导出与HTML；旧版回退渲染、无路线、跳转/折叠/打印验收。

### Task 5: 合并验收与记录
- [x] 独立审查修复，运行相关及完整离线回归。
- [x] 保存新的派生简报和检查证据，不覆盖原归档。
- [x] 更新开发日志D048、技术交接、团队日志与能力边界；提交范围仅限本单元文件。

## 执行记录

2026-10-24：Task1—4已实现，Task3根因定位完成但保留语义排序反例，不冒充模型质量修复。独立审查无可操作发现；最终离线Python1016、JS160通过。本地应用重启加载后OpenAPI最小选择数1、网页/BGE与DeepSeek配置布尔值均正常；未刷新原页面、未发付费模型请求。归档、日志与定向本地提交属于本单元收尾。

Ruling：不采用拼接中文词或硬编码行业规则来凑排序通过；仅修改默认输入，保留未解决的专利次序反例与低于展示门槛的相关论文。代价是当前仍需人工调整匹配主题和扩大领域验证，不能宣传已全面提升相关性。

Ruling：原文回查为独立导航/取证建议，不注入已采用模型引用表、不自动消除缺口。代价是需要人工核对含义，但不会用词片相似替代语义证据。
