# 结果折叠 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 论文与专利列表逐条默认收起，查看操作不中断且不增加请求。

**Architecture:** 共享原生details包装器保留原article/内容，按稳定ID记住外层展开状态；三个结果渲染器接入。测试模拟原数据源与模型，不调用真实接口。

**Tech Stack:** 原生HTML/CSS/ES Modules、pytest/Playwright、现有Node测试。

**Spec:** docs/superpowers/specs/2026-10-24-result-collapse-design.md

## Global Constraints

- 默认收起且标题/评分/公开号可见；不减少原内容或改导出。
- 展开不调用接口，按需读取与生成仍由原按钮主动触发。
- 同次检索按ID保留外层状态，新检索重置，忽略旧DOM异步toggle。
- 不新增付费模型调用，不自动刷新用户已有页面。

## Review Focus

- 正在查看条目因全文/证据刷新重建DOM：保持外层展开。
- 分数/排序改变导致条目换位置/组：按ID不按位置记忆。
- 新检索返回相同ID：初始收起，旧toggle不能污染。
- 键盘和窄屏：summary可操作且标题分数不溢出。
- 外部标题含危险字符：仍用textContent，下载/来源核对不受折叠影响。

### Task 1: 共享包装器与论文列表（root）
- [x] 先写论文默认折叠/零请求/排序保留/新检索重置浏览器用例，观察失败。
- [x] 实现result-disclosure.mjs与窄屏样式；接入retrieval.mjs，保持原article/评分及内层折叠。
- [x] 跑论文相关浏览器与Node回归。

### Task 2: 两种专利列表（patent_result_collapse）
- [x] 先写默认收起/主动展开/全文一次请求及刷新保留用例，观察失败。
- [x] 共享包装器接入patent-smart.mjs与patents.mjs，保留原状态和锁。
- [x] 旧浏览器准备流程显式展开再操作，保留原断言；跑专利相关浏览器。

### Task 3: 联合验收与记录
- [x] 独立审查，完整离线回归；不把软件测试当模型效果。
- [x] 更新D049、交接与成员日志；记录相关性排查发现但未实施项。
- [x] 只定向本地提交本单元，保留用户旧修改和PDF。

最终记录：1020项Python/80.69秒、160项JS通过，独立审查无可操作发现。实际静态文件5项与工作树一致，原页面未刷新，真实API费用0。定向本地提交结果以Git记录为准。
