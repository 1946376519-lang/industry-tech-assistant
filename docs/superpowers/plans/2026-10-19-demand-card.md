# 企业技术需求卡 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 完成一张支持手动填写、可选 DeepSeek 整理、人工核对及 JSON 下载的本地需求卡。

**Architecture:** FastAPI 同时提供页面和 API；原生 JavaScript 管理页面状态与下载，Python 后端负责密钥、模型调用及提取稿校验。模型原稿与可编辑稿分开保存；先交付手动路径，再接入模型，最后验证完整使用过程。

**Tech Stack:** Python 3.12、FastAPI、Uvicorn、Pydantic 2、httpx、python-dotenv；原生 HTML/CSS/JavaScript；pytest、Node 内置测试、Playwright（仅开发验证）。

**Spec:** [已批准设计](../specs/2026-10-19-demand-card-design.md)。使用者已于 2026-10-19 批准本计划，选择由主代理连续开发、完成后独立审查。执行前阅读设计与本计划。

## Global Constraints

- 首版面向本机单人使用；本地服务默认仅监听 `127.0.0.1`。
- 只实现需求卡；论文、专利检索、引用扩展与技术简报属于后续模块。
- 同一张表单支持手动填写与可选 AI 整理；纯手动路径允许描述框为空。
- AI 接口输入拒绝空白文本，长度上限为 6,000 字符。
- 默认模型：`deepseek-flash`；默认地址：`https://api.deepseek.com`；接口：`POST /chat/completions`。
- `response_format: {"type": "json_object"}`；`thinking: {"type": "disabled"}`；`max_tokens` 设为 4,096，单次请求超时设为 60 秒。
- 用户每次点击最多发起一次生成请求，不自动重复付费请求。
- 密钥从本地环境变量或 `.env` 读取；真实密钥不进入浏览器、仓库、导出文件或日志。
- 模型内容和用户输入以文本方式显示。示例不代表真实企业需求或完成产业验证。
- 已有卡片需明确确认替换后才调用 AI；失败保留原有数据；请求期间禁止编辑和再次生成，仍可下载已有有效卡片。
- 不建立服务端历史数据库；首版不实现 JSON 导入；刷新或关闭前提示下载保存。
- 离线测试不调用真实模型；真实调用须待用户本地配置密钥后，单独进行一次明确的小规模验证。

## Review Focus

1. 空白与超长需求：空白、6,000 和 6,001 字符边界分别得到明确结果，无效请求不调用模型（任务 2、3）。
2. 需求含网页代码：`<script>` 等字符串在编辑器及引用区域按文字呈现，不执行（任务 3）。
3. 外部接口报错：不泄漏密钥或原始响应，不自动重试，已有卡片可继续下载（任务 2、3）。
4. 整理后再改描述：导出的当前描述与模型调用时输入分别保存，不能改变模型原稿的引用依据（任务 1、3）。
5. 模型格式不可靠：空内容、截断、非法 JSON、类型错误、引用不在输入中均拒绝采用，不污染当前卡片（任务 2、3）。

---

## 文件与数据约定

| 文件 | 职责 |
| --- | --- |
| `app/__init__.py`、`app/main.py` | 应用工厂、页面与 API 路由、静态文件 |
| `app/config.py` | 本地配置及默认值，不向页面传递密钥 |
| `app/models.py` | AI 输入、提取稿与模型运行结果的严格校验 |
| `app/deepseek.py`、`app/prompts.py` | 一次模型请求、错误转换与需求整理提示 |
| `app/static/index.html`、`app/static/styles.css` | 中文页面、可编辑需求卡与状态提示 |
| `app/static/card-state.mjs` | 纯状态操作、来源标记与导出校验 |
| `app/static/app.mjs` | 绑定表单事件、请求 API、渲染引用、下载文件 |
| `tests/test_manual_app.py`、`tests/test_card_state.mjs` | 手动页面/API 与纯状态测试 |
| `tests/test_deepseek.py`、`tests/test_api.py` | 模拟外部接口的解析、错误及路由测试 |
| `tests/conftest.py`、`tests/test_browser_flow.py` | 浏览器验证；仅在测试夹具注入模拟模型响应 |
| `requirements.txt`、`requirements-dev.txt`、`pytest.ini`、`.env.example` | 运行/开发依赖、浏览器标记、占位配置 |
| `README.md`、`docs/verification/demand-card.md` | 中文安装使用与实际验证记录 |

统一字段：`problem: string`、`goals`、`contexts`、`existing_conditions`、`constraints`（后四者为条目数组）、`open_questions: string[]`。原稿条目为 `{text: string, source_quote: string}`；当前稿条目额外带 `origin: "model" | "manual"`，人工条目的 `source_quote` 为 `null`。空列表不补造内容。

