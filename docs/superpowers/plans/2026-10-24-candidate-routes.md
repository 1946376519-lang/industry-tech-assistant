# 候选技术路线 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 将当前已采用的多专利证据转成可追溯、可采用和独立下载的候选技术路线。

**Architecture:** 前端从未过期矩阵投影出最小冻结输入，后端核对快照/证据/共同条件，建立跨专利引用表，再主动调用一次现有DeepSeek。后端按模型选择复制引文和既有条件结果；前端独立核对响应，保存待采用/当前/历史版本和失效信息。

**Tech Stack:** 现有Python/FastAPI/Pydantic/httpx、原生JavaScript/Web Crypto、pytest/node:test/Playwright；不新增依赖。

**Spec:** [已批准设计](../specs/2026-10-24-candidate-routes-design.md)。使用者明确批准设计并选择连续开发，本计划落实已批准范围，不重新申请同一阶段实施授权。

## Global Constraints

- 矩阵原始选择3—5件、1—8条共同条件；仅纳入ready列，至少1列。非ready列保留排除原因。
- 只核对冻结快照自一致，未重新检查源站最新状态，不认证客户端内容来源。
- 每件正文最多400段/40000 Unicode码点；整个HTTP请求最多2MiB；实际JSON模型消息最多30000 Unicode码点；不截断。
- 每次主动生成最多1次DeepSeek请求、90秒模型超时、4096输出tokens、无自动重试；前端110秒等待。
- 产出0—3条路线；每条1—5项依据、每项1—3个引用；1—5项验证建议。0路线须有原因和待补问题。
- 引用绑定公开号+哈希+单元ID，程序复制原文。完整复制相关专利的全部共同条件，不隐藏冲突。
- 首稿待采用，保留采用/历史/独立备注；变化/迟到结果不写入当前稿；旧稿下载保留旧快照与stale。
- 验收只用合成材料及模拟HTTP，本轮真实API调用0；产业简报、报告导出及新数据源留后续。
- 所有文字以Unicode码点计数；技术依据文本最多300、名称80、子问题300、路线思路600；假设/缺口/待补问题每组最多5条每条200，验证建议每条250；模型正文总量最多5000码点。此为计划落实的输出边界。

## Review Focus

- 非ready列和缺失字段不得混入模型事实；显示来源范围并保留排除原因。
- 重复原句、emoji及不同专利同名unit_id不得串引；原文位置由本地原文重建。
- 换需求、会话或矩阵以及生成中采用新父稿，旧响应不得成为新稿。
- 累积请求体与实际模型JSON的限额均在模型调用前执行；用量未知不填0。
- 无路线、网络失败、非法模型输出和材料不足必须分开；原有采用稿不丢失。

---

### Task 1: 冻结输入、来源核对与单次生成API

**Files:**
- Create: `app/candidate_routes_models.py`, `app/candidate_routes.py`, `tests/test_candidate_routes.py`, `tests/test_candidate_routes_api.py`, `tests/fixtures/candidate_routes_input.json`
- Modify: `app/main.py`

**Interfaces:**
- `CandidateRoutesInput`: confirmed、matrix_id、need_context、conditions、selected_ids、materials、excluded；materials每件为publication_number、source_snapshot、source_hash、evidence、comparison四类元信息/正文投影，不含备注和重复全文。
- `prepare_routes(body) -> dict`: 复用check_source/check_source_metadata/patent_source_hash/build_source_units/checked_draft/selected_comparisons，检查来源与两稿同正文、条件原句/类别/要求集合等价，重建引用表与条件映射。返回input_snapshot、reference_registry、model_payload和materials_index。
- `expand_routes(selection, prepared) -> list[dict]`: 严格选择协议；route_id、title、target_problem、proposal、technical_basis(text/reference_ids)、assumptions、gaps、verification_steps；引用编号e000001起，顺序按材料与其已用原文单元顺序。所用专利及condition_comparisons从引用派生。
- `generate_candidate_routes(body, settings, transport=None) -> dict`: 仅调用DeepSeek；响应`schema_version=candidate-technical-routes/1.0`、input_snapshot、reference_registry、model_selection、routes、no_route_reason、open_questions、model、provider_response_model、generated_at、usage、usage_status、scope_note。
- `POST /api/patents/routes`，沿用RetrievalError；本路由解析前累计请求体限额2MiB。

