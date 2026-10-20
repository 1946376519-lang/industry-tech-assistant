# 企业技术需求助手

面向企业技术需求的科学资源供需匹配与技术方案辅助生成项目。

## 项目目标

帮助企业研发、技术情报和技术管理人员，从论文、专利等科技资源中寻找与实际需求有关的成果，理解适用条件，并组织形成有来源依据的候选技术方案和技术简报。

中国科协问题清单、行业报告等仅作为背景与选题启发。系统从企业实际需求出发。

## 计划中的产品流程

企业提出技术问题 → 确认目标与约束 → 语义检索与引用链扩展 → 提取文献证据 → 判断适用性 → 生成候选技术方案与简报 → 企业或专家反馈。

简报应区分原文报告的结果、应用推断与待验证事项，并支持回查来源。

## 当前进度

首个需求卡功能已实现：手动填写、DeepSeek 辅助整理、人工修改及 JSON 下载。已完成离线流程测试和一次真实模型调用；科研检索与技术简报属于后续开发。

BGE 重排模型已完成本机独立 GPU 运行验证，使用两组共六段合成材料检查环境及基本排序；这不代表真实论文检索效果已经验证。下一模块的[论文检索与 BGE 重排接入设计](docs/superpowers/specs/2026-10-20-paper-search-bge-design.md)已细化，待复核，网页尚未接入。

- [x] 建立私有 GitHub 仓库，并关联本地工作目录。
- [x] 整理项目目标与框架讨论稿。
- [x] 完成第一个功能的设计与实现：将技术需求整理为需求卡。
- [x] 接入模型 API，完成一次中文需求整理与结构化输出验证。
- [ ] 接入论文检索和证据提取，保存来源与定位信息。
- [ ] 增加专利材料、引用扩展与适用性判断。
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
- [BGE 实验归档](docs/engineering/evidence/bge-probe-2026-10-20/report.html)：保留脱敏的合成材料实验与分数预览，不代表真实企业效果。
- [项目框架讨论稿 PDF](docs/project-framework-v0.1.pdf)
- [首个功能设计：手动填写与 AI 辅助共用需求卡](docs/superpowers/specs/2026-10-19-demand-card-design.md)
- [需求卡实施计划](docs/superpowers/plans/2026-10-19-demand-card.md)
- [需求卡验证记录](docs/verification/demand-card.md)
- [论文检索与 BGE 重排接入设计（待复核）](docs/superpowers/specs/2026-10-20-paper-search-bge-design.md)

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

以下项目用于评估复用与方法参考，尚未完成集成：

- [Ai2 Scholar QA](https://github.com/allenai/ai2-scholarqa-lib)：优先验证问题检索、证据提取与带引用报告流程。
- [PaperQA](https://github.com/Future-House/paper-qa)：固定文献库检索与问答路线的备选。
- [Docling](https://github.com/docling-project/docling)：按需评估 PDF 及表格解析。
- [Sci2Pol](https://github.com/WeiminWu2000/Sci2Pol)：简报组织与评价方法参考。

复用第三方代码时保留相应许可和来源说明。
