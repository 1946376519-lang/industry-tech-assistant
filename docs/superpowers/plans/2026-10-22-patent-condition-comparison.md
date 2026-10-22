# Patent Condition Comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有单件专利证据卡后增加可确认、可追溯、可下载的企业条件对照。

**Architecture:** 新接口重新核对CNIPA来源后仅调用一次DeepSeek，模型选择原文编号，程序复制引文。前端使用独立的单件状态和视图接入智能专利区，原需求/检索/证据协议不变；所有开发测试采用模拟响应。

**Tech Stack:** 现有Python/FastAPI/Pydantic/httpx，原生JavaScript ES modules，pytest/Node/Playwright；无新依赖。

**Spec:** [已批准设计](../specs/2026-10-22-patent-condition-comparison-design.md)

**Execution:** 使用者已明确“没问题，可以开发”，延续当前会话连续开发及最终独立审查；先记录本计划，再执行同一已授权范围，不重复询问开发许可。后端与纯前端状态可在明确接口后并行，主代理负责页面、整合和全程记录，不推送或部署。

## Global Constraints

- 单次1–8条条件，`need_context`1–2000码点，条件`text`1–300码点；ID唯一`c[0-9]{4}`，`conditions_confirmed=true`。
- category=`goal|context|existing|constraint|other`；requirement=`mandatory|preference|context`。
- 模型每条只返回`condition_id,status,explanation,unit_ids,follow_up_question`；status=`consistent|conflict|insufficient`。
- explanation 1–200码点；问题null或1–150码点，insufficient必须有问题；理由与问题合计≤1200码点；引用0–3、前两状态至少1、不重复/不得未知。
- 每个输入ID恰好一个结果、输出按输入顺序。额外字段/漏项/错引/超限/截断整稿拒收。
- 正文400段/40000码点、身份/原位置/哈希先核对；未配置/无效来源不调用模型；单次DeepSeek、4096输出tokens、60秒模型/110秒总时限/120秒浏览器，不自动重试。
- 三状态不等于工业可行性；可选实施例不泛化成必要条件；BGE分数和旧卡模型稿不发送给生成模型。
- 新稿待采用、历史逐版本冻结条件映射/确认输入/父卡身份/原需求；源单元和复制规则复用；模型原稿只读、备注分开。
- 生产调用须用户主动点击；本轮无真实模型/CNIPA/OpenAlex调用，无付费验收或旧20次授权续用。

## Review Focus

1. 需求变化不得自动覆盖已编辑草稿，重载须显式确认；Task2状态与Task3浏览器用例。
2. 异步哈希核对期间输入变化、父卡换版、同ID不同正文不得接受迟到结果；Task2专门竞态用例。
3. 旧卡1.0可使用正文重建单元，新比较不复用旧卡解释；Task1请求与Task2兼容用例。
4. 原始模型选择与程序扩展引用必须逐项一致，尤其乱序结果、重复文字及非BMP码点；Task1/2校验与Task3高亮用例。
5. 当前/待采用/历史稿分别绑定其条件来源，导出不串用最新版本；Task2版本/导出与Task3浏览器用例。

## Shared Interfaces

### Backend

- `PatentComparisonInput(PatentFulltextInput)`增加`expected_source_hash,need_context,conditions_confirmed,conditions`。
- `generate_patent_comparison(body,settings,transport=None,cnipa_transport=None)`返回严格规范记录，接口`POST /api/patents/comparison`。
- 响应字段：`schema_version='patent-condition-comparison/1.0'`, `publication_number,title,model,provider_response_model,generated_at,need_context,conditions,source_snapshot,source_units,citation_method='source-unit-selection/1.0',acquisition_scope,model_selection,comparisons,citation_check,usage,usage_status,scope_note`。
- `model_selection={'comparisons':[{condition_id,status,explanation,unit_ids,follow_up_question}]}`保留模型顺序。
- 程序扩展的`comparisons`按输入顺序，每项`{condition:<原条件完整对象>,status,explanation,citations:[{unit_id,section,paragraph_id,quote}],follow_up_question}`。
- `citation_check={status:'matched',citation_count:N}`；`acquisition_scope`沿用缺失部分、四项未核验材料及warnings；完整usage三项非负整数且total=prompt+completion，否则null/status unknown。
- 错误采用`RetrievalError`；专用`invalid_comparison_response`/`comparison_source_changed`/`comparison_input_limit`，源身份及其他既有来源错误保留；前端显示安全message。

