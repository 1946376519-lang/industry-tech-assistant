# 第三方来源、开源资产与实际采用记录

整理日期：2026-10-21。此表区分权重、代码／API、论文思想和数据，以本机代码、保存的模型卡及实验记录为依据。新增或改变采用关系时补录日期、版本、许可来源、调用方式和证据。

### D056 工作台UI参考与实际实现 2026年10月25日

只读调研Tabler、daisyUI、Flowbite、shadcn/ui与Ant Design的官方GitHub仓库及文档，核对核心代码MIT许可证与框架要求，区分官网付费设计资源。用户确认本项目独立原型后，以[Tabler官方工作台](https://github.com/tabler/tabler)及[示例布局](https://preview.tabler.io/)为信息布局参考。正式导航、CSS、SVG线条图标、只读概览投影与新模块图入口均由项目自编，没有复制Tabler组件代码或引入其依赖；不将布局参考写成第三方模型或代码集成。现有FastAPI/IndexedDB/原生ES Modules继续使用，本轮无新增模型、权重、论文算法或字体/CDN依赖。[本轮说明](workbench-ui-2026-10-25.md)。

### D054 报告技术内容与采用关系复核 2026年10月25日

本次只重写报告并核对代码、现有研究工件和引用来源，采用关系保持原记录：BGE官方开源权重与Transformers配对推理适配，AnchorCite官方MIT词法代码用于独立研究工具，Sci2Pol与Ai2 ScholarQA分别提供产业转译和出处组织的方法参考；历史开发期的Kimi API承担独立模型辅助评议。新技术报告按这些实际角色展开模型、代码、方法和研究行动，项目书交接则只保留已完成成果及其故事和创新方法。没有新增提供方调用、权重或第三方安装。

### D053 界面与部署源码包 2026年10月25日

多项目目录、UUID／IndexedDB事务与修订CAS、覆盖保护、原协议导入、四步导航和共享费用状态为自编实现；费用状态GET不调用模型。部署采用[Docker Compose官方配置](https://docs.docker.com/reference/compose-file/services/)和[Caddy官方认证](https://caddyserver.com/docs/caddyfile/directives/basic_auth)、[反向代理](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)、[自动HTTPS](https://caddyserver.com/docs/automatic-https)文档设计，准备Caddy2.11.7-alpine镜像引用、五份包外哈希凭据、无缓冲／无重试及私有转发头设置。这里只编写和本机检查配置，没有安装镜像、运行服务器GPU/TLS或完成真实大陆跨网络试用，不称已集成运行。

打包器为自编Python标准库zipfile／hashlib白名单及逐文件清单；只打包运行源代码、依赖说明和空配置模板，不含原有研究输出、模型权重、私有导出或凭据。PyTorch／Transformers和BGE固定版本不变，没有新的模型调用、训练、开源包安装或来源数据抓取；AnchorCite、Sci2Pol和ProofRAG采用关系与D052相同。[部署方法及全部官方来源](../../deploy/README.md)。

### D052 核心优化与同源评价 2026年10月25日

新增质量提示、必须条件统计、严格平铺路线DTO、SQLite持久费用保护、BGE有界队列和检索取得时间检查均为项目自编，没有训练、向量库或知识图谱。简报1.1增加可重算派生信息，原1.0阅读/路线和旧简报字节保留。DeepSeek Flash本轮5次真实请求，按[官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)核对的保守高峰2／8元每百万tokens估算0.201358元；响应别名不是内部权重版本。剩余1次不用、不自动重试，账本与原响应另存于[本轮清单](evidence/core-optimization-2026-10-25/manifest.json)。

[OpenAlex认证](https://help.openalex.org/api/authentication/)、[错误](https://help.openalex.org/api/errors/)和[价格](https://help.openalex.org/access/pricing/)官方文档用于后端Bearer配置与错误分类；本轮适配模拟响应，不宣称新的在线召回通过，也未实现页面缓存。BGE固定权重、Apache-2.0许可、PyTorch2.10.0+cu128／Transformers4.57.6及评分转换不变，本轮只做队列软件验证，不算新语义排序实测。

AnchorCite0.1.0仍是实际使用过的独立离线MIT代码，联合主链未调用；Sci2Pol仍只借鉴[原论文](https://arxiv.org/html/2509.21493v2)面向读者和依据／启示分层思想，没有其代码或权重。[Ai2 ScholarQA作者项目](https://github.com/allenai/ai2-scholarqa-lib)及[原始RAG论文](https://arxiv.org/abs/2005.11401)仅作证据组织、先取资料再据资料作答的思想背景，未复现其训练、索引、库或指标。ProofRAG未集成，Kimi本轮0次。两份报告保留这些采用区别，不把使用开源资产称为项目本身已开源。

### D051 联合分析、项目恢复与真实简报（2026-10-25）

通用来源/分析/路线协议、IndexedDB引用图保存、严格缓存与版本校验、预算守卫及简报模板均为本项目自编；复用既有FastAPI/Pydantic/httpx、ES Modules/DOM、Unicode和SHA-256，没有新增依赖、训练、向量库或知识图谱。Sci2Pol仍仅参考[论文](https://arxiv.org/html/2509.21493v2)中面向使用者转译、依据/启示分层和结构化简报的思想，没有采用其代码/模型/微调权重/评分器。既有AnchorCite0.1.0官方MIT代码用于独立离线词法诊断，本次联合主链未调用；ProofRAG仍未接入，Kimi本轮未调用。

BGE实际采用关系不变：官方Apache-2.0 `BAAI/bge-reranker-v2-m3`、revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`，PyTorch2.10.0+cu128/Transformers4.57.6、CUDA FP16。8组查询/32对本地真实评分、26相对次序通过但保留1个相关项低阈值，不称总体准确率。DeepSeek Flash真实6请求（3拒收、3接受），响应模型名记录deepseek-flash，未推断内部权重版本；按[官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)高峰2/8元每百万tokens估算0.265240元，不是账单。

公开数据：[arXiv:2507.11250v1官方HTML](https://arxiv.org/html/2507.11250v1)及[摘要页](https://arxiv.org/abs/2507.11250)，摘要页核对CC BY4.0，正文文字空白按块规范化，4,983个非空白词元顺序一致，无删减，原件保留；没有取得图像像素/PDF或核验公式排版。另用既有CNIPA公开专利CN121603458A权利要求/说明书快照，不是新抓取/法律状态确认。企业需求是构造场景。记录及各自SHA见[清单](evidence/complete-demo-2026-10-25/manifest.json)，使用开源资产不等于本仓库或第三方数据已重新公开授权。

### D048 试用后补齐（2026-10-24）

数量/阶段提示、安全模型拒收诊断、路线横表、取证工作表及原文回查均为项目自编；使用既有Pydantic、JSON解析、原生ES Modules/DOM、Unicode码点和SHA256，不增加第三方包或新模型。回查是同路线冻结全文上的词片匹配及共享符号的相邻公式导航，未调用AnchorCite或神经语义检查，也不是新验证依据。Sci2Pol仍仅参考读者导向/依据与启示分层思想，不用其模型、代码或语料；ProofRAG仍未接入。

BGE继续实际使用BAAI官方Apache-2.0权重，固定revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`，PyTorch2.10.0+cu128/Transformers4.57.6本机CUDA FP16，按官方配对示例适配并另做官方方式直接推理核对；FlagEmbedding仍为用法参考，未安装整包或调用FlagReranker。26次本机pair forward/4条唯一公开材料/未训练或改阈值；默认改核心技术问题，语义排序反例保留。DeepSeek提示词澄清但未实调，Kimi未调用；本轮无付费API或CNIPA/OpenAlex刷新。[排查](../verification/bge-relevance-query.md) · [补齐范围](../verification/reliability-and-brief.md)。

### D043 候选技术路线采用补记（2026-10-24）

WF13为本项目自编工程实现：已确认矩阵→可用证据投影/排除原因→冻结来源与完整条件核对→跨专利原文编号表→主动单次DeepSeek→程序复制引文及旧条件结果→前端独立核对→待采用/当前/历史与独立JSON。使用现有Python/FastAPI/Pydantic/httpx和原生JavaScript/Web Crypto，无新依赖、权重、数据源或训练。运行时继续请求现有DeepSeek配置，候选路线超时90秒、输出4096 tokens、不自动重试；旧需求/证据等入口原限额不变。实际底层模型版本缺失时记录未知，不能据别名推断为某组开源权重。

Sci2Pol v2 §2.3.3—2.3.5、§2.4及附录H.7提供面向读者转译、发现/方法/启示分层、章节与整篇质量分开、依据核验的**方法参考**。[原论文](https://arxiv.org/html/2509.21493v2)、[作者项目](https://github.com/WeiminWu2000/Sci2Pol)。未采用其代码、语料、微调权重或评分器，未复现其指标；产业条件复制、跨源引用、路线状态与版本机制是本项目新增工程设计，不能称Sci2Pol已验证的产业模型。

BGE仍实际使用既有官方开源重排权重及配对推理适配，AnchorCite仍是0.1.0独立离线词法诊断；候选路线不调用这两者，也不新增Kimi产品调用。冻结快照核对不是源站最新核对或真实性认证。本轮使用合成数据和模拟HTTP，真实模型/源站/BGE调用均0，不能写成真实方案效果。[验证记录](../verification/candidate-routes.md)、[合成证据清单](evidence/candidate-routes-2026-10-24/manifest.json)。

### D029 AnchorCite轻量核心实际采用（2026-10-22）

用户选择“先完成基础适配与中文验证”。实际安装并导入**AnchorCite 0.1.0官方Python包代码**，许可MIT，Copyright 2026 Ali Abdulla；不是仅引用思想，也不是接入一个新基础模型。固定tag commit `a45371ebe7b7854981e5dab0af5530212b77d6d8`，wheel SHA256 `d6bad02df4d72490bc8c17084effb8b4b7fe38d5d553917a63e5ab608d9938b3`，12个源码/标记文件与tag比较一致。[PyPI](https://pypi.org/project/anchorcite/)、[固定源码](https://github.com/ali1051/anchorcite/tree/a45371ebe7b7854981e5dab0af5530212b77d6d8)、[MIT许可](https://github.com/ali1051/anchorcite/blob/a45371ebe7b7854981e5dab0af5530212b77d6d8/LICENSE)。

WF11为自编离线适配：当前导出稿→本地来源/原引用检查→仅原选引用传入官方`anchor_claim`，显式`LexicalScorer`→再次检查候选码点位置/分数→独立JSON与HTML。另以官方分词/分句函数诊断16条合成对照。包的BM25、句子候选、近似匹配及词汇覆盖代码实际运行；没有修改上游源码或复制整包进仓库。未使用`verify_answer`的通过比例、子句部分命中或英语基准结果作为本项目质量结论。

未安装`[model]`、sentence-transformers或额外torch依赖，未加载其默认`BAAI/bge-small-en-v1.5`和`lytang/MiniCheck-DeBERTa-v3-Large`，没有新权重、训练、模型API或神经语义核验。默认API会按环境选择scorer，显式词法选择避免隐式模型下载；命令行另禁止网络。现有BGE重排权重、DeepSeek产品与Kimi独立评测采用关系不变；ProofRAG未安装或采用。

真实轻量核心16例有3个文字候选，其中2个预设不成立改写仍有候选；纯中文逐字相同也可能无候选，中文条件反向样例得1.0。所有诊断保持未进行语义核验，不包装为正确率、工程判断或正式产品核验通过。输入为人工合成便利材料，无私有企业文本；新增模型调用和费用均0。固定输入、原始报告、清单和边界见[验证记录](../verification/anchorcite.md)。

### D028 企业条件对照采用补记（2026-10-22）

WF10新增自编的条件选择/确认、单件专利对照、严格结果校验及版本导出；复用DeepSeek Chat Completions、CNIPA网页适配、原文单元编号和SHA256，无新依赖、权重、数据源或训练。准备条件不调用模型；用户主动生成时重新核对正文，只发一次DeepSeek请求。BGE只负责前序候选排序，不参与本步，也没有新增Kimi产品调用。本轮软件验收全部为合成资料/模拟响应，真实模型、CNIPA、OpenAlex和BGE推理次数均为0。

文献关系更新为：Sci2Pol的理解/生成/核验分开处理、Ai2 Scholar QA的证据优先与可回查出处是方法参考；案例推理为“把已有知识用于新问题时检查条件并验证”的概念背景。**本项目没有复现其完整算法，未导入这些项目代码、权重或数据；条件清单、三状态协议、ID复制引用和版本状态为自编工程组合。**不能将本功能称为Sci2Pol产业适用性模型、已建专家案例库或经过专家训练。

| 文献与本次核对版本 | 本功能参考点 | 实际采用边界 |
| --- | --- | --- |
| Wu等，*Sci2Pol*，[arXiv:2509.21493v2](https://arxiv.org/abs/2509.21493v2)，2026-02-19；§2.3与附录D | 将理解、生成和核验分开；资料中的研究条件与证据限制须保留 | 方法层借鉴；原作是科学论文到政策简报，不是企业条件对照算法，本步未实现其简报生成/微调 |
| Singh等，*Ai2 Scholar QA: Organized Literature Synthesis with Attribution*，[arXiv:2504.10861v2](https://arxiv.org/abs/2504.10861v2)，2025-07-28；§2.3、§3；[作者项目](https://github.com/allenai/ai2-scholarqa-lib) | 先整理相关证据、再生成内容，并可回查引文 | 方法参考；未安装其库、复制代码或使用其索引、重排模型、评测集；本项目用原文ID选择复制，非照搬其引文抽取 |
| Aamodt与Plaza，*Case-Based Reasoning: Foundational Issues, Methodological Variations, and System Approaches*，1994，AI Communications 7(1):39–59；[作者稿](https://www.iiia.csic.es/~enric/papers/AICom.pdf) | 复用既有解决思路时需要适配新问题并检验 | 概念动机；未建立案例库、案例检索/修正/保留算法或专家训练流程，不能将专利直接等同已验证工程案例 |

以下历史条目保留当时采用状态；截至D028的新参考关系以上表及[条件对照验收](../verification/patent-condition-comparison.md)为准。

### D023 原文单元引用与分批复核采用补记（2026-10-21）

WF08以自编规则将原文分为带Unicode位置和固定编号的单元，由现有DeepSeek JSON接口选择编号，程序复制引文；没有调用新模型、向量库、采集项目或新增第三方代码。限500码点、保留文字/空白、编号/快照核对、推测及采集范围分开保存是本项目工程机制，不宣称新基础模型或原创语义验证算法。

WF09继续通过官方Kimi API辅助复核，但程序自动列出每批最多3项的清单，K3选择依据编号，由程序复制原文。复核中遗漏、超时、格式问题和预算停止分别保存。旧评测提示及字段单独冻结，避免产品数据模型新增字段改变旧实验含义。原有BGE开源权重、FlagEmbedding参考及Sci2Pol仅方法参考的采用关系不变，本次BGE推理为0。

真实追加DeepSeek2次、K3三次，与原账本共20次；请求和已返回型号分别记录，底层权重修订仍未知。所有新调用用量已返回，费用保守约1.20元，含历史未知超时预留的累计估算约9.74元，非实付账单。两件样本的失败、部分复核、分类风险及来源边界见[改造简报](evidence-units-brief-2026-10-21.md)和[脱敏摘要](evidence/evidence-units-2026-10-21/summary.json)。

### D022 独立证据质量评测采用补记（2026-10-21）

WF09新增自编命令行评测编排、异常注入、检查意见校验及整数费用账本；复用现有httpx/Pydantic与CNIPA正文适配器，无新依赖。DeepSeek Flash仍负责正式产出；月之暗面`kimi-k3`仅通过官方API进行评测辅助复核，使用独立密钥、JSON模式、max思考及12288输出上限，未接入产品配置、下载权重、微调或采用其开源代码。

依据[模型说明](https://platform.kimi.com/docs/models)、[K3调用说明](https://platform.kimi.com/docs/guide/kimi-k3-quickstart)、[JSON模式](https://platform.kimi.com/docs/guide/use-json-mode-feature-of-kimi-api)与[官方价格](https://platform.kimi.com/docs/pricing/chat)实现API适配；这是服务调用，不作为开源模型采用。K3思考token纳入输出及预算，模型意见也须核对覆盖和逐字出处；模型间一致不等于专家正确性。DeepSeek本次费用依据[官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)采用高峰未缓存上限。实际调用、用量和不确定费用见[运行简报](evidence-evaluation-brief-2026-10-21.md)及[脱敏摘要](evidence/evidence-evaluation-2026-10-21/summary.json)。

本次没有新增BGE推理、权重或引用论文；BGE与FlagEmbedding的既有采用边界保持如下表。Sci2Pol仍仅为后续简报及分项评价思想参考，没有使用其代码、评测集或微调流程。

### D021 专利证据卡采用补记（2026-10-20）

WF08复用已有DeepSeek Chat Completions服务与CNIPA正文适配器，未新增基础模型或依赖。对单件专利重新读取官方来源并核对正文SHA256后，主动调用一次`deepseek-flash`生成结构化证据；Pydantic结构、章节/段落ID/连续逐字引文检查、版本状态与导出均为本项目自编业务代码。BGE仍仅用于前一步标题摘要排序，不承担证据提取或置信度评价；Sci2Pol未接入代码、数据或权重，不能将本卡称为Sci2Pol模型产物。

公开样例真实调用1次，prompt9666/completion2066/total11732 tokens，底层权重版本未知。17处逐字引用通过，但人工抽查发现一项解释不能由所引段落支持；已记录备注，随后收紧提示词但未再次付费验证。来源可追溯不等于语义或工程验证，见[验证记录](../verification/patent-evidence.md)。

## 一、模型与代码

| 资产／来源 | 固定版本或记录状态 | 许可／使用条件 | 实际采用方式 | 未采用与当前边界 |
| --- | --- | --- | --- | --- |
| **BAAI/bge-reranker-v2-m3 权重及分词器**：[官方模型卡](https://huggingface.co/BAAI/bge-reranker-v2-m3)；[固定 revision](https://huggingface.co/BAAI/bge-reranker-v2-m3/tree/953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e) | revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`；文件及 SHA256 见[模型清单](evidence/bge-probe-2026-10-20/model-manifest.json) | **Apache 2.0**，本机固定模型卡头部 `license: apache-2.0`；保留官方归属。后续若分发资产，单独核对并携带适用许可与声明 | 下载官方权重、校验后通过 PyTorch 与 Transformers 在本机 GPU 进行交叉编码评分；使用的是重排模型 | 尚未微调、训练、量化或构建嵌入索引；本轮已完成常驻服务与网页接入，真实链路结果见验证记录。权重和虚拟环境不提交仓库 |
| **BGE 模型卡的 Transformers 配对推理示例**：[固定版本用法](https://huggingface.co/BAAI/bge-reranker-v2-m3/blob/953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e/README.md#using-huggingface-transformers) | 与上述 revision 相同，本机已保存该 README；使用 `AutoTokenizer`、`AutoModelForSequenceClassification`、配对分词及 logits 读取方式 | 所在模型卡声明 Apache 2.0；没有为该示例发现另列许可的记录 | 按官方配对推理用法编写探针及产品 `bge_service/engine.py`，增加固定资产核验、CUDA/FP16、batch3、only_second截断、实际token证据和常驻接口；独立探针另记录显存 | 不称为自研重排基础模型；目前没有逐行来源比对报告，不宣称直接复制了某段未核查的源码 |
| **FlagEmbedding 官方项目**：[代码仓库](https://github.com/FlagOpen/FlagEmbedding) | 本阶段没有安装／调用该包，未固定仓库 commit | 官方项目的许可需在未来实际引入代码时锁定到所用 commit 复核；当前权重许可另见上一行 | 作为 BGE 官方项目、方法与用法参考，明确给出归属链接 | 当前探针及产品服务均未导入 `FlagEmbedding` 或调用 `FlagReranker`；不能表述为整包集成 |
| **PyTorch**：[官方](https://pytorch.org/)；[源码及许可](https://github.com/pytorch/pytorch) | 独立 BGE 环境 `torch 2.10.0+cu128`；CUDA 构建版本及设备见[结果](evidence/bge-probe-2026-10-20/results.json) | 第三方软件依赖；以对应发行包 LICENSE、第三方依赖声明为准，后续分发时需完整核对 | GPU 张量运算、FP16 权重运行、`eval()`、`inference_mode()`、CUDA 同步计时与分配器显存记录 | 半精度推理不等于量化或自动混合精度训练；没有修改 PyTorch 源码 |
| **Hugging Face Transformers**：[官方代码](https://github.com/huggingface/transformers) | 独立 BGE 环境 `4.57.6` | 第三方软件依赖；分发时以所用发行包 LICENSE 与依赖声明为准 | 加载本地分词器及序列分类模型，设置 `local_files_only=True`、`trust_remote_code=False`，执行配对编码与前向推理 | 不是 Hugging Face 远端推理 API；没有允许执行远端自定义模型代码 |
| **DeepSeek API**：[官方接口文档](https://api-docs.deepseek.com/) | 代码默认请求别名 `deepseek-flash`，可由配置覆盖；历史真实调用未保存底层版本，不推断为 R1 或 V3 | 外部服务调用，遵守服务商条款；调用 API 不等于获得或采用开源权重许可 | 后端 httpx 调用 Chat Completions；JSON 模式、关闭 thinking、60 秒超时、最大输出 4096 tokens；随后由本项目校验 | 没有下载其权重或开展训练。历史需求卡一次及本轮检索词一次公开示例真实调用与离线模拟测试分开记录；密钥不写入文档 |
| **月之暗面Kimi API**：[官方文档](https://platform.kimi.com/docs/models) | 评测请求型号`kimi-k3`；D022未留存响应model字段，D023已新增保存；供应商底层权重修订未获得 | 外部付费API，非开源权重/代码复用；遵守服务商条款 | 仅独立评测的逐项语义辅助复核，httpx直连官方域名，JSON输出、思考max、输出12288 tokens/总超时180秒；共享20元/20次账本 | 正式应用继续仅DeepSeek；没有下载权重、训练、集成Kimi SDK或将模型意见当专家金标准 |
| **FastAPI／Pydantic／httpx／Uvicorn／python-dotenv**：[FastAPI](https://github.com/fastapi/fastapi)、[Pydantic](https://github.com/pydantic/pydantic)、[httpx](https://github.com/encode/httpx)、[Uvicorn](https://github.com/encode/uvicorn)、[dotenv](https://github.com/theskumar/python-dotenv) | 已验证应用环境分别为 `0.148.0 / 2.14.1 / 0.28.1 / 0.54.0 / 1.2.4`；依赖约束见 `requirements.txt`，不是完整锁文件 | 各第三方软件遵守各自发行包许可；本表不替代分发前完整依赖清单 | HTTP 服务、严格结构校验、外部请求、服务启动和本地配置读取；业务流程由项目自行编写 | 没有据此声称原创框架；测试环境版本与未来安装结果应分别记录 |

固定权重 SHA256：`d9e3e081faff1eefb84019509b2f5558fd74c1a05a2c7db22f74174fcedb5286`。使用开源模型与库不等于本项目已经开源；项目仓库当前为私有。

## 二、论文与方法思想

| 文献／来源 | 版本 | 实际采用关系 | 未采用边界 |
| --- | --- | --- | --- |
| Nogueira R, Cho K. *Passage Re-ranking with BERT*. [arXiv:1901.04085](https://arxiv.org/abs/1901.04085) | 2019；作为技术范式对应文献 | 查询与候选共同编码评分，候选召回后进行精排；已运行的 BGE 属于交叉编码重排，本轮产品采用两阶段架构 | 不称为复现论文；未使用其原始 BERT 权重、训练集、训练流程或实验指标。论文链接不等于代码／权重许可 |
| Chen J, Xiao S, Zhang P, Luo K, Lian D, Liu Z. *BGE M3-Embedding: Multi-Lingual, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation*. [arXiv:2402.03216v1](https://arxiv.org/abs/2402.03216v1) | 2024 首版，后续版本标题可能调整；为所用官方模型卡列出的模型家族文献 | 提供多语言表征与 BGE 家族背景；实际资产仍明确记为 `bge-reranker-v2-m3` | 不是本次重排模型的专属完整算法论文；未将其稠密、稀疏、多向量能力一并部署，不引用其论文指标为本项目效果 |
| Wu W, Furnas A C, Yang E, et al. *Sci2Pol: Evaluating and Fine-tuning LLMs on Scientific-to-Policy Brief Generation*. [arXiv:2509.21493](https://arxiv.org/abs/2509.21493)；[作者代码](https://github.com/WeiminWu2000/Sci2Pol) | ICLR 2026；预印本首发 2025-09-25；已调研，未锁定可运行代码版本 | 后续方法参考：面向目标读者组织科学信息、将理解／摘要／生成／核验等能力分开评价，拟迁移到产业技术简报 | 当前没有使用其权重、语料、评测集或生成代码，未完成行业迁移。未来引入资产时分别核验代码、数据与权重许可 |

模式校验、用户原文片段检查、输入快照、人工修改来源和分区呈现属于项目工程机制，不强行为每项附会论文。当前用户原文引用不是已完成科研证据核验，分数转换不是原创算法贡献。

## 三、数据接口与其他调研项目

| 来源 | 记录与采用方式 | 当前边界与许可记录 |
| --- | --- | --- |
| [OpenAlex](https://help.openalex.org/data/works/) | WF03学术文献数据源；初版30条，后续采用[普通分页](https://help.openalex.org/api/paging/)100条/页，完成905条链路验收，详见[检索验证](../verification/paper-search.md)。适配器及流式记录由本项目编写，没有复制数据库代码 | 数据服务不是模型，也未作为专利数据库接入；普通分页在当前5000条上限内可免密钥，游标后续页需免费密钥。限流/额度按[官方规则](https://help.openalex.org/api/authentication/)处理，无自动重试。获取当前查询的命中不等于找全相关研究；文本分发权利另核对 |
| [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) | 同次公开接口探测5条无摘要；用作字段可用性比较 | 未作为当前产品检索源接入；第三方摘要与文本的权利不由 API 连通性自动证明 |
| [Semantic Scholar](https://www.semanticscholar.org/product/api) | 同次探测返回 HTTP 429 | 未接入；不能以受限返回解释为数据质量不足 |
| [ScholarQA](https://github.com/allenai/ai2-scholarqa-lib)、[PaperQA](https://github.com/Future-House/paper-qa)、[Docling](https://github.com/docling-project/docling) | 仅工程候选调研，无整包采用 | 不列为已集成模块；未来采用前分别固定版本、核验代码和依赖许可并记录改动 |

### 2026-10-20 专利数据源候选（仅调研，均未接入）

| 来源 | 官方确认与候选用途 | 未采用边界 |
| --- | --- | --- |
| [EPO OPS](https://www.epo.org/en/searching-for-patents/data/web-services/ops)；[当前官网链接的v1.3.20指南，第61页](https://link.epo.org/web/searching-for-patents/data/en-ops-v3.2-documentation-version-1.3.20.pdf#page=61) | REST/XML、OAuth；免费4GB/周；可作为全球专利标题/摘要在线候选源 | 未注册、未测试业务接口、未引入示例代码。一次范围最多100条、单查询最多2000条；当前全文服务受理局名单未列CN，不能承诺中国说明书/权利要求覆盖 |
| [CNIPA知识产权数据使用手册及开放目录，第33–35页](https://www.cnipa.gov.cn/module/download/downfile.jsp?classid=0&filename=ac2074de2761499d85c09041a6513d87.pdf&showname=知识产权数据使用手册及开放目录.pdf) | 官方描述自然人或企事业单位注册后免费批量下载；中国开放目录含著录、全文文本/图像和法律状态等，适合评估中文专题库 | 本轮没有下载专利数据；不能将批量下载描述为已验证的免费公众检索API；历史范围、更新及时性与样本字段需后续实测 |
| [智慧芽OpenAPI](https://www.zhihuiya.com/api) | 正式商业API及Excel/JSON数据包，按年/调用次数或导出字段与数量收费 | 未取得报价、账号或API许可；学校网页订阅不推定包含接口、缓存和对外展示授权 |
| [Lens Patent and Scholar API](https://support.lens.org/knowledge-base/lens-patent-and-scholar-api/) | 官方页更新2026-05-21；人工审批，试用获批起14天，持续服务另有付费方案 | 未申请；不能承诺立即开通、永久免费或以网页账号替代API授权 |
| [Google Patents Public Datasets](https://cloud.google.com/blog/topics/public-datasets/google-patents-public-datasets-connecting-public-paid-and-private-patent-data)；[BigQuery公开数据访问说明](https://docs.cloud.google.com/bigquery/public-data)；[Google示例仓库](https://github.com/google/patents-public-data) | BigQuery/SQL方式访问公开专利数据，适合后续批量分析；需云项目并核对查询额度与费用 | 未查询表或核验当前数据更新时间，不称为普通Google Patents网页检索API；示例仓库2026-04-18已归档，未复用代码 |

本次只是选型证据，未改变现有OpenAlex论文检索能力；无专利业务API、DeepSeek或BGE推理调用。具体边界见开发日志D014。

### 2026-10-20 中国专利全文相关GitHub项目核查（源码只读，均未采用）

| 项目与固定commit | 许可及最近提交日期 | 核实的用途与限制 |
| --- | --- | --- |
| [CNIPA-AI/patent-data-parser](https://github.com/CNIPA-AI/patent-data-parser/tree/011928fed6c862c7d35309ebd0dd9dd2775841d5) | MIT；2026-04-08 | 本地XML解析参考，不提供下载器；指定说明书节点映射，toFlatJSON没有description，不能照示例导出后称全文已入库。测试脚本是内嵌样例运行，无真实多来源兼容性结论；不能因名称推定国知局官方出品 |
| [chenxiaomon/cnipa-patent-collector](https://github.com/chenxiaomon/cnipa-patent-collector/tree/5fdf4e0e7f379fbb54a17adb0cb7d9c714f9e4cb) | 未发现LICENSE；2026-09-19 | 著录、代理、发文列表及费用采集，无说明书/权利要求链路；依赖人工登录、桌面与代理。仓库CI通过不证明当前线上链路可用，未在本机运行 |
| [hhhhhhhyq/cnipa-patent-crawler](https://github.com/hhhhhhhyq/cnipa-patent-crawler/tree/f87c8dccb939f20ccd74799bbd87187ff0f5312e) | 未发现LICENSE；2026-06-17 | getResults列表记录及摘要，没有说明书/权利要求；复用登录浏览器和页面结构，无独立测试/CI证据。公开可读不等于已有代码复用许可 |
| [deeparchi-ai/patent-mcp-server](https://github.com/deeparchi-ai/patent-mcp-server/tree/72498bef1417c6b846d8c6e41f4ee5ed0f019524) | MIT；2026-09-30 | Google Patents/BigQuery路线，非CNIPA直接接口；[源码](https://github.com/deeparchi-ai/patent-mcp-server/blob/72498bef1417c6b846d8c6e41f4ee5ed0f019524/src/web/google_patents.py#L548)权利要求获取优先Firecrawl外部API、部分路径有静态回退，默认页面语言/en；README免费描述不能替代依赖/可达性/中文说明书实测 |
| [qingyu0/patent-writer](https://github.com/qingyu0/patent-writer/tree/306f663be4656a43b42e34e3ccbe7d729cd03534) | MIT；2026-07-31 | 全文脚本依赖cnipa_epub_crawler、cnipa_epub_parse；固定commit完整文件树没有这两个模块，也没有提供所引用的相邻patent-disclosure-skill目录，不能视为可独立运行的完整下载器 |

当前优先级以开发日志D015为准：先验证CNIPA本人账户下的真实文本数据包、历史/增量范围及解析，之后再决定复用代码或自编适配。现有系统仍未接入中国专利全文。

### 2026-10-20 官方在线专利流程单例实测（产品仍未接入）

使用者明确优先在线检索，D017实测取代D015中的先取数据包建议。[公共服务平台](https://ggfw.cnipa.gov.cn/homeindex)链接的[重点产业专利平台](https://chinaip.cnipa.gov.cn/chinaip/index.html)已通过自编httpx探针完成正常匿名查询、首件详情和正文结构解析。当前页面/公开脚本仅作为请求字段与呈现结构参考，未执行或引入其代码；没有引入上述GitHub项目。

当前单例CN122890784A包含10项权利要求、48个编号说明书段落；仅验证第一页与一件全文，不代表全部命中、不同文献类型或持续稳定性。PSS与cpquery当前400/空白、epub重置，不能泛化为全部CNIPA服务不可用。实际采用关系仍是“可行性探针已验，生产适配未实施”；无正式公开API授权、分页、全库覆盖或质量评测结论。[脱敏证据](evidence/cnipa-online-2026-10-20/feasibility-summary.json)及开发日志D017记录原始失败、后续成功和调用边界。

### 2026-10-20 官方在线专利产品适配（已实施）

D018在D017探针基础上，自编`app/cnipa.py`使用现有httpx和Python标准库HTMLParser，按照平台实际公开表单进行匿名HTTPS检索、翻页、详情读取及纯文本结构提取；公开脚本仅用于核对字段和原始位置计算，未执行或复制其JavaScript。无新增依赖、采集开源仓库、模型或训练；既有BGE开源采用关系不变，尚未用于专利评分。

本次实际采用的是[CNIPA重点产业专利平台](https://chinaip.cnipa.gov.cn/chinaip/index.html)公开页面数据与正常表单流程；没有正式API契约、全库/长期可用性或再分发授权结论。限用户主动10条/页、最多500页，选件才读取正文；公开号在候选及详情专门元数据中核对。真实网页取得2页20件候选和CN106612047A的8项权利要求/33段说明书，详细文本只保留本地下载，不提交仓库。[产品验证](../verification/patent-search.md)与[脱敏摘要](evidence/cnipa-online-2026-10-20/product-acceptance-summary.json)。此前“未接入”表述均为当时历史状态，以本条更新为准。

### 2026-10-20 专利多路召回与BGE复用（已实施）

D020复用既有DeepSeek JSON生成及官方CNIPA普通词查询流程，自编可审核的概念/场景拆分、多路查询编排、公开号去重/多命中路径与检查点记录；未采用新的采集项目。手动路线无需模型，主动生成方案才调用DeepSeek一次，扩展词按建议而非已证实事实呈现。

专利排序复用本项目按BGE官方模型卡适配的既有 `app.retrieval.rerank_papers` 和常驻服务，权重、固定revision、PyTorch/Transformers与许可采用关系不变；没有引入FlagEmbedding整包、训练或微调模型。继续遵循召回后查询—候选交叉编码重排范式，输入为完整匹配需求与专利标题摘要；不是专利全文重排或新原创评分算法。源站按路获取、本地模型评分、生成模型建议三者分别记录。[验证记录](../verification/patent-matching.md)及日志D020。历史D018“尚无专利评分”由本条更新；单组直接查询仍不调用BGE。

### 2026-10-22 中文语义阶段实验（独立测试）

D030复用现有自编预算客户端，调用[DeepSeek官方API](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion)的`deepseek-flash`，thinking disabled、JSON模式；18次响应仅返回同名服务别名，底层权重修订未知。准备时[价格页](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)显示的版本仅记录为文档信息，不能冒充运行实测版本。按2026-10-22核对的高峰未缓存输入2元/百万、输出8元/百万估计本轮费用0.021678元，非账单。

本轮“原文—结论三分类、原文ID复制、盲化预设答案、固定分母与费用核对”为项目自编实验协议，未引入新的论文代码、开源权重、Kimi或ProofRAG；没有训练/微调。AnchorCite 0.1.0及显式词法核心按D029关系离线重放，DeepSeek语义判断不归为AnchorCite能力；既有BGE采用不变、本轮未推理。18条由助手编写与交叉审阅的合成题只作为便利对照，没有专家金标准、真实长专利或产业效果结论。[阶段简报](semantic-stage-brief-2026-10-22.md)及[验证记录](../verification/semantic-stage.md)。

## 四、逐步补录规则

2026-10-23，D037设计参考、D038计划：重新核对[Sci2Pol v2](https://arxiv.org/html/2509.21493v2)§2.3、§2.4、附录H.7及表59与[作者仓库](https://github.com/WeiminWu2000/Sci2Pol)。仅借鉴分阶段组织证据、区分发现/方法/启示及有依据的读者导向简报；本项目企业条件矩阵、跨专利引用身份和版本管理为拟自编工程适配。未集成Sci2Pol代码、语料、微调权重或评分器，未复现论文结果；没有本轮模型调用。五阶段taxonomy不是五个已部署模型。[设计稿](../superpowers/specs/2026-10-23-multi-patent-evidence-design.md)已批准，[实施计划](../superpowers/plans/2026-10-23-multi-patent-evidence.md)待核对，不能称新功能已实现。计划复用原生Web Crypto及已有严格校验，不增加第三方包；DeepSeek/BGE/AnchorCite在本计划工作单元均未运行。

2026-10-23，D035/EX05简化：四字段新评测分支、理由关键词及局部否定/引述避让、只读回放由项目自编，复用既有JSON/正则/HTML转义/哈希与原文编号检查，无新增论文代码、依赖、权重或训练。只读D034保存的DeepSeek合成题回答不等于再次调用DeepSeek；本轮DeepSeek/Kimi/BGE/AnchorCite调用均0。词法提示不能称语义模型、自动纠错或准确率提升；旧版结果未改变。[离线诊断](evidence/simplified-review-2026-10-23/diagnostics.html)及[验证说明](../verification/review-sandbox.md)。

2026-10-23，D034/EX04同题实测：仅调用[DeepSeek官方API](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion)的deepseek-flash服务别名，沿用既有BudgetedFlashClient、httpx/asyncio及自编冻结预览/验证器；无新模型、依赖、训练、开源代码或论文采用。官方价格文档显示版本与服务实际权重分别记录，不把文档型号当响应实测修订。16请求、48题次、11686 tokens；按当日再次核对的高峰未缓存2/8元每百万估算0.038168元，非账单。两版接收且正确均17/24；改进版原标签19/24与4条拒收分列，不能声称模型或产业准确率提升。没有Kimi/BGE/AnchorCite推理或新数据获取，正式产品未变。[运行简报](paired-semantic-brief-2026-10-23.md)。

2026-10-23，D033/EX03复核改进：协议、理由关键词软提示、规范模板数值绑定、排除与多类型选段及对照预览均由项目自编；复用既有Decimal、Interval和公开来源校验。没有新增模型、权重、微调或第三方论文代码，也没有调用DeepSeek/Kimi/BGE/AnchorCite或新数据源。原提示词读取D032固定归档，新提示词仅在评测准备中使用，不改变正式产品。数值侧栏依赖给定结构化模板信息，不冒充自由专利抽取或模型准确率提升。[说明](../verification/review-sandbox.md)。

2026-10-23，D032真实作答：复用DeepSeek官方`deepseek-flash` API与既有预算客户端，未改变模型或引入新权重。按[官方价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)当日高峰未缓存输入2/输出8元每百万保守记账；文档显示DeepSeek-V4.1-Flash-1017，实际响应仅服务别名，权重修订仍未知。16次、46题、13,146 tokens，费用估计0.039822元；36规则标签一致29条，10真实量词改写未标注。独立实验与生成/核验分开记录，不将DeepSeek意见变成标准答案；没有Kimi/BGE/AnchorCite调用或新数据源获取。[简报](semantic-answer-brief-2026-10-23.md)。

2026-10-22，D031/EX02离线题集：区间比较、受控文字模板、公开字段投影和报告均为项目自编，使用Python标准库Decimal/正则/JSON/HTML转义及已有冻结case来源校验；未新增第三方依赖、论文代码、模型权重、训练或微调。CNIPA仅是此前已保存公开文本的来源，本次没有新请求；BGE、AnchorCite、DeepSeek和Kimi均未运行。36条规则题的预期不是专家标注，15条原文恒等对照不是工程真值，10条改写均无自动标签。[验证说明](../verification/semantic-dataset.md)。

每次新增第三方调用或采用关系，先在[开发日志](development-log.md)记录：**工作流编号 → 调用顺序 → 自编／官方示例适配／第三方库／API → 版本与来源 → 输入类别与数量 → 实际输出与检查 → 未验证边界**。本表同步登记可长期引用的来源与许可状态。

来源表初稿整理未调用模型或文献接口；后续本轮产品接入的真实调用另记开发日志D010与检索验证记录，未重新下载权重。来源链接供回查；未记录或未核验的许可与版本明确保留空缺，不补猜。

2026-10-24，D039多份专利对照实现：新`multi-patent-source/state/view`及页面接线均为自编工程代码，复用已有证据/条件对照严格检查、原生Web Crypto SHA-256、structuredClone和DOM。按共同条件汇集现有采用结果，没有调用新的模型、CNIPA/OpenAlex接口或BGE推理，没有新增第三方包。Node原生测试及pytest/Playwright只运行合成/模拟材料；原模型用量字段保真另列，本次assembly_usage.api_calls=0。Sci2Pol仍仅方法参考，不能把此矩阵称其代码/模型迁移成果；BGE/FlagEmbedding/AnchorCite的原有采用范围不变。

2026-10-24，D045产业简报：自编`industry-brief`纯函数/HTML模板、sandbox预览及状态接线，复用既有路线结果验证器。借鉴Sci2Pol读者导向与依据/启示分层思想，未集成其代码、权重、训练数据或评分器；模板整理新增模型调用0。另用已冻结CNIPA公开真实文字和构造汽车气动研发场景，按生产证据/条件/路线流程进行7次官方DeepSeek Flash调用，返回服务别名、底层修订未知；未微调。按[当日官方高峰价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)输入2/输出8元每百万估算0.174488元（非账单），3件材料生成3条单源路线，都有信息缺口；没有源站刷新、企业硬约束或跨专利组合验证。未新增BGE、AnchorCite、Kimi或ProofRAG调用，后者仍未集成。浏览器原生打印/Poppler/Python PDF工具仅用于本次样例QA，不是新增产品依赖。[真实记录与边界](../verification/industry-brief.md)。


2026-10-25，D057独立界面预览：[Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill)，MIT。实际读取应用界面指南，并在独立原型复用assets/app.css、运行审读过的scripts/lib/app-draw.mjs和library/app.json生成framed-sheet设计表。自编五页交互、企业条件与原文联查、折叠列表及示例简报；保留中文系统字体，无远程字体。不是模型或组件框架安装，尚不改变正式产品采用表。本轮无模型或检索调用。源文件、许可和设计表见outputs/taste-ui-preview-2026-10-25；调用顺序、输入性质、检查及范围见开发日志D057。


2026-10-25，D058独立界面模拟：[UI/UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill)，MIT。按用户指定读取官方技能，实际运行其Python标准库BM25设计搜索和设计系统生成，复用4脚本及本地CSV获得SaaS浅色蓝色语义配色、Bento Box Grid和键盘焦点建议；产品五页HTML/CSS/JS与图标为自编。应用页覆盖了不适用的营销落地页结构；中文系统字体，无远程字体、Phosphor代码或框架迁移。原始源、许可、查询与设计表在outputs/uipro-preview-2026-10-25。属于待选的独立视觉原型，不增加正式产品依赖；本轮无模型API调用，D057 Taste已被用户否决。详见开发日志D058。


2026-10-25，D059正式UI采用更新：用户已选定[UI/UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill)方案，D056旧视觉发布撤回。官方MIT技能的本地BM25设计搜索/设计系统建议用于开发，实际产品uipro.css、壳层和导航为自编适配；不把预览app.js、合成材料、官方搜索脚本或数据当作产品运行依赖。独立简报只改CSS，业务正文/引用/协议不变；无新模型权重、微调、前端框架、外部字体/CDN或API调用。BGE/AnchorCite/Sci2Pol等既有采用范围不变，UI/UX设计检索不是本产品科研检索算法。当前版本化资源20261025-uipro，完整方法及验证见开发日志D059和交接v1.33。


2026-10-25，D060检索可见性修复：继续采用[BAAI/bge-reranker-v2-m3官方权重](https://huggingface.co/BAAI/bge-reranker-v2-m3)及[FlagEmbedding官方项目](https://github.com/FlagOpen/FlagEmbedding)来源，Apache2固定revision与既有本地Transformers推理保持不变。实际使用其已下载权重对公开OpenAlex论文标题/摘要与需求作交叉编码；逐页调度、NDJSON预览、稳定全局名次、停止保存和分组入口均为自编工程代码。本轮没有引入新项目/依赖、训练或修改模型分值；真实案例与软件回归分别记录，生成式付费API调用0。详见开发日志D060及交接v1.34。


2026-10-25，D061正式检索演示与召回输入修复：依据[OpenAlex官方搜索文档](https://help.openalex.org/api/searching/)核实裸词默认AND规则，实际读取返回200。自编检索词提示改为首次采用1—2核心技术概念，需求卡完整字段与原协议保留，不自动扩展/重搜。自编前端进一步区分来源零返回、有效零材料和低分分区；BGE失败通过已有NDJSON事件即时报告，刷新恢复复用终态状态。没有新第三方依赖、权重、训练或评分阈值改动。正式8000页面手动确认核心查询完成1404条公开OpenAlex记录获取及本地BGE处理，结果属于主题检索演示；未以新提示词调用生成模型，不能把软件检查当作LLM生成质量或产业效果。细节见开发日志D061。


2026-10-25，D062操作演示：未采用新开源代码或模型。复用已保存CNIPA公开专利原文及2026-10-24真实模型结果恢复演示缓存，历史来源/文字/时间保持；本次用现有自编多专利模块本地组表，再使用正式DeepSeek Flash API生成2条新路线。总新增2次模型调用含1次格式拒收；2次官方复核超时发生于模型前。来源与方法采用范围不变，不能把本地组表称新模型推理或把历史结果称当前新生成。详见D062。

2026-10-25，D063新检索闭环：继续从[CNIPA重点产业专利平台](https://chinaip.cnipa.gov.cn/chinaip/index.html)按本次实际查询取得两件公开中文权利要求及说明书，使用DeepSeek Flash API生成新证据卡、条件与路线。本轮官方正文短期route/hash缓存、固定条目与三引用槽DTO、严格程序复制、简报镜像均为自编代码，没有新增第三方项目、模型权重或微调。BGE仍使用既有BAAI官方固定权重及本地推理；AnchorCite中文基础适配和Sci2Pol面向读者组织信息的方法采用范围不变，不称本轮新调用其模型/代码。6次Flash含1次格式拒收，最终5次正常工作流接收；软件检查与原文出处自一致不替代解释及工程验证。完整步骤、来源时间、输入性质及限制见D063和[易读说明](fresh-patent-brief-2026-10-25.md)。

2026-10-25，D066论文主动恢复：根据[OpenAlex官方认证](https://help.openalex.org/api/authentication/)、[错误响应](https://help.openalex.org/api/errors/)及D065实际响应适配额度/限流分类与恢复时间；共享等待、独立本地批次接口、主题默认状态、原因统计和新旧评分隔离为自编代码。继续实际复用[BAAI官方BGE权重](https://huggingface.co/BAAI/bge-reranker-v2-m3)及既有Transformers交叉编码，固定revision/FP16与原分值阈值不变，没有重训/新增项目。真实保存的公开OpenAlex候选用于本地恢复，不重新获取正文或冒称本次新来源；新增生成API调用0。AnchorCite和Sci2Pol既有采用角色不变。步骤、输入性质、版本、实际调用与局限见D066及[成员用法](paper-recovery-2026-10-25.md)。
