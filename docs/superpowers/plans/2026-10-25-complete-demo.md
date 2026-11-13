# 1—4项联合交付 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 检索质量有可复查对照，完整项目可恢复，论文与专利共同进入分析及简报，并完成一组真实模型案例及费用报告。

**Architecture:** 原功能保留，在通用原文/单元协议上新增联合工作台；本机引用图项目快照保存所有工作台。根代理以受守卫本地实例统一运行真实验收，其他开发测试全模拟。

**Tech Stack:** FastAPI/Pydantic/httpx、原生ES Modules/DOM、IndexedDB、Web Crypto、pytest/Playwright/Node。

**Spec:** docs/superpowers/specs/2026-10-25-complete-demo-design.md

## Global Constraints

- 全轮DeepSeek Flash最多7次、预算2元、不自动重试；旧账本不复用，付费仅根代理执行。
- 论文真实kind/source_id，不伪造专利编号；依据全文/片段/摘要范围明确。
- 模型选择ID，程序复制原文；完整条件、严格引用与过期边界保留。
- 保存恢复零模型，秘密不落包，坏文件不得部分覆盖。
- 软件检查、真实调用、语义判断与工程效果分别记录。

## Review Focus

- 论文与专利ID/原文单元碰撞：按类型和source_id独立、不能跨来源误引。
- 改需求/原文/条件/采用稿或导入图：旧结果不自动变为当前，必要身份关系可恢复。
- 原型键/循环/超限/坏引用/在途请求的项目文件：拒绝且保留现有数据，无付费调用。
- 摘要或片段材料：不冒充全文或原文明示局限；不相关材料明确排除。
- 第8次、重复stage、超预算、失败用量未知：发送前阻止/保留账本，不重置凑通过。

### Task 1: 质量对照与公开正文（network_case_preflight）
- [x] 可移植固定多主题题录/相对次序及CLI，先mock检查后本机最多64配对实测。
- [x] 合法取得一篇对应网络主题公开正文，保留原件、范围、许可/来源与指纹，不绕过访问控制。
- [x] 输出误排、阈值隐藏、样本边界和用时，全部本机推理零付费API。

### Task 2: 项目保存恢复与原页面桥接（budgeted_case_harness_recon）
- [x] 有界图协议/共享身份/冻结节点与坏导入事务测试先失败再实现。
- [x] IndexedDB自动存储、JSON导入导出，三工作台及需求/联合工作台capture/validate/restore。
- [x] 论文/专利卡片按钮派发原文材料；app初始化联合工作台，保存恢复不请求模型。
- [x] 浏览器刷新恢复、导出导入、错包保留、来源/版本及无API回归。

### Task 3: 通用原文→证据/条件→联合路线/简报（mixed_science_analysis）
- [x] 新严格通用source/analysis/route协议与源单位哈希，mock错误/漏条件/误引用例先失败。
- [x] 单材料一次证据+条件API、1—5材料联合路线API；明确不相关排除。
- [x] 联合工作台、原文导入、确认/采用/过期、引用/范围、HTML/JSON简报与打印；项目验证接口。
- [x] API注册/host接线由根代理完成，应用入口由Task2完成；旧文件互不改写。

### Task 4: 预算守卫与真实案例（root）
- [x] 核对现价、守卫锁/预留/未知/重复stage/第8次离线测试。
- [x] 守卫本地实例真实检索/选材→正文→确认条件→两类分析→采用→联合路线→简报，保留逐步事件及失败。
- [x] 导出完整项目，刷新/导入恢复后无需重调模型即可展示同一简报；核对出处与完整条件。

### Task 5: 联合收尾（root+独立审查）
- [x] 独立代码/真实工件审查及必要修复，完整离线回归。
- [x] 程序/完整项目/简报/演示说明/运行报告一起交付；日志D051、交接及来源表同步，定向本地提交。

## 实施结果与偏差

四项程序工作完成并在常用8000页面恢复真实项目。OpenAlex当前限流，在线论文召回步骤未成功，明确使用官方arXiv全文及历史CNIPA快照继续；不将整个新在线检索伪称通过。6次Flash（3接受/3拒收）保守0.265240元，2阅读/1条论文应用推断路线/1简报；32引文自一致，解释分类仍有问题，5硬条件均信息不足。Python1075、JS189通过；3个重要审查发现已修并独立复核。详见../../engineering/complete-demo-2026-10-25.md。