### Frontend state module

新增`app/static/patent-comparison-state.mjs`，下列函数纯同步，除标为async者。状态为单件专利自己的对象，由智能记录的`condition_comparisons[id]`持有，不直接修改智能记录。

`context={demand,record_identity,parent_run,parent_pending,fulltext}`：最新需求卡、主页面提供的稳定记录会话字符串、当前证据卡run、是否有待采用卡、当前加载正文。父身份仅供客户端追溯，不是服务器认证。

- `createComparisonState()` → `{draft:{loaded:false,need_context:'',conditions:[],next_id:1},confirmed:false,pending:null,entry:null,error:null}`。
- `loadComparisonConditions(state,context,replace=false)`：从四类事实导入，`open_questions`排除；已有草稿且replace=false须拒绝。≤8条默认全选、>8条不预选；不截断。每项含`condition_id,text,category,requirement,selected,origin:{field,index,original_text,edited}`；映射goals→goal/preference，contexts→context/context，existing_conditions→existing/context，constraints→constraint/mandatory，用户可改。
- `editComparison(state,action)`：`{type:'context',text}`、`{type:'add'}`、`{type:'remove',id}`、`{type:'item',id,field,value}`，item字段为text/category/requirement/selected；编辑撤销确认；新增other/context/manual，修改text标origin.edited。
- `confirmComparison(state,context,checked=true)`：核对条件和来源，保存本次编辑及完整上下文指纹；不进行网络调用。
- async `beginComparison(state,context,requestId)`：来源可用/父卡已采用/正文一致/已确认，冻结请求与完整本地basis；计算哈希；异步后再检查捕获状态；返回pending不修改旧entry。
- `comparisonPayload(state)`返回pending.payload深拷贝，仅包含API字段。
- async `acceptComparison(state,context,requestId,response)`：确认前后身份仍相同、逐项校验规范响应与引用，保存版本；迟到请求返回原状态；不符抛安全错误。响应必须核对`model_selection`与`comparisons`对应关系。
- `failComparison(state,requestId,message)`只影响对应pending和error，保留旧entry。
- `comparisonAvailability(context)`→null或不可生成原因，独立于BGE或旧检索需求的过期状态。
- `comparisonIsStale(state,context)`依据entry当前版本确认时的输入/来源与当前状态判断。
- `setComparisonNotes(state,text)`、`adoptComparison(state)`、`keepComparison(state)`，备注≤10000码点。
- `buildComparisonExport(state,context,nowISO)`→独立协议包装和深拷贝，包括过期状态、当前/待采用/历史版本与备注。
- 每个`revision={result,confirmed_input,condition_origins,parent_evidence,demand_card_snapshot,record_identity}`；`entry={revision,review_notes,history:[{revision,review_notes,notes_need_review}],pending_revision,notes_need_review}`。历史数据不得与当前draft复用引用。

主页面必须在await `acceptComparison`后再次检查当前上下文与请求身份（不可用过时捕获值覆盖最新主state），并按最新状态标过期。全局需求变化仅撤销确认，不清空草稿/旧结果；旧检索提示保留。

### Frontend panel

`createComparisonPanel({id,state,context,locked,reloadConfirmed,onLoad,onConfirmReload,onCancelReload,onEdit,onConfirm,onGenerate,onNotes,onAdopt,onKeep,onDownload})`返回details面板；没有已采用证据卡时显示前置说明。数据操作由回调负责，使用textContent；`onLoad`执行重载，已有草稿先走确认分支。

## Task 1 Backend contract and one-call source-checked generation

**Files:** 新`app/patent_comparison_models.py`,`app/patent_comparison.py`,`tests/test_patent_comparison.py`,`tests/test_patent_comparison_api.py`；修改`app/main.py`。

**Interfaces:** 使用Shared Interfaces Backend；前端以规范响应为唯一服务器事实来源。

