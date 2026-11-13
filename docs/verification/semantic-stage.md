# 中文语义核对阶段测试

日期：2026-10-22，Asia/Shanghai。独立实验，不改正式产品。用户明确批准DeepSeek Flash每题一次、最多18次、预算1元、无自动重试。

## 固定协议与执行顺序

1. 重跑既有适配器、CLI、专利证据卡与条件对照离线测试；显式确认真实AnchorCite核心测试未因可选依赖缺失而跳过。
2. 原16条AnchorCite探针与已有公开专利卡离线重放，保留原输入字节；没有新CNIPA/OpenAlex请求、BGE推理或权重下载。
3. 冻结[18条合成用例](../../evals/semantic_stage_cases.json)及[语义协议](../../evals/semantic_stage_prompt.txt)。否定、数字、范围各6条；支持、冲突、信息不足各6条。助手编写、另一助手独立审阅，不是专家标注。
4. 生成18个请求预览；仅发送case_id、claim_text、source_units，不发送分类、预设答案或理由。运行前核对用例规范化SHA256及系统提示词SHA256；提示词含本批主题的明确核对规则，不作为隐藏留出集。
5. 复用既有`BudgetedFlashClient`逐次持久预留费用、执行、结算、检查点保存；根执行者仅运行一次付费批次。临时自编实验runner不是正式产品入口，冻结副本仅作审计；不得因可重现而自动重跑付费调用。
6. 严格核对返回四字段、ID、状态枚举、理由1–200码点、原文ID最多3个且不重复。支持/冲突至少一个ID；程序按ID复制原文，不让模型抄引文。格式有效不等于判断正确。
7. 按固定18作分母，分别记录格式合规、标签一致、未完成、类别结果、模型返回名、用量与保守费用；两名助手只读复核理由及账本，未调用额外模型。

模型请求`deepseek-flash`，thinking disabled、JSON mode、max_tokens 4096，每次总时限60秒，固定官方HTTPS地址、不跟随重定向、不继承代理环境。每题最多一次；认证、余额、限流或用量越过预留时停止整批。旧20次沙盒授权未复用，Kimi未调用。账本stage=generate是旧客户端路由字段，本轮experiment_role=semantic_judge。

运行时间为UTC 15:28:38至15:28:54（北京时间23:28:38至23:28:54）。响应只返回`deepseek-flash`别名，没有可核实的底层修订号。准备时官方价格页标示版本仅作当时文档记录，不替代实际响应版本。

## 实际检查与结果

- `.venv/Scripts/python.exe -m pytest tests/test_anchorcite_adapter.py tests/test_anchorcite_cli.py tests/test_patent_evidence.py tests/test_patent_comparison.py -q`：**222通过，1.42秒**。
- 显式运行`test_real_core_runs_without_semantic_model_and_keeps_chinese_limits`、`test_probe_uses_real_core_and_never_labels_anchors_as_semantic_support`、`test_cli_probe_is_offline_and_writes_valid_json_and_html`：**3通过、0跳过，0.59秒**。已含在222内，不重复相加。
- 临时runner的`--self-test`：10项协议检查通过，没有读取设置或加载模型。此为本地协议检查，不并入应用测试或语义样本数。
- AnchorCite 0.1.0显式LexicalScorer的16条重放：3候选、13无候选、semantic_checked_count=0，未产生语义支持结论。旧16条中部分标签有否定/范围措辞边界，本轮未修改历史数据，不据此计算语义准确率。
- 冻结公开专利CN105835964A卡（schema1.0）的13条内容、17处引用：0词法候选、0无引用、0语义核验；输入前后SHA256均为`ec82f6b465be1b72f786e73cd6dbb07e2c46db4763f4c81cb6a686976a5bbf71`。诊断范围仅当前选定引用，不从全文换依据。
- 实际付费：**18次唯一请求、18有效格式、16预设标签一致、0未完成、0重试、0未知用量**。6条预设冲突没有被判为支持，但样本太小，不能外推风险率。
- 否定6/6、数字5/6、范围5/6；S009明确错判200与≤200，S018按冻结规则不一致且有“已证实”的证据状态口径歧义。原结果不重标、不追加调用；说明见[易读简报](../engineering/semantic-stage-brief-2026-10-22.md)。

费用复核：7147×2/1000000 + 923×8/1000000 = **0.021678元**；预留总额0.667562元，预算1元。全18条账本settled，独立账本与results内副本完全一致。费率为保守高峰未缓存估计，不是账单；客户端账本的rates_checked_on继承2026-10-21，本次运行元数据另记2026-10-22核价，保留原件不改写。

本轮没有修改`app/`、前端、现有导出结构或正式模型配置，没有重启页面；没有重新跑完整682/93回归，也不把历史结果称成本次执行。

## 证据与局限

[归档清单](../engineering/evidence/semantic-stage-2026-10-22/manifest.json)列出原始JSON、HTML、账本、准备快照、请求预览及临时runner副本的大小和SHA256，保持生成结果原字节复制。准备快照仍为awaiting_paid_authorization，是调用前状态；实际批准和完成状态见results，不事后改写准备记录。仓库不含密钥、请求头、原企业资料或环境日志。

实验为**短句、单原文单元、规则已知的合成便利集**；结论和理由由助手复核，不是人类专家评审。没有长专利、多证据、复合主张、提示注入、重复抽样稳定性、真实企业适用性或产品端到端验证。三分类协议不同于旧K3四分类评测，数字不横向拼接；旧AnchorCite16条和新DeepSeek18条也不是同题前后对照，不能计算“适配提升率”。

下一阶段建议先消歧并扩展数值/单位反例，再由领域人员标注真实片段；新增付费测试及正式界面接入需按用户阶段确认。本轮只确认实验可执行并定位风险，没有建立自动判定可靠性的结论。