`ModelRun = {source_text: string, model: string, generated_at: string, model_draft: ModelDraft}`；时间为 UTC ISO 8601。`CardState = {input_text: string, model_run: ModelRun | null, current_draft: Draft, edited_by_user: boolean}`。`schema_version` 固定为 `"1.0"`。

导出为 `{schema_version, exported_at, input_text, model_run, current_draft, mode, edited_by_user}`；`mode` 按 `model_run` 是否为空确定。只要求 `problem.trim()` 非空；下载文件名 `demand-card-YYYYMMDD-HHMMSS.json`，编码 UTF-8。

后续任务使用下方接口名称，不另起一套表单或字段。

执行环境：本机可用 Python 3.12.14 与 Node v24.19.0；FastAPI、httpx、pytest、Uvicorn、python-dotenv 及 Python Playwright 需在项目虚拟环境安装。以下 `python` 均指 `.venv/Scripts/python.exe`，`node` 可使用 `C:/Users/19463/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe`；不依赖 PowerShell 激活脚本。优先通过 Playwright 的 `channel="chrome"` 使用已有 Chrome；不存在时才安装 Chromium。

### Task 1: 可独立使用的手动需求卡

**Files:** 创建应用与配置文件、静态文件、两份 requirements、`.env.example`、`pytest.ini`、`tests/test_manual_app.py`、`tests/test_card_state.mjs`；修改 `README.md`。

**Interfaces:**
- Consumes: 无既有产品接口。
- Produces: `Settings(api_key: str | None = None, model: str = "deepseek-flash", base_url: str = "https://api.deepseek.com")`；`load_settings() -> Settings`。
- Produces: `create_app(settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI`。显式传入配置时不加载本地 `.env`；`transport` 供后续模型测试注入。
- Produces: `GET /` 返回页面；`GET /healthz` 返回 `{"status":"ok"}`；`GET /api/config-status` 只返回 `{configured: boolean, model: string}`。
- Produces: ES 模块 `createState() -> CardState`、`setInputText(state, text) -> CardState`、`hasCardContent(state) -> boolean`、`editCard(state, change) -> CardState`、`applyModelRun(state, run) -> CardState`、`buildExport(state, nowISO) -> ExportDocument`。所有操作返回新状态，不修改旧快照。
- `change = {field, action: "set" | "add" | "remove", index?, text?}`；`field` 为上述六个卡片字段。`problem` 只允许 `set`；数组支持按下标增删改。人工新增/改写的证据条目改为 `manual` 并清空引用。`applyModelRun` 复制原稿填入当前稿，来源为 `model`，重置修改标记；此后卡片编辑将标记设为 `true`。仅改变描述不修改该标记。

- [ ] **Step 1: 写手动路径的失败测试。** `test_manual_app.py` 断言无密钥也返回页面、样式与脚本，健康检查正常，配置响应仅有 `configured/model` 且 `configured is False`。`test_card_state.mjs` 断言手动填写、增删与导出后 `mode === "manual"`、`model_run === null`；空技术问题抛出中文错误；AI 原稿应用后人工改写不改变原稿；`setInputText` 不改变原稿输入快照或卡片。
- 手动导出的关键测试 `manual card exports without an AI run`：
  ```javascript
  const state = editCard(createState(), {field: "problem", action: "set", text: "降低设备噪声"});
  const result = buildExport(state, "2026-10-19T00:00:00Z");
  assert.equal(result.mode, "manual");
  assert.equal(result.model_run, null);
  assert.equal(result.current_draft.problem, "降低设备噪声");
  assert.equal(result.edited_by_user, true);
  ```
- [ ] **Step 2: 准备测试环境并确认功能失败。** 创建 `.venv`：`& 'C:/Users/19463/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' -m venv .venv`。先建立 requirements：运行依赖为 FastAPI、Uvicorn、Pydantic 2、httpx、python-dotenv；开发依赖引用运行依赖并增加 pytest 与 Playwright。`python -m pip install -r requirements-dev.txt` 成功后，运行 `python -m pytest tests/test_manual_app.py -q` 与 `node --test tests/test_card_state.mjs`，应因应用/状态模块尚不存在而失败，不能把缺少依赖当作预期失败。
- [ ] **Step 3: 实现上述接口与手动页面。** 依赖在任务执行时安装并记录实际版本；生产依赖不包含测试工具。页面含可选描述框、六类字段、增删按钮、来源提示和“下载 JSON”，使用标签与键盘可操作的按钮；输入时同步状态，不每次敲字重建整个表单。示例按钮只填描述；下载用 Blob 并释放 URL。无密钥时禁用 AI 按钮，说明在本地 `.env` 配置。`.env.example` 仅含 `DEEPSEEK_API_KEY=your_api_key_here`、`DEEPSEEK_MODEL=deepseek-flash`、`DEEPSEEK_BASE_URL=https://api.deepseek.com`；占位密钥视为未配置。
- [ ] **Step 4: 验证与说明。** 重跑两组测试应全部通过；`README.md` 写出 Windows 建虚拟环境、安装、复制配置示例及 `python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000` 的步骤。说明此时可完成手动需求卡。
- [ ] **Step 5: 提交。** `git add app tests requirements.txt requirements-dev.txt pytest.ini .env.example README.md`；`git commit -m "feat: add editable manual demand cards and JSON export"`。