- [ ] 写失败单元/API测试：输入上限、ID数量、三状态、零引用、未知/重复单元、漏项/新增/乱序、1200总长、来源变化及不配置时0模型调用。
- [ ] 运行`.venv/Scripts/python.exe -m pytest -q tests/test_patent_comparison.py tests/test_patent_comparison_api.py`，先确认失败原因是新契约未实现。
- [ ] 实现严格模型、提示词、前置来源核对、单次请求与程序复制；接口专用错误文案，不改旧生成器行为。
- [ ] 加入8条信息不足、截断/no retry、partial、重复JSON key、usage unknown/完整总数及旧卡不进入模型输入的用例；模型和CNIPA全部模拟。
- [ ] 运行Task1测试与既有`test_patent_evidence*`后端/API回归，记录RED/GREEN、调用计数及变更。

## Task 2 Per-patent editor state and response validation

**Files:** 新`app/static/patent-comparison-state.mjs`,`tests/test_patent_comparison_state.mjs`。

**Interfaces:** 实现Shared Interfaces Frontend state module，响应遵循Backend契约；现有`checkedEvidenceSource`,`evidenceManifest`,`evidenceSourceHash`,`evidenceSourceUnits`可复用，不能改变旧卡兼容。

- [ ] 写Node失败测试：导入/超过8条全选行为、编辑来源/稳定ID、重载确认、确认与父源变动、API payload不包含BGE/旧模型稿。
- [ ] 运行`node --test tests/test_patent_comparison_state.mjs`确认RED。
- [ ] 实现状态、深拷贝、同步可用性与异步哈希核验，模型选择/扩展完全对应、usage/citation_count/scope严格核对。
- [ ] 追加非BMP/重复文字、未知单元、迟到/核对期间变更、父卡1.0/1.1、逐版本basis与history/export、失效下载测试。
- [ ] Task2 Node测试GREEN，记录使用的规范响应夹具和边界。

## Task 3 Page integration and browser evidence

**Files:** 新`app/static/patent-comparison.mjs`,`tests/test_patent_comparison_browser.py`；修改`patent-smart.mjs`,`patent-evidence.mjs`及`styles.css`（以实际样式文件为准），必要的智能state初始化。

**Interfaces:** 使用Task2函数与panel契约，`/api/patents/comparison`沿用现有request超时/全局busy；视图复用导出的`createEvidenceCitation`（旧`citation`函数保持语义）。

- [ ] 先写模拟浏览器测试，沿用证据卡fixture经过真实页面，确认新增面板/按钮不存在而失败。
- [ ] 面板实现：新旧需求、全部可选条件、编辑/重载确认、生成确认、状态文字/引用/问题/范围、备注/版本与独立下载；窄屏按条目排列。
- [ ] 智能记录独立保存comparison状态，提供稳定record_identity；更新需求/父卡/正文立即撤销确认并标旧结果；其他旧导出不混入新协议。
- [ ] 浏览器模拟测试覆盖0调用准备、一次生成、禁止待采用稿覆盖、重新核对、引用高亮、下载全部版本、键盘/390px无横向溢出；不访问真实模型。
- [ ] 运行新浏览器测试与旧证据卡/智能检索浏览器回归，检查控制台和布局。

## Task 4 Verification documentation review and local delivery

**Files:** 新`docs/verification/patent-condition-comparison.md`；更新README、工程日志、简明技术交接、来源表、团队日志。测试/服务日志与截图只在忽略outputs。

- [ ] 运行完整Python与`node --test tests/*.mjs`，只统计唯一最终用例，不与子集累计。
- [ ] 独立整分支审查：重点五项Review Focus、引用/输入与历史来源、异常不增加付费请求；修复确认问题并有RED/GREEN依据。
- [ ] 登记Sci2Pol、Ai2 Scholar QA、案例推理仅思想参考；不采用代码/权重/数据，不声称通用工业适用性算法或专家训练。
- [ ] 写实际实现/模拟验收/未验证语义和真实调用边界，扫描密钥、绝对路径和敏感原文，git diff --check。
- [ ] 本地提交，不推送/合并/部署；安全重启本机8000开发服务以加载新代码，保留当前用户页面输入，不自动刷新，告知用户新开页面后使用。

## Completion rule

完成意味着新功能及离线端到端流程通过、独立审查问题已处理、来源与日志已更新；不包括真实工业适用性、语义准确率或真实API稳定性的证明。确认无真实供应商调用后再向用户汇报。
