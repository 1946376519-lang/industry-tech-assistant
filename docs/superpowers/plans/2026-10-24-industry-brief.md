# 产业技术简报 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 从当前采用路线零新增模型调用整理可回查、可下载和打印的产业技术简报。

**Architecture:** 原生JS在现有路线状态下生成冻结简报；同一安全HTML函数服务预览、下载和打印。上游变化标记旧简报，不改写原证据、路线或旧下载协议。

**Tech Stack:** 现有JavaScript/Web Crypto、node:test、pytest/Playwright；无新增依赖。

**Spec:** [设计](../specs/2026-10-24-industry-brief-design.md)。按使用者紧急“开始做”的连续开发授权执行，不重复同一目标确认；真实收费测试另批。

## Global Constraints

- 只从当前采用未过期路线整理；生成中/新稿待采用/超长备注阻止。
- 0路线允许证据不足简报；不编造技术事实或新总分。
- 原文、全部条件/冲突、缺口、备注、来源范围完整保留。
- HTML转义、无外部资源、sandbox预览；浏览器打印另存PDF。
- 简报整理及软件验收真实API调用0；不放宽原引用规则。

## Review Focus

- 新旧采用/备注/上下文变化使旧简报stale，下载旧快照而非混入新输入。
- 同名原文单元跨专利正确区分，所有条件引用均可定位。
- 0路线、必须条件冲突/信息不足不被摘要掩盖。
- 特殊字符/伪HTML不执行，窄屏与打印不裁切文字。
- 用量只展示旧生成历史，本次0不冒充旧调用0；来源局限/未获取项不丢失。

### Task 1: 冻结简报与安全HTML

**Files:** 新建`app/static/industry-brief.mjs`、`tests/test_industry_brief.mjs`。

**Interfaces:** `createBriefState()`；`buildIndustryBrief(routeState,context,nowISO)`冻结result/notes并绑定原entry；`briefIsStale(brief,routeState,context)`；`buildBriefExport(brief,routeState,context,nowISO)`；`renderBriefHTML(exported)`。

- [x] 写无采用/待采用/过期拒绝、0路线、完整冲突/引用、XSS、旧快照与备注变化测试，见缺模块失败。
- [x] 实现纯函数，复用路线状态验证；摘要只复制事实/标志和数量。
- [x] 执行`node --test tests/test_industry_brief.mjs tests/test_candidate_routes_state.mjs`，全部通过。

### Task 2: 页面整理、预览与下载

**Files:** 修改`app/static/patent-smart.mjs`、`app/static/styles.css`，新增`app/static/industry-brief-panel.mjs`、`tests/test_industry_brief_browser.py`。

**Interfaces:** `createIndustryBriefPanel({brief,routeState,context,locked,error,onBuild,onDownloadHTML,onDownloadJSON,onPrint})`；每次路线render后渲染简报，复用既有锁机制和下载Blob。

- [x] 用现有模拟routes浏览器夹具，先见新简报UI缺失失败。
- [x] 实现整理/iframe预览/HTML和JSON下载/打印；新简报等待明确点击，变化显示stale。
- [x] 执行相关浏览器用例，检查0额外模型请求；保存桌面/390宽度和打印PDF证据并目视检查。

### Task 3: 回归、独立审查、日志

- [x] 执行全量Python/JS；不把历史/子集重复相加。
- [x] 新上下文只读代码审查；重要问题先失败复现再修复。
- [x] 日志D045、成员阅读版、交接、README与来源表同步，归档合成简报及校验值。
- [x] 定向本地提交本轮文件，保留用户旧简报与PDF，不推送/部署。