### Task 2: DeepSeek 整理接口与提取稿校验

**Files:** 创建 `app/models.py`、`app/deepseek.py`、`app/prompts.py`、`tests/test_deepseek.py`、`tests/test_api.py`；修改 `app/main.py`。

**Interfaces:**
- Consumes: 任务 1 的 `Settings`、`create_app(settings, transport)` 及统一卡片字段。
- Produces: `DemandInput(text: str)`、`ExtractedItem(text: str, source_quote: str)`、`ModelDraft`、`ModelRun`（Pydantic 严格类型，禁止额外字段）；`validate_model_draft(payload: object, source_text: str) -> ModelDraft`。
- Produces: `async generate_card(text: str, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> ModelRun`；可预期错误使用 `GenerationError(code: str, message: str, status_code: int)`，不携带原始响应。
- Produces: `POST /api/demand-cards` 请求 `{"text":"…"}`，成功直接返回 `ModelRun`。错误固定 `{"error":{"code":"…","message":"中文提示"}}`；输入无效为 422，未配置为 503，上游认证为 502、余额不足为 502、限流为 429、超时为 504、网络失败/无效返回为 502。代码分别为 `invalid_input`、`not_configured`、`provider_auth`、`insufficient_balance`、`rate_limited`、`timeout`、`network_error`、`invalid_response`。

- [ ] **Step 1: 写模型与 API 失败测试。** 用 `httpx.MockTransport` 返回模拟响应并计数：合法结果与元信息正确；所有证据片段为输入中非空连续文字；错误 JSON、缺字段、错误类型、额外字段、空/截断输出与伪造引用被拒绝。参数化覆盖上游 401/402/429/500、网络失败、超时；每次最多请求一次，错误内容不含测试密钥或上游原始错误文本。
- [ ] **Step 2: 写边界测试。** `test_api.py` 对空白、非字符串、缺少 text、6,001 字符断言 422 且上游计数为 0；6,000 字符合法输入可成功。无密钥为 503 且无外部请求。检查默认请求地址及全局约束中的全部模型参数。
- `test_invalid_input_never_calls_provider` 的核心断言为 `assert response.status_code == 422`、`assert response.json()["error"]["code"] == "invalid_input"`、`assert len(provider_calls) == 0`；`test_provider_errors_are_sanitized` 断言 `assert "test-only-key" not in response.text`、`assert "RAW_PROVIDER_ERROR" not in response.text`、`assert len(provider_calls) == 1`。计数列表由本测试的 MockTransport 处理器填写。
- [ ] **Step 3: 运行并确认失败。** `python -m pytest tests/test_deepseek.py tests/test_api.py -q`，应因缺少模型模块/生成路由失败。
- [ ] **Step 4: 实现接口、提示与错误边界。** 一次 `httpx.AsyncClient` POST，禁用重试；只有 `finish_reason == "stop"` 的非空内容才解析。先验证结构再校验每个原文片段。提示明确 JSON 字段与示例、保留数字单位比较条件、不补造信息；缺失、歧义、冲突进入待确认事项。`source_text/model/generated_at` 在服务器填写，不取模型返回值。自定义输入错误处理不回显请求正文。
- [ ] **Step 5: 验证并提交。** `python -m pytest tests/test_manual_app.py tests/test_deepseek.py tests/test_api.py -q` 全部通过；`git add app tests`；`git commit -m "feat: add validated DeepSeek demand extraction"`。

### Task 3: 同页 AI 整理与完整流程验收

**Files:** 修改 `app/static/app.mjs`、`app/static/index.html`、`app/static/styles.css`、`tests/test_card_state.mjs`、`README.md`；创建 `tests/conftest.py`、`tests/test_browser_flow.py`、`docs/verification/demand-card.md`。

