# 正式工作台UI Implementation Plan

> **已撤销并由新版替代（2026-10-25）**：用户已确定UI/UX Pro Max为最终UI，旧上线方案停止执行，旧样式与4个部署ZIP/校验文件已删除。本文件只保留历史实施记录，不再是当前上线任务。当前计划见[最终UI接入](2026-10-25-uipro-rollout.md)。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将已确认的原型接入实际业务并交付可部署版本。

**Architecture:** 复用原生控制器，通过外层页面分组及只读概览完成导航；业务状态保持原位。新静态资源使用统一版本目录，本地样式不依赖CDN。

**Tech Stack:** FastAPI、原生ES Modules、CSS、现有IndexedDB及Node/Pytest/Playwright检查。

**Spec:** ../specs/2026-10-25-workbench-ui-design.md

**Status（2026-10-25）：** 本计划批准范围已完成。最终完整离线回归为1207项Python通过、1跳过、1条既有Starlette/httpx弃用提示（160.44秒），以及222项JavaScript通过、0失败；过程子集和较早失败运行不相加。本机8000正式入口已更新并在新标签验证，8011原型与BGE保持；本轮模型/外部数据调用0。独立审查发现的超长编辑后概览旧成功状态已重现并修复，保存/导入的严格校验保留。

完成证据：`outputs/workbench-ui-2026-10-25/pytest-final.txt`、`outputs/workbench-ui-2026-10-25/verification.json`、`outputs/workbench-ui-2026-10-25/formal-overview.png`及`outputs/workbench-ui-2026-10-25/team-deployment/final-audit.json`。最终reviewed源码包90件运行源文件＋1清单、273617字节，SHA256为`8ae047a9282679f726e90f9b372bb293f834fd5d24b14312cfca2dc79bab3eff`，92处入口/模块引用目标齐全。详见[工程日志D056](../../engineering/development-log.md#d056-正式工作台ui接入与本机入口更新)。无服务器/域名，尚未进行容器或公网验收。

## Global Constraints

- 不更改模型、数据源、评分、引用核对或项目协议。
- 无新付费调用；概览不包含原型样本数字。
- 保留原ID、祖先节点及业务hidden/disabled语义。
- 现有分支连续执行，必要分工并行，最后独立审查；不重复请求已批准范围。
- 不推送、合并或公网上线；本机正式入口与部署包更新。

## Review Focus

- 后台渲染重建技术面板时，当前页面分组仍正确。
- 旧锚点、来源选择事件和导入项目后能到达目标页面。
- 在途任务跨页切换保持状态，不新增请求或错误解锁。
- 空项目和旧项目的概览区分真实当前/过期结果。
- 窄屏、长标题、连续模式及动态CSS加载顺序不遮挡操作。

### Task 1: 导航与分组（工作台模块分工，root接入HTML）

Files: 新建app/static/workbench.mjs、tests/test_workbench.mjs、tests/test_workbench_browser.py；修改app/static/index.html、app/static/app.mjs、app/static/technical-workspace.mjs。

Interface: initWorkbench({getSummary})返回{refresh,showPage}。路由overview/demand/search/analysis/brief/all，支持旧锚点及patents别名。data-workbench-view标记外层，data-workbench-part区分技术分析/路线子区；不会触碰其他hidden状态。getSummary为只读实际业务投影。

- [x] 先用路由解析/页面切换/跨页输入/来源事件及默认页面写失败用例并运行。
- [x] 完成新模块与保留ID的正式DOM布局，技术render后通知导航更新分组。
- [x] 新浏览器用例覆盖默认入口及全部展开；跨页后值不变、没有隐式POST，旧来源事件进入分析。

### Task 2: 视觉与实际概览（root）

Files: 新建app/static/workbench.css及workbench-summary.mjs；app/static/app.mjs接入只读概览投影。

- [x] 空项目、过期路线及字段缺失状态先用浏览器/纯函数检查建立断言。
- [x] 实现与已确认原型一致的侧栏、顶栏、卡片、列表、状态标签、窄屏及简报工作区样式。
- [x] 保留现有折叠、表单和打印模板，查看真实恢复项目及390/1440宽度。

### Task 3: 资源版本与部署包（独立分工）

Files: app/main.py、deploy/package.py、相关静态资源/打包测试及deploy/README.md。

- [x] 缺少新静态资源/新版本入口的检查先失败。
- [x] 新增/assets/20261025-workbench模块图入口、保留旧别名；打包包含workbench.mjs、workbench-summary.mjs及workbench.css，继续排除私密文件。
- [x] 定向测试、生成并校验新的源代码包。

### Task 4: 回归、独立审查与本机正式入口

- [x] 既有功能回归通过公开all模式，新增分步页面完整链路及项目导入导出验证。
- [x] 运行完整Python/JS检查；独立审查后修实质问题。
- [x] 仅核对并重启本项目8000进程，保留原型8011与BGE；HTTP/浏览器验证正式入口和已保存简报，不调用模型。
- [x] 更新开发日志、交接、来源表与完成记录，给出入口及包；公网资源缺失如实说明。

### 实际验收补记

- 导航纯函数及浏览器覆盖默认overview、五个页面、公开all模式、旧锚点、选中来源自动进入分析、动态技术面板重新分组、跨页输入与在途模拟请求；跨页不新增请求或解锁业务控件。窄屏菜单、inert、跳到主要内容及切页回顶均有失败复现和修复后检查。
- 概览按实际论文记录及专利公开号并集计数，当前/待采用/过期分开；独立审查复现超限编辑后严格capture抛错导致旧成功数字留存。新增只供概览读取的getOverviewState，无法读取时显示未知；capture/restore仍严格校验。旧项目导入、HTML/JSON导出、PDF按钮及缓存模块图在离线浏览器检查中验证。
- 旧功能测试显式选公开all模式；两个自定义竞态宿主使用main适应侧栏，五客户端恢复测试等待目录数量及控件可用；paper-fault mock显式Settings隔离正式费用账本，流式私有fixture选all。评测超时用例将runner启动时钟固定以隔离checkpoint写盘耗时，仍使用真实asyncio超时/取消断言，另增调用前期限已到0调用用例；未改生产预算逻辑。
- 本机首页与四个版本化资源HTTP 200且MIME正确；Flash仅配置状态为true，正常共享保护enabled、0在途/0排队。包内所需workbench.mjs/workbench-summary.mjs/workbench.css、全部92引用与来源字节一致性检查通过。布局仅参考Tabler，代码/图标自编，无新增组件依赖或外部CDN。
