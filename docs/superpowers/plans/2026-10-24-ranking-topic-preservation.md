# 匹配主题保留 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 生成专利检索方案不再覆盖当前匹配主题，完整企业需求继续保留。

**Architecture:** 状态应用只写方案/查询字段，UI分开显示当前输入和原AI建议。保持现有协议、冻结记录及按需单次调用，提示词同步主题与约束分工。

**Tech Stack:** 原生ES Modules/DOM、Python/httpx、Node测试、pytest/Playwright。

**Spec:** docs/superpowers/specs/2026-10-24-ranking-topic-preservation-design.md

## Global Constraints

- 不覆盖ranking_query/ranking_manual/need或旧记录；原建议仅另存展示。
- 默认继续随技术问题更新，人工输入继续保留。
- 不变更schema、模型、分数、阈值或新增调用；本单元零真实API。
- 完整企业条件留在需求和下游证据/条件链路。

## Review Focus

- 有预算/部署/停机限制的完整需求：生成方案后条件和人工匹配主题均保留。
- 未人工编辑的默认主题：生成方案不将其误标manual，后续需求变化仍正常同步。
- 旧记录/分页/在途快照：新方案不回写已保存的评分输入或出处。
- 无效、空或超长模型建议：严格拒收，不能因为未采用就跳过原校验。
- UI建议文本含危险HTML或与当前输入不同：纯文本显示并明确未自动应用，实际请求/下载使用当前主题。

### Task 1: 状态与UI（root）
- [x] 新增默认/人工/完整条件/冻结快照与请求用例，观察覆盖错误。
- [x] applySmartPlan仅更新plan/queries；UI显示原建议与未应用说明。
- [x] 浏览器新用例先失败再通过；迁移原make_plan准备流程，使主题显式输入而非依赖旧覆盖行为。

### Task 2: 主题提示词（plan_topic_prompt_alignment）
- [x] 用模拟请求先验证旧提示错误，再改为简短主题/适用性条件分工。
- [x] 保持用户输入及单次请求/输出协议，跑相关Python测试。

### Task 3: 验收与记录
- [x] 独立审查及完整离线回归，记录实际结果和语义边界。
- [x] 更新D050、成员日志、技术交接与验证；仅保存本单元文件。

执行记录：1024项Python/79.45秒、164项JS通过；独立审查无可操作发现。单独重启应用后网页/配置/BGE健康正常，3项静态文件一致，原页面保留，真实API费用0。语义质量边界见验证记录；定向本地提交以Git记录为准。
