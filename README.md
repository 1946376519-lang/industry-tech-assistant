# 企业技术需求助手

面向企业技术需求的科学资源供需匹配与技术方案辅助生成项目。

## 项目目标

帮助企业研发、技术情报和技术管理人员，从论文、专利等科技资源中寻找与实际需求有关的成果，理解适用条件，并组织形成有来源依据的候选技术方案和技术简报。

中国科协问题清单、行业报告等仅作为背景与选题启发。系统从企业实际需求出发。

## 计划中的产品流程

企业提出技术问题 → 确认目标与约束 → 语义检索与引用链扩展 → 提取文献证据 → 判断适用性 → 生成候选技术方案与简报 → 企业或专家反馈。

简报应区分原文报告的结果、应用推断与待验证事项，并支持回查来源。

## 当前进度

需求卡与学术文献候选检索已实现：手动或 DeepSeek 辅助建卡，人工核对后分页检索 OpenAlex，由本机 BGE 分批重排，查看覆盖统计、分区并下载完整记录。可主动停止并保留已获取候选与已验证评分。科学证据提取、专利检索与技术简报属于后续开发。

BGE 重排使用官方 `BAAI/bge-reranker-v2-m3` 开源权重，以 PyTorch/Transformers 按官方配对示例实现本地服务，未整包引入 FlagEmbedding、未微调。初版30条链路及后续905条分页链路均有真实验收；成功运行不代表匹配质量已验证。详见[检索验证记录](docs/verification/paper-search.md)和[第三方采用来源](docs/engineering/third-party-sources.md)。

- [x] 建立私有 GitHub 仓库，并关联本地工作目录。
- [x] 整理项目目标与框架讨论稿。
- [x] 完成第一个功能的设计与实现：将技术需求整理为需求卡。
- [x] 接入模型 API，完成一次中文需求整理与结构化输出验证。
- [x] 接入 OpenAlex 候选检索、本地 BGE 重排、分区与完整记录导出。
- [ ] 提取科学证据，保存片段与定位信息，评价相关性和适用性。
- [x] 接入官方在线中国专利候选检索，按需读取权利要求与说明书。
- [ ] 增加引用扩展与适用性判断。
- [ ] 生成带证据的技术简报，开展案例评价与反馈迭代。

## 第一个功能：需求卡

在同一张表单中直接填写需求，或输入一段技术需求描述，由 DeepSeek 辅助整理以下信息，再由使用者核对：

| 字段 | 内容 |
| --- | --- |
| 技术问题 | 希望解决什么问题 |
| 目标 | 希望改善的指标或结果 |
| 应用场景 | 对象、环境和使用方式 |
| 已有条件与限制 | 数据、设备、成本、时延等已明确条件 |
| 待确认事项 | 用户未提供、需要进一步澄清的信息 |

手动填写与 JSON 下载不依赖模型密钥；AI 整理作为可选辅助。已有卡片时，需确认替换才调用 AI；调用失败保留已有内容。

验收重点：不捏造缺失的指标、设备或企业背景；用户已提供的关键条件得到保留；输出能在页面中增删、修改和下载，模型原稿与人工修改分别保留。

这是产品的第一个开发步骤，完整产品仍包含检索、匹配与技术简报。

## 资料

- [当前技术交接说明 2026-10-20](docs/engineering/technical-handoff-2026-10-20.md)：已实现功能、模型与论文采用关系、流程、验证边界及可供项目书采用的文字。
- [持续开发日志](docs/engineering/development-log.md)：按批准范围记录后续改动、验证与证据；历史条目标注追溯补录。
- [第三方来源与实际采用方式](docs/engineering/third-party-sources.md)：明确开源权重、官方示例适配、库调用与论文思想。
- [论文检索验证记录](docs/verification/paper-search.md)
- [中国专利检索验证记录](docs/verification/patent-search.md)
- [BGE 实验归档](docs/engineering/evidence/bge-probe-2026-10-20/report.html)：保留脱敏的合成材料实验与分数预览，不代表真实企业效果。
- [项目框架讨论稿 PDF](docs/project-framework-v0.1.pdf)
- [首个功能设计：手动填写与 AI 辅助共用需求卡](docs/superpowers/specs/2026-10-19-demand-card-design.md)
- [需求卡实施计划](docs/superpowers/plans/2026-10-19-demand-card.md)
- [需求卡验证记录](docs/verification/demand-card.md)
- [论文检索与 BGE 重排接入设计](docs/superpowers/specs/2026-10-20-paper-search-bge-design.md)