- [x] 写来源、改哈希/引用、条件映射、非ready排除、数量/消息长度、0路线、跨源同ID、完整条件冲突和模拟API单次请求的失败测试。
- [x] 运行 `.venv/Scripts/python.exe -m pytest tests/test_candidate_routes.py tests/test_candidate_routes_api.py -q`；Expected: 新功能尚不存在而失败。
- [x] 实现严格模型、输入投影核对、跨源引用及生成API；错误区分invalid_input/route_input_limit/route_source_invalid/invalid_routes_response与既有provider错误。不重新获取CNIPA。
- [x] 重跑同命令；Expected: 全部通过，模拟传输记录每次最多1个模型请求、0个外部源站请求。
- [x] 本地提交本任务文件；不得包含用户旧简报、PDF或密钥。

### Task 2: 前端冻结状态、响应核对与版本导出

**Files:**
- Create: `app/static/candidate-routes-state.mjs`, `tests/test_candidate_routes_state.mjs`
- Reuse: `tests/fixtures/multi-patent-fixtures.mjs`

**Interfaces:**
- context=`{multi_state,multi_context}`；复用multiMatrixIsStale与verifyMultiPatentBundle，只读核对当前输入。
- `createRoutesState()`, `confirmRoutes(state,context,checked)`, `beginRoutes(state,context,requestId) -> Promise<state>`, `routesPayload(state)`。
- `acceptRoutes(state,context,requestId,result) -> Promise<state>`, `failRoutes(state,requestId,message)`, `adoptRoutes(state,context)`, `keepRoutes(state)`, `setRoutesNotes(state,notes)`, `routesIsStale(revision,context)`, `buildRoutesExport(state,context,nowISO)`。
- 请求投影及响应需与Task1契约一致；canonical引用表与复制条件在前端独立重建核对。pending请求与pending_revision分开；首稿不自动采用。

- [x] 写确认、ready投影/排除、非法原文/响应拒收、0路线、异步期间漂移、迟到请求、采用/保留/历史/独立备注、stale下载失败测试。
- [x] 运行 `node --test tests/test_candidate_routes_state.mjs`；Expected: 缺模块而失败。
- [x] 实现状态机及响应核对，复用已有Unicode原文单元和来源核对，不修改旧状态协议。
- [x] 重跑同命令及现有multi-patent state/source测试；Expected: 全部通过。
- [x] 本地提交本任务文件。

### Task 3: 页面接线、模拟浏览器验收与交接

**Files:**
- Create: `app/static/candidate-routes.mjs`, `tests/test_candidate_routes_browser.py`, `docs/verification/candidate-routes.md`
- Modify: `app/static/patent-smart.mjs`, `app/static/index.html`, `app/static/styles.css`（仅必要样式）、`README.md`、`docs/engineering/development-log.md`、`docs/engineering/technical-handoff-2026-10-20.md`、`docs/engineering/third-party-sources.md`（若实际文件名不同按现有来源表）

**Interfaces:**
- `createCandidateRoutesPanel({state,context,locked,onConfirm,onGenerate,onAdopt,onKeep,onNotes,onDownload}) -> HTMLElement`。
- 多专利下方增加`#candidate-routes-panel`；共享现有忙闲锁/请求方法，110000ms等待；任何旧功能更新均刷新路线失效提示，不产生自动调用。
- 引文DOM使用textContent，复用createEvidenceCitation；完整显示本路线使用专利的共同条件逐项结果。明确快照核对边界、跨材料推断和模型用量未知。

- [x] 写模拟浏览器用例：确认前不能生成；证据排除可见；生成/待采用/采用；冲突/原文展开；下载快照；失败保留旧稿；新矩阵使旧稿过期；旧检索/对照交互兼容。
- [x] 运行 `.venv/Scripts/python.exe -m pytest tests/test_candidate_routes_browser.py -q`；Expected: 新UI缺失而失败。
- [x] 实现页面及接线、下载，按错误实际阶段说明是否可能已发起模型请求；不把失败写成无路线。
- [x] 重跑本任务浏览器用例、全部JavaScript状态用例及全部Python测试；Expected: 全通过，记录实际唯一测试数，不与历史相加。
- [x] 使用本地合成响应完成截图/下载演示；不访问真实源站或模型。新导出保存校验清单，不包含凭据与非公开企业资料。
- [x] 更新来源采用关系与简明日志，明确Sci2Pol方法参考、已有DeepSeek、BGE与AnchorCite不变；产业简报未完成。独立审查本次完整代码，必要问题逐项RED→GREEN修复。
- [x] 本地提交本任务与设计/计划/日志，不推送、合并或部署；给出本地主界面入口和已知边界。