**Interfaces:**
- Consumes: 任务 1 的全部状态函数与配置响应、任务 2 的生成接口及固定错误结构。
- Produces: 同一页面完成“手动/AI 填入 → 核对修改 → 下载”的完整流程；测试夹具通过 `create_app(Settings(api_key="test-only-key"), transport=MockTransport(...))` 启动临时本地服务，不修改生产代码提供假模型开关。

- [ ] **Step 1: 写浏览器失败测试。** 用 Playwright 下载事件读取实际 JSON 文件：无密钥手填可导出；有卡片时取消整理不发请求；确认后只发一次，请求中编辑/生成按钮禁用，既有有效卡片仍可下载；成功填入同一表单，修改条目后原稿不变且标记正确；失败后保留原卡并可下载。断言修改描述不改变模型输入快照。浏览器夹具使用临时空闲端口并在测试结束关闭服务。
- [ ] **Step 2: 补充不可靠输入验证。** 浏览器断言用户与模型返回的 `<script>`/事件属性字符串按文字显示、无执行；无效输入不发生成请求；用模拟无效返回验证当前卡不被清空。状态测试覆盖人工新增、删除、改回原文、仅修改描述和多次成功整理的修改标记及来源。
- `test_manual_download_without_key` 通过 `page.expect_download()` 获取文件后断言 `assert exported["mode"] == "manual"`、`assert exported["model_run"] is None`。`test_failed_generation_preserves_card` 在模型错误提示后断言 `assert page.get_by_label("技术问题", exact=True).input_value() == "原有技术问题"`，随后下载也应保留该字段。`test_untrusted_text_is_not_executed` 对包含 `window.__executed = true` 的输入与引用断言 `assert page.evaluate("window.__executed === true") is False`。
- [ ] **Step 3: 运行并确认失败。** `python -m pytest tests/test_browser_flow.py -m browser -q`，应因尚未绑定 AI 整理交互而失败；若缺浏览器运行时，先安装测试所需 Chromium 再运行，不将环境缺失记为功能失败。
- [ ] **Step 4: 实现交互与引用核对。** 非空卡先展示确认/取消；确认后锁定编辑，成功才调用 `applyModelRun`，失败仅更新状态提示，finally 恢复控件。页面通过 `.value`/`textContent` 展示文字和引用；展示本次采用原稿的输入快照；不使用模型文本构造 `innerHTML`。下载前调用 `buildExport`，无效时显示中文错误。原稿、未提供、待确认与人工修改有明确文字标记。
- [ ] **Step 5: 完整验证与人工核对。** `python -m pytest -m "not browser" -q`、`node --test tests/test_card_state.mjs`、`python -m pytest -m browser -q` 均通过。打开本地页面人工检查中文排版、窄屏及键盘操作，截图放忽略的 `outputs/`；`git diff --check` 通过。未出现新问题不重复扩大测试范围。
- [ ] **Step 6: 写使用说明与验证记录。** README 给出从空机器到本地访问的顺序、DeepSeek 本地配置位置、两条操作路径与常见错误；说明密钥不发到聊天中。验证记录列出实际测试命令/结果、示例的非真实案例属性；真实模型验证单独标为“未执行：等待本地配置”，不能用离线结果代替。提供一个保留数字/单位/比较条件的示例，另有缺失信息、模糊及冲突输入的人工核对表。
- [ ] **Step 7: 提交并进行最终独立代码审查。** `git add app tests README.md docs/verification/demand-card.md`；`git commit -m "feat: complete manual and AI demand card workflow"`。按所选执行方式完成审查，修复实际问题并重跑受影响验证；不在这一任务中扩展检索功能。

## 真实模型与交付边界

离线完整流程通过后，在本地打开页面交付可验收成果，并将代码推送到现有私有 GitHub 仓库；如使用开发分支则创建可审阅 PR。用户在自己电脑配置真实密钥后，进行一次短输入调用，核对原文引用及数字条件并记录结果；没有密钥时如实列为尚未验证，不妨碍手动路径交付。

## 执行方式建议

建议由主代理在当前会话按三个任务连续实现，再由独立代理审查整份代码。三个任务共享同一组卡片状态与字段，当前规模下这样更容易保持接口一致，用户也只需跟随同一条开发进度。另一个选择是逐任务分别交给实现代理与审查代理。实施前由使用者复核本计划并选择方式。

## 技术依据

核对日期：2026-10-19。[FastAPI 测试文档](https://fastapi.tiangolo.com/tutorial/testing/)支持 TestClient、httpx 与 pytest；[Pydantic 严格模式](https://pydantic.dev/docs/validation/latest/concepts/strict_mode/)用于避免静默类型转换；[Playwright 浏览器文档](https://playwright.dev/python/docs/browsers)说明 Chrome channel 的使用。DeepSeek 参数依据见已批准设计。