## 开发方式

GitHub 用于保存代码、文档与修改记录；在本地工作目录开发和运行。

### Windows 本地启动

当前验证环境为 Python 3.12。在项目根目录运行以下 PowerShell 命令，无需激活虚拟环境：

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

在浏览器打开 http://127.0.0.1:8000 。在运行服务的终端按 `Ctrl+C` 停止。

不配置密钥即可手动填写需求卡、增删条目并下载 JSON。下载前至少填写“技术问题”。页面不会自动保存，刷新或关闭前请下载。

### 可选：配置 DeepSeek

在项目根目录创建本地配置文件（已经存在时保留原文件）：

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

在自己的编辑器中打开 `.env`，将 `DEEPSEEK_API_KEY` 的占位值换成自己的密钥，保存后重启本地服务。默认模型为 `deepseek-flash`；也可通过 `DEEPSEEK_MODEL` 修改。操作系统已设置的环境变量优先于 `.env`。不要把密钥发送到聊天中。

### 两种使用方式

1. **手动填写**：直接填写技术问题，按需添加目标、场景、已有条件、限制与待确认事项，然后下载 JSON。
2. **AI 辅助**：在左侧输入需求或填入示例，点击“AI 整理需求”；已有卡片时确认替换。核对右侧结果与引用片段，再修改或下载。

人工修改条目会清除该条目在当前稿中的原文引用，并标记为人工修改；模型原稿保持不变。下载文件同时保存当前描述、调用时输入快照、模型原稿和当前稿；纯手动文件的 `model_run` 为 `null`。重新整理成功会替换当前卡片，需要保留旧卡时先下载。

### 常见情况

| 提示 | 处理方式 |
| --- | --- |
| 未配置模型 | 检查本地 `.env` 或环境变量并重启服务；仍可手动填写与下载 |
| 页面还开着，但无法完成整理；新标签页也打不开本地地址 | 检查应用服务是否仍在运行，按上方启动命令恢复。保留当前页面，服务恢复后可直接重试；刷新前先下载需求卡 |
| 认证失败 / 余额不足 | 检查 DeepSeek 账户和本地配置，不需要重新填写需求卡 |
| 限流 / 超时 / 无法连接 | 稍后再试；应用不自动重试，当前卡片保留 |
| 格式或引用检查失败 | 模型结果未采用，调整描述后再试 |
| 端口 8000 被占用 | 启动命令换为 `--port 8001`，访问相应端口 |

