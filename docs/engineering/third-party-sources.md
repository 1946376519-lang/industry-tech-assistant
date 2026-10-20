# 第三方来源、开源资产与实际采用记录

整理日期：2026-10-20。此表区分权重、代码／API、论文思想和数据，以本机代码、保存的模型卡及实验记录为依据。新增或改变采用关系时补录日期、版本、许可来源、调用方式和证据。

## 一、模型与代码

| 资产／来源 | 固定版本或记录状态 | 许可／使用条件 | 实际采用方式 | 未采用与当前边界 |
| --- | --- | --- | --- | --- |
| **BAAI/bge-reranker-v2-m3 权重及分词器**：[官方模型卡](https://huggingface.co/BAAI/bge-reranker-v2-m3)；[固定 revision](https://huggingface.co/BAAI/bge-reranker-v2-m3/tree/953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e) | revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`；文件及 SHA256 见[模型清单](evidence/bge-probe-2026-10-20/model-manifest.json) | **Apache 2.0**，本机固定模型卡头部 `license: apache-2.0`；保留官方归属。后续若分发资产，单独核对并携带适用许可与声明 | 下载官方权重、校验后通过 PyTorch 与 Transformers 在本机 GPU 进行交叉编码评分；使用的是重排模型 | 尚未微调、训练、量化或构建嵌入索引；本轮已完成常驻服务与网页接入，真实链路结果见验证记录。权重和虚拟环境不提交仓库 |
| **BGE 模型卡的 Transformers 配对推理示例**：[固定版本用法](https://huggingface.co/BAAI/bge-reranker-v2-m3/blob/953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e/README.md#using-huggingface-transformers) | 与上述 revision 相同，本机已保存该 README；使用 `AutoTokenizer`、`AutoModelForSequenceClassification`、配对分词及 logits 读取方式 | 所在模型卡声明 Apache 2.0；没有为该示例发现另列许可的记录 | 按官方配对推理用法编写探针及产品 `bge_service/engine.py`，增加固定资产核验、CUDA/FP16、batch3、only_second截断、实际token证据和常驻接口；独立探针另记录显存 | 不称为自研重排基础模型；目前没有逐行来源比对报告，不宣称直接复制了某段未核查的源码 |
| **FlagEmbedding 官方项目**：[代码仓库](https://github.com/FlagOpen/FlagEmbedding) | 本阶段没有安装／调用该包，未固定仓库 commit | 官方项目的许可需在未来实际引入代码时锁定到所用 commit 复核；当前权重许可另见上一行 | 作为 BGE 官方项目、方法与用法参考，明确给出归属链接 | 当前探针及产品服务均未导入 `FlagEmbedding` 或调用 `FlagReranker`；不能表述为整包集成 |
| **PyTorch**：[官方](https://pytorch.org/)；[源码及许可](https://github.com/pytorch/pytorch) | 独立 BGE 环境 `torch 2.10.0+cu128`；CUDA 构建版本及设备见[结果](evidence/bge-probe-2026-10-20/results.json) | 第三方软件依赖；以对应发行包 LICENSE、第三方依赖声明为准，后续分发时需完整核对 | GPU 张量运算、FP16 权重运行、`eval()`、`inference_mode()`、CUDA 同步计时与分配器显存记录 | 半精度推理不等于量化或自动混合精度训练；没有修改 PyTorch 源码 |
| **Hugging Face Transformers**：[官方代码](https://github.com/huggingface/transformers) | 独立 BGE 环境 `4.57.6` | 第三方软件依赖；分发时以所用发行包 LICENSE 与依赖声明为准 | 加载本地分词器及序列分类模型，设置 `local_files_only=True`、`trust_remote_code=False`，执行配对编码与前向推理 | 不是 Hugging Face 远端推理 API；没有允许执行远端自定义模型代码 |
| **DeepSeek API**：[官方接口文档](https://api-docs.deepseek.com/) | 代码默认请求别名 `deepseek-flash`，可由配置覆盖；历史真实调用未保存底层版本，不推断为 R1 或 V3 | 外部服务调用，遵守服务商条款；调用 API 不等于获得或采用开源权重许可 | 后端 httpx 调用 Chat Completions；JSON 模式、关闭 thinking、60 秒超时、最大输出 4096 tokens；随后由本项目校验 | 没有下载其权重或开展训练。历史需求卡一次及本轮检索词一次公开示例真实调用与离线模拟测试分开记录；密钥不写入文档 |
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

## 四、逐步补录规则

每次新增第三方调用或采用关系，先在[开发日志](development-log.md)记录：**工作流编号 → 调用顺序 → 自编／官方示例适配／第三方库／API → 版本与来源 → 输入类别与数量 → 实际输出与检查 → 未验证边界**。本表同步登记可长期引用的来源与许可状态。

来源表初稿整理未调用模型或文献接口；后续本轮产品接入的真实调用另记开发日志D010与检索验证记录，未重新下载权重。来源链接供回查；未记录或未核验的许可与版本明确保留空缺，不补猜。
