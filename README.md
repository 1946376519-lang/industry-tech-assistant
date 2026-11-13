# 研桥 · 产业技术需求助手

研桥帮助产业研发人员从设备或工艺问题出发，检索论文与中国专利，逐项核对文献依据与应用条件，形成供研发讨论和后续验证使用的技术简报。

**需求梳理 → 论文与专利检索 → 技术分析 → 候选路线 → 技术简报**

## 一次调研怎么做

| 工作台入口 | 操作 |
| --- | --- |
| 研究工作台 | 在「我的项目」中新建或恢复项目。 |
| 需求梳理 | 手动填写技术问题、目标、场景、已有条件、限制和待确认事项，也可主动使用「AI 整理需求」。核对需求后开始检索。 |
| 论文与专利 | 论文侧填写检索词和匹配主题，再点「检索并排序」。专利侧可按名称或摘要单组查询，也可填写最多四路关键词后点「多路检索并排序」。展开候选查看摘要、分数和来源。 |
| 技术分析 | 将选中的论文或专利加入工作台，也可粘贴材料或导入 UTF-8 TXT。核对材料取得范围并确认 1–8 条共同条件，逐份分析和采用技术阅读。 |
| 产业技术简报 | 生成并核对候选路线，采用后点「预览零调用简报」。可下载 HTML、JSON，或通过浏览器打印另存为 PDF。 |

分析按条件标记「一致」「冲突」「信息不足」，保留判断依据和可回查的原文。简报汇总采用的技术路线、来源、证据缺口和验证建议。需求、材料或条件变化后，相关旧结果会标记为过期。单独处理专利时，可在专利页读取正文、生成证据卡与条件对照，再整理多件专利和专利简报。

### 检索与评分

- **论文。** OpenAlex 提供题录和可用摘要。将摘要加入分析时会保留取得范围，需要更多内容时可在技术工作台补充已取得的正文。已有候选可用「仅重排已有论文」重新评分，这一步只使用本地 BGE。
- **专利。** 候选来自国家知识产权局重点产业专利信息服务平台。选中记录后，「读取中文全文」获取该平台实际返回的权利要求书和说明书文字。候选和分数显示在下游分析工具之前，推荐区为空时可直接查看其他候选。
- **匹配主题。** 完整需求留在需求卡中，检索和排序使用短主题。专利方案生成后，可核对并点击「采用建议中文匹配主题」，再主动开始下一轮检索和排序。论文、专利结果会提示明显的汉字与拉丁文字差异，使用者可以据此调整匹配主题。提示来自文字特征，翻译需另行完成。
- **评分解释。** BGE 展示分为 −1 到 1。0 及以上列入推荐，−0.5 到 0 之间列为补充（含 −0.5），更低分数可在折叠区查看，缺摘要或评分失败的条目单列。分数用于安排阅读顺序，现场适用性还需核对原文与工况。已保存结果可回查当时使用的主题、分数和取得范围。

### 保存与交接

「我的项目」支持自动保存、手动保存、切换、恢复和另存副本。项目保存在当前浏览器，换设备或浏览器时使用「导出项目 JSON」和「导入项目 JSON」交接。完整项目包含需求、检索结果、采用的阅读、路线和简报。单独下载的需求卡、检索记录或简报 JSON 用于查看对应环节。

## 本地启动

首次运行请安装 Python 3.12，并在克隆后的仓库根目录执行以下 PowerShell 命令。网页运行需要 FastAPI 和 Uvicorn，Node.js 用于开发测试。

```powershell
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

打开 [本地工作台](http://127.0.0.1:8000/)。手动填写需求、保存项目及 JSON 导入导出可直接使用。

### 配置检索与生成

在仓库根目录按需从 `.env.example` 复制一份 `.env`。配置后重启应用，系统环境变量优先于文件中的同名字段。

| 配置 | 用途 |
| --- | --- |
| `OPENALEX_API_KEY` | 在 `.env` 中按需添加，供后端使用自己的 OpenAlex 账户额度。 |
| `DEEPSEEK_API_KEY` | 启用 AI 需求整理、检索建议、技术阅读和候选路线生成。主动点击相应按钮后使用所配置账户。 |
| `DEEPSEEK_MODEL`、`DEEPSEEK_BASE_URL` | 标准启动启用费用保护，使用模板默认的 `deepseek-flash` 和 `https://api.deepseek.com`。 |
| `RERANKER_BASE_URL` | 应用连接本地 BGE 服务的地址，默认 `http://127.0.0.1:8765`。 |

