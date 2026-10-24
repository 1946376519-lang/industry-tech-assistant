# BGE 主题重排输入排查与有限修正（2026-10-24）

本次修正论文与多路专利的**默认评分主题**：从拼接全部需求字段改为仅采用技术问题。完整需求、企业约束和人工修改继续保存；专利的完整技术需求仍供方案及证据步骤使用。本次没有更改权重、模型、阈值、分数转换或旧试用记录，也没有重启正在运行的服务。此为输入范围修正，不能记为 BGE 语义质量问题已全部解决。

## 根因证据

10月24日试用的完整需求是构造的中小制造企业工业网络恢复场景，包含保留工业网关与PLC、60秒恢复、本地部署、预算5万元及停机2小时等条件。实际完整查询为144 tokens。高分论文 `W2610790980` 的标题及夸克/轻子/玻色子摘要确实是送入模型的文字，不存在把另一篇相关摘要显示到该卡的情况。

从保存输入回查到各边界：

1. 保存的 `input_ids`、当前 `prepare_pairs` 和独立官方 `tokenizer(query, passage)` 逐项相等。XLM-R 的双分隔符 `</s></s>` 位于145/146；该不相关论文总长250，未截断；RPE论文为512，摘要尾部被截断。两篇的 `passage_used` 也与当前解码一致。
2. 代码按显式ID接收、合并和排序。把这两条原始公开材料单独重送现有本地服务仍复现异常，排除了此两条的批次/卡片ID错配。
3. 独立用官方 Transformers 配对方式直接加载同一固定本地模型，`eval()`、CUDA FP16、`no_grad()`，分数与两条一批的服务结果完全相同：RPE `-1.5400390625`、Fermilab `3.80859375`。七个模型资产均重新核对到固定SHA256。由此确定完整结构化查询下模型自身产生语义误判，不能归因于展示转换或配对集成。
4. 独立脚本尝试动态切换 eager attention 时，XLMRoberta 明确不支持该操作；记录将第二次结果标为**相同默认后端重复**，没有将它冒充 eager 对照。未做不同attention后端或精度的结论。

