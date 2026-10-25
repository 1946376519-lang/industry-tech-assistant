# 最终UI/UX Pro Max接入 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 以用户确认的UIUX预览替换旧界面上线方案，交付真实本机程序与新版部署包。

**Architecture:** 业务控制器和项目协议保留，替换视觉壳层、概览排版及样式；统一新静态模块图，撤销旧发布包。概览只读已有实际状态，预览JS及样例数据不进入正式产品。

**Tech Stack:** FastAPI、原生ES Modules/CSS、IndexedDB、pytest/Node/Playwright、既有部署打包器。

**Spec:** ../specs/2026-10-25-uipro-rollout-design.md

## Global Constraints

- 用户已批准此最终UI及连续实施，复用feat/paper-search隔离worktree。
- 不删除用户项目、不改模型/数据源/证据协议，无新付费调用。
- 新资产uipro.css，版本/assets/20261025-uipro；保留原业务DOM ID与hidden/disabled语义。
- 旧发布件清理前核对绝对路径、内容与用途，Windows使用LiteralPath，不递归删除推导的未核对目录。
- 不公开部署、推送或合并；更新本机正式服务和可部署包。

## Review Focus

- 空项目必须显示真实空状态，预览文本和假计数不得进入正式界面。
- 导入旧项目后阅读、路线、简报与来源快照仍一致。
- 切页与渲染不能触发模型请求、解锁在途按钮或抹掉未保存输入。
- 来源锚点、折叠、all模式、动态分析/简报分组继续有效。
- 手机菜单与长文本无页面溢出，源代码包必须完整且不含密钥或过期UI资产。

## Tasks

### 1. 正式壳层与真实概览（root）

Files: app/static/index.html、workbench.mjs；复用workbench-summary.mjs/app.mjs。

- [x] 核对并保留表单/输出ID及动态宿主；用已有导航和恢复浏览器用例作基线。
- [x] 替换侧栏、顶栏、五页标题及overview为已确认Bento布局，实际summary安全填充。
- [x] 菜单断点统一1023，保留旧锚点/all模式/动态分组/输入和在途行为。

### 2. 最终视觉样式（独立分工）

Files: 新app/static/uipro.css；旧workbench.css由root移除。

- [x] 从已确认预览适配真实DOM与动态技术视图，样式不影响业务hidden状态。
- [x] 检查五页面、375/768/1440、长标题、折叠、焦点和打印入口。

### 3. 静态资源与部署（独立分工）

Files: app/main.py、deploy/package.py、相关资产/打包测试及deploy/README.md。

- [x] 将资产检查切换为uipro.css与新版统一模块图，并验证旧UI不再被打包。
- [x] 定向pytest通过；root完成后生成最终包并核对引用与排除项。

### 4. 撤销旧发布、回归和交付（root＋独立审查）

- [x] 精确核对并删除旧部署ZIP和旁文件，旧计划/说明标记已撤销由本版替代。
- [x] Node与Python回归、独立代码审查、真实已保存项目零API恢复与浏览器检查。
- [x] 核对8000监听进程后更新，仅重启本项目服务；验证新入口与资源。
- [x] 更新D059、技术交接、来源表、成员日志和README，交付入口与新版包。


## 完成记录（2026-10-25）

最终Python1209通过、1跳过、1既有弃用提示（169.20秒），JavaScript222通过。此前完整运行仅1项旧路径断言失败，按批准的新资产前缀更新后全量重跑通过；不改变产品规则或放宽行为断言。10项浏览器子集纳入全量，不累加。独立审查无Critical/Important，176原ID和50原表单标签保留；公开存档案例恢复2阅读/1路线及新简报成功，0新增模型/检索请求。8000已切换并核对关键资产200、DeepSeek配置与费用保护；8765 BGE保持。旧workbench.css、4个旧ZIP/校验文件已删，旧计划撤销，新部署包90源文件＋清单完成逐字节及引用核对。详见outputs/uipro-rollout-2026-10-25/verification.json及工程日志D059。