技术阅读和路线生成会向配置的模型服务提交相应的需求、条件或材料。上传前确认材料可发送给该服务。真实密钥保存在本地配置中。

### 启动本地 BGE 排序

BGE 使用独立的 Python 3.12 环境、支持 CUDA 的 NVIDIA GPU、PyTorch `2.10.0+cu128` 和 Transformers `4.57.6`。从官方固定修订取得模型目录，包含 `config.json`、`tokenizer_config.json`、`special_tokens_map.json`、`tokenizer.json`、`sentencepiece.bpe.model`、`README.md` 和 `model.safetensors`。服务启动时校验这些文件。 [BGE 固定版本](https://huggingface.co/BAAI/bge-reranker-v2-m3/tree/953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e)

在第二个 PowerShell 窗口进入仓库根目录，设置实际权重目录后运行。

```powershell
py -3.12 -m venv .venv\bge
& .\.venv\bge\Scripts\python.exe -m pip install "torch==2.10.0" --index-url https://download.pytorch.org/whl/cu128
& .\.venv\bge\Scripts\python.exe -m pip install -r requirements-reranker.txt "transformers==4.57.6"
$env:BGE_MODEL_PATH = "实际权重目录"
& .\.venv\bge\Scripts\python.exe -m bge_service.main
```

在 [应用检索状态](http://127.0.0.1:8000/api/retrieval-status) 核对 BGE 是否就绪。服务不可用时，已取得的候选仍可查看和下载。已有原开发机环境可使用 `Start-Local.ps1` 恢复服务，目录和健康检查见[本地启动说明](docs/verification/local-startup.md)。

## 代码与数据流

| 目录 | 职责 |
| --- | --- |
| `app/static/` | 工作台、检索和评分展示、证据核对、项目保存、简报编排与导出。 |
| `app/` | FastAPI 接口、OpenAlex 和 CNIPA 获取、DeepSeek 调用、引文及条件核验。 |
| `bge_service/` | 本地 BGE 重排。对匹配主题与材料的题名、摘要评分，返回实际评分输入和截断信息。 |
| `evals/`、`tests/` | 独立评测、公开验证样例和软件回归测试。 |
| `docs/`、`deploy/` | 工程记录、验证说明及自托管配置。 |

检索词发往对应来源，匹配主题与候选在本地 BGE 服务中评分。技术阅读先保存原文和条件，生成结果经引文检查和人工核对后进入简报。简报预览、下载及项目恢复使用已保存结果。

## 当前进度

- 已用工业网络容错、航空电推进电机散热两个公开材料案例走通从需求到简报的流程。案例中的候选方向可用于讨论和制定验证任务，现场效果仍待验证。[案例与研究报告记录](docs/engineering/development-log.md#d073-新检索两个科协产业方向并更新完整研究报告)
- 可用仓库内的项目 JSON 恢复一例公开材料工作台，并查看对应简报。[演示项目 JSON](docs/engineering/evidence/complete-demo-2026-10-25/complete-project.json) · [简报样例](docs/engineering/evidence/complete-demo-2026-10-25/real-brief.html)
- 中英文评分对照、专利结果展示修复，以及后续研究报告、申报和答辩准备均记录在工程文档中。[评分对照](docs/engineering/cross-language-scoring-2026-11-09.md) · [技术交接](docs/engineering/technical-handoff-2026-10-20.md) · [开发日志](docs/engineering/development-log.md) · [第三方来源](docs/engineering/third-party-sources.md)

完整测试需要 Python 3.12、Google Chrome、PowerShell 和 Node.js 22 或更新版本。浏览器回归使用 Chrome，模型和外部来源由测试夹具模拟。

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt -r requirements-anchorcite.txt
& .\.venv\Scripts\python.exe -m pytest -q
node --test 'tests/*.mjs'
```

## 部署

仓库提供 Linux NVIDIA GPU 主机上的 Docker Compose 与 Caddy HTTPS 自托管配置。管理员可从当前源码生成部署包，再按部署说明完成服务器与入口验证。[部署说明](deploy/README.md)

2026 年 10 月 25 日的 `v0.1.0-rc.1` 草稿附件对应当时的源码快照。GitHub `main` 用于查看当前源码和进度。[历史候选版记录](docs/releases/v0.1.0-rc.1.md)