模型为 [BAAI/bge-reranker-v2-m3](https://huggingface.co/BAAI/bge-reranker-v2-m3)，固定revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`，官方Apache-2.0权重，未训练/微调。配对推理参考官方模型卡的 Transformers 示例；服务和本次诊断由本项目自编。实际运行 PyTorch `2.10.0+cu128`、Transformers `4.57.6`、CUDA FP16，`max_length=512`、query上限192、batch_size=3。官方默认后端为SDPA。

## 预先声明的四材料对照

在新推理前冻结4条既有公开题录及摘要，并预先声明两条相对次序：RPE应高于Fermilab，工业以太网环形冗余专利应高于X线机专利。判据只有这两对的原始分次序，未把分数是否大于零当作相关性的真值。未重新获取上游材料，也没有调用DeepSeek、Kimi或其他收费模型。

| 实际查询形式 | RPE W2554953808 | Fermilab W2610790980 | 环形冗余 CN121508753A | X线机 CN1561915A | 预设相对次序 |
| --- | ---: | ---: | ---: | ---: | --- |
| 原完整结构化需求 | -1.55078125 | 3.814453125 | 0.283203125 | 2.224609375 | 两对均失败 |
| 原技术问题原文（新默认） | -4.1953125 | -10.7890625 | -7.22265625 | -5.84765625 | 论文通过，专利失败 |
| 已确认的4路中文专利词直接空格连接 | -2.828125 | -10.8515625 | -5.33203125 | -4.80078125 | 论文通过，专利失败 |
| 已确认的英文OpenAlex查询 | 4.015625 | -10.640625 | -0.401611328125 | -5.1640625 | 此两对通过 |

英文原查询为 `industrial ethernet network fault recovery redundancy`；中文原查询连接后为 `网络自愈 故障恢复 工业以太网 网络容错`。它们来自试用时实际确认的查询快照，未为本次结果手工发明新的行业规则。新默认确实压低了两条明显无关材料的高分，但没有修复专利相对次序，而且相关RPE论文仍低于现有展示阈值。因此保留人工编辑主题，页面明确主题分可能错配及不能代替企业约束对照；不自动连接专利词、不自动翻译、不增加领域词黑名单。

完整需求的本次4条批次与旧试用批次略有数值差异，例如环形专利旧raw为 `0.289306640625`，本次为 `0.283203125`；原值保存在cases的 `stored_raw_score`。未用这些小幅变化改写旧分或解释语义次序倒置。

前期定位10次pair forward包含重复及两条简洁中/英文探索查询；随后两批各8次，共26次本地pair forward。唯一真实材料只有4条，不能把26次当作26个独立样本，不计算准确率、召回率或产业效果。以上小样本英文结果也不证明跨语言或总体质量提升。

## 实现与使用边界

`defaultRankingQuery` 返回首尾去空白的技术问题，保持原600字符及192 token超限拒绝，不自动截断。`knownDemandText` 保留原完整字段格式，专利 `need` 与 `need_snapshot` 使用它。需求改变仅更新尚未人工修改的默认字段；旧结果继续冻结原实际查询，人工输入保留。

论文 `state.query` 与 `state.ranking_query` 原本就是独立字段，`beginSearch` 冻结后发送到 `/api/papers/search`；专利 `freshRecord` 独立冻结 `query_snapshot` 和 `ranking_query`，评分发送到 `/api/patents/rerank`。现有主题编辑框能使用已核对的数据库主题词，但本次未新增自动复用/翻译或新模型调用。硬约束继续由完整需求和后续原文条件对照处理，BGE分数不承担预算、部署或可行性认证。

## 可复查证据与软件检查

[冻结输入](../engineering/evidence/relevance-repair-2026-10-24/cases.json)、[原需求/技术问题结果](../engineering/evidence/relevance-repair-2026-10-24/results.json)、[实际查询词输入](../engineering/evidence/relevance-repair-2026-10-24/confirmed-topic-queries/cases.json)、[实际查询词结果](../engineering/evidence/relevance-repair-2026-10-24/confirmed-topic-queries/results.json) 保存具体ID、查询及每对输入SHA256、实际分数、tokens、采用片段哈希及预声明次序。另有[逐token核对](../engineering/evidence/relevance-repair-2026-10-24/token_trace.json)、[独立官方方式结果](../engineering/evidence/relevance-repair-2026-10-24/reference_probe.json)、[资产核对](../engineering/evidence/relevance-repair-2026-10-24/model-assets.json)。公开归档是选定证明字段，省去完整token数组与重复解码；完整原始响应及解码记录保留在忽略的本地调查目录，以原文件SHA256绑定。原试用文件未改写。

`run_probe.py` 是可移植、显式运行的独立诊断，固定访问回环8765、`trust_env=False`、无重试；遇到已有结果会拒绝覆盖。重新运行需要另行获准并新建证据目录，不作为软件测试的自动步骤。hash定义为UTF-8：查询单独SHA256，passage为 `title + '\n' + abstract`；pair为 `query + '\0' + passage`；token数组采用无空白JSON的UTF-8。`results.json` 另保存原fixture文件的字节SHA256。[归档清单](../engineering/evidence/relevance-repair-2026-10-24/manifest.json) 保存精确文件名、字节数、SHA256、forward次数和未支持的attention尝试边界；不含密钥、请求头或本机绝对路径。

软件回归先出现3项预期失败，再由最小实现使 `node --test tests/test_retrieval_state.mjs tests/test_patent_smart_state.mjs` **26项通过**；覆盖实际请求主题、完整约束快照、人工修改及长输入保留。`.venv/Scripts/python.exe -m pytest tests/test_retrieval_browser.py tests/test_patent_smart_browser.py -q --tb=short` **16项通过，23.35秒**，上游均为mock。第一次受限环境执行未进展而中止，获准本地浏览器/回环执行后才取得该通过结果。

过程中的全部JavaScript为159/160通过，唯一失败 `test_brief_reading_aids.mjs` 的真实简报source-review测试属于同时进行的简报工作，未由本修正更改或隐藏。最终联合软件回归由根工作单元统一记录，不能将上述中间结果或子集重复累计为通过总数。