### 开发验证

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
& .\.venv\Scripts\python.exe -m pytest -m "not browser" -q
node --test tests/test_card_state.mjs
& .\.venv\Scripts\python.exe -m pytest -m browser -q
```

浏览器测试使用本机 Chrome；未安装时先安装 Chrome，或运行 `python -m playwright install chromium` 并将测试夹具的启动方式改为默认 Chromium。Node 仅用于状态测试，运行网页不需要 Node。

离线测试通过测试夹具替换外部模型连接，不发送真实请求。真实模型调用需独立记录，不能用模拟结果代表模型质量。

模型 API 密钥只保存在本地配置中。仓库提供配置示例时仅使用占位值，不提交真实密钥、企业非公开材料或本地运行数据。

## 开源基础候选

当前实际使用的是 [BGE 官方开源重排权重](https://huggingface.co/BAAI/bge-reranker-v2-m3)，并参考其 [FlagEmbedding 官方项目](https://github.com/FlagOpen/FlagEmbedding)与模型卡的 Transformers 配对推理示例。项目自身仓库当前仍为私有。

以下项目用于评估复用与方法参考，尚未完成集成：

- [Ai2 Scholar QA](https://github.com/allenai/ai2-scholarqa-lib)：优先验证问题检索、证据提取与带引用报告流程。
- [PaperQA](https://github.com/Future-House/paper-qa)：固定文献库检索与问答路线的备选。
- [Docling](https://github.com/docling-project/docling)：按需评估 PDF 及表格解析。
- [Sci2Pol](https://github.com/WeiminWu2000/Sci2Pol)：简报组织与评价方法参考。

复用第三方代码时保留相应许可和来源说明。

## 论文检索与本地 BGE

在需求卡下方填写“检索词”和“本次匹配需求”。检索词用于 OpenAlex；匹配需求留在本机 BGE 比较。可以手动填写，也可以主动点“生成检索词”调用一次已配置的 DeepSeek；生成后不会自动检索。

点击“检索并排序”后，推荐区显示分数[0,1]，补充区默认折叠、仅收纳[-0.5,0)；低于-0.5的候选保留在完整下载中。缺摘要或重排失败的候选单列未评分。没有推荐时显示真实空状态。原始分、实际采用片段和截断情况可在详情回查，分数不是解决问题的概率。

现有需求卡下载继续使用1.0格式；“下载检索记录”使用paper-search/3.0，包含本次全部已获候选、需求快照、检索词、来源、分数、模型信息与coverage覆盖统计。刷新前请下载，需要核对旧记录时查看其输入快照。

OpenAlex普通分页每页100条，按数据库默认相关性顺序逐页获取；只向它发送检索词。本地BGE每次请求最多30篇、内部GPU batch仍为3，再合并所有已验证评分全局排序；扩大候选范围不会增加DeepSeek调用。OpenAlex用于学术文献，专利使用下方独立的CNIPA官方来源。

运行时显示已取页数、原始记录数及评分量；结果区分别说明获取和评分是否完成。数量变化、重复来源ID、限流或中断不会标成取全；未获取数可能未知。单次资源上限5000条、累计64MiB上游响应或600秒，触限时已获记录保留并明确停止原因；这些是运行限制，未作召回率保证。这里的“获取完成”仅指当前检索式的分页范围，不代表找全全部相关研究。

本机模型服务与应用分别运行。此开发机器已具备独立模型环境和固定版本权重，可在另一个 PowerShell 终端显式启动：

```powershell
$env:BGE_MODEL_PATH = (Resolve-Path './outputs/bge-probe/model').Path
& ./outputs/bge-probe/.venv/Scripts/python.exe -m pip install -r requirements-reranker.txt
& ./outputs/bge-probe/.venv/Scripts/python.exe -m bge_service.main
```

服务只监听127.0.0.1:8765，单worker并常驻加载；另按上方命令启动应用127.0.0.1:8000。模型未启动或加载失败时仍可检索并下载未评分候选。停止各自终端使用Ctrl+C。

新机器需另建模型环境并安装已验证的Python3.12、Torch2.10.0+cu128与Transformers4.57.6，再配置官方固定版本本地权重；仓库不含模型大文件，运行时不自动下载。`requirements-reranker.txt`只增加HTTP依赖，不替换Torch。模型路径仅由本地启动配置提供；可用`RERANKER_BASE_URL`指定本机服务地址，禁止外部地址或环境代理转发本地比较。

## 中国专利在线检索

在“中国专利检索”区选择名称或摘要，填写1–100字符普通关键词，点击“检索专利”。数据来自[国家知识产权局重点产业专利信息服务平台](https://chinaip.cnipa.gov.cn/chinaip/index.html)当前公开网页流程。无需先下载专题库；适配器由本项目编写，未引入专利采集开源项目，也不是正式公开API集成。

每次获取10条，主动点击“继续获取下一页”才继续；已获取页可直接切换。界面保留原始名次、公开号、题录、摘要，显示已获取页数、去重数量及来源报告数量。最多500页/5000个来源位置；源站拒绝、空响应、布局变化或超时会明确失败，不冒充零命中。

点击某件“读取中文全文”后，重新核对原查询、页码、位置及公开号，再读取中文权利要求与说明书，保留段落标识。未返回的部分单独说明；没有附图、PDF和法律状态。查询会发送给官方来源，需求卡仅保存在本页快照。此模块按来源顺序展示，不调用DeepSeek或BGE，尚无专利相关性评分与工业适用性评价。

“下载专利检索记录”导出`cnipa-patent-search/1.0`，包含已获页面、原需求快照、覆盖数量、已读正文和失败原因。刷新或关闭前先下载；新检索失败时保留原记录。公开“电机散热”验收获取前两页20条并成功读取一件正文，不能据此承诺全库覆盖或长期稳定性。详见[验证记录](docs/verification/patent-search.md)。
