# 多份专利证据对照 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 将3—5件已有专利按同一组已确认企业条件整理成可回查原文、可独立下载的证据对照表，整理阶段不新增API调用。

**Architecture:** 在现有浏览器内存记录上增加只读校验、纯状态组装及独立展示模块。复用当前采用的1.1证据卡和单件条件对照，严格对齐共同条件；冻结来源、版本和备注快照，输入变化后保留旧表并标记过期。后端、BGE及原有生成/下载协议保持现有行为。

**Tech Stack:** 原生JavaScript ES modules、Web Crypto SHA-256、HTML/CSS；Node原生测试、现有pytest/Playwright模拟接口。无新增依赖。

**Spec:** [2026-10-23-multi-patent-evidence-design.md](../specs/2026-10-23-multi-patent-evidence-design.md)，使用者已批准设计并要求进入实施计划。

## Global Constraints

- 选择3—5个不同公开号；来自同一当前检索记录的可展示候选，已有available/partial正文及当前采用的`patent-evidence-card/1.1`；父卡有待采用稿时先在原入口处理，1.0卡不自动升级。
- 共同基准为选中专利的一份有效、当前采用的单件条件对照；用户确认背景及1—8条条件，不增加第二套编辑器或自动补生成。
- 背景逐字相同；条件按原值`[text, category, requirement]`精确集合匹配，允许顺序/局部ID不同；不trim、改写或合并，重复三元组视为歧义。
- 可用性为`ready / missing_comparison / pending_review / different_basis / stale / invalid_source`，与模型`consistent / conflict / insufficient`分开。基准无效阻止新表，候选无效只影响该列。
- 引用复合身份`publication_number + source_hash + unit_id`；核对完整正文、来源位置、原文单元、码点位置和复制引文，不只信任`citation_check`。
- 整理、原文展开及下载的新增API请求数均为0；无后端新路由、外部数据源、模型/权重调用、持久化或任意JSON导入。
- 专用导出`schema_version=multi-patent-evidence-comparison/1.0`及`assembly_usage={api_calls:0}`；旧模型用量另列。旧表按原快照下载，过期标记不得绑定当前新输入。
- 本阶段不生成候选技术路线或简报，不宣称工程可行性/技术成功概率。Sci2Pol仅方法参考，未采用其代码、权重或数据。
- 固定说明：“本表汇集已采用的模型初步阅读结果，只比较本次所选材料及共同条件；引用位置可核对，判断和工程效果仍需人工核对与验证。”

## Review Focus

1. 相同`c0001`对应不同文字，或相同条件不同ID/顺序：只能依三元组及背景对齐；任务2的`exact_basis_mapping`覆盖。
2. 两件专利都有`u000001`、重复中文及emoji：只能回到本件相应码点，篡改quote/位置/来源应拒收；任务1的`source_identity_and_unicode`覆盖。
3. SHA计算期间更换选件、需求、检索会话或采用稿：迟到结果不得替换旧表；任务2的`late_assembly_rejected`及任务3浏览器竞态覆盖。
4. 缺失/待采用/失效结果混同“信息不足”：必须独立列状态，来源无效列不泄漏疑似判断/引文；任务2的`availability_and_safe_export`覆盖。
5. 整理后修改输入再下载，或正在中文输入时重绘：下载保留旧快照，现有输入/采用流程不受破坏；任务2的`frozen_stale_export`及任务3的`editor_and_download_regression`覆盖。

## 文件职责与共享接口

| 文件 | 职责 |
| --- | --- |
| `app/static/patent-evidence-state.mjs` | 提供只读采用稿复核入口，复用已有`checkedRun`，不放宽旧接收规则 |
| `app/static/patent-comparison-state.mjs` | 提供只读采用修订复核入口，复用`contextSnapshot`与`checkedResponse` |
| `app/static/multi-patent-source.mjs`（新增） | 复核所选材料的来源/父稿/引用，返回规范化冻结材料 |
| `app/static/multi-patent-state.mjs`（新增） | 选择、共同条件、可用性、异步组装、过期判断与专用导出 |
| `app/static/multi-patent.mjs`（新增） | 选择控件、对照表/移动端视图和冻结来源展开，保持无网络职责 |
| `app/static/patent-smart.mjs`、`index.html`、`styles.css` | 最小接线、独立面板挂载与响应式样式 |
| `tests/fixtures/multi-patent-fixtures.mjs`（新增） | 3—5件合成中文专利及严格有效的1.1证据卡/条件对照，禁止生产绕过校验入口 |
| `tests/test_multi_patent_source.mjs`、`test_multi_patent_state.mjs`（新增） | 原生Node离线测试，包含失败材料与竞态 |
| `tests/test_multi_patent_browser.py`（新增） | 使用现有`page`/`app_server`及route模拟，检查完整页面流程和请求数 |

下述类型以JSDoc记录，不增加TypeScript构建：

- `MultiContext={smart_state,record_identity,comparison_contexts,visible_ids}`：`smart_state`为当前SmartState；`record_identity`沿用现有`comparisonContext(id)`生成的同一检索会话身份；`comparison_contexts[pub]`直接来自该函数；`visible_ids`来自可展示候选分组，排除低于展示阈值的记录，不扩大BGE展示范围。
- `MultiState={selected_ids,basis_id,basis_confirmation,matrix,error}`：选择顺序为列顺序；确认保存基准身份/条件及选件快照；初始为空，保留已生成matrix直至用户主动重新整理。选择/基准变动撤销确认，不擦除旧表。
- `VerifiedBundle={publication_number,title,fulltext,evidence_entry,comparison_revision,comparison_notes,source_hash,source_units}`：仅当前采用稿，深复制；evidence_entry只保留run/review_notes/notes_need_review，comparison_notes保存review_notes/notes_need_review；尚无条件对照时comparison_revision为null。核对后引用增加公开号、哈希、start/end；不将pending/history替换主稿。旧稿历史无需整包纳入矩阵。
- `MultiMatrix={schema_version,generated_at,input_snapshot,baseline,common_conditions,confirmation,columns,assembly_usage,scope_note}`：`input_snapshot`冻结需求、检索快照/身份、选件顺序及选中材料版本签名；每列包含`publication_number,title,availability,reasons`。仅ready列含`bundle,condition_id_map,cells`，cell保留基准条件ID、本地条件ID、原status/explanation/citations/follow_up_question。
- `readCurrent():{state:MultiState,context:MultiContext,request_id:string|null}`：每次读取实时值，不预先闭包固定旧context；组装前后同时比对state身份、本次request_id及选中上游签名。当前request_id由页面控制器在调用前设置、结束后清除。函数不修改传入对象，失败抛错，调用方保留旧表并显示错误。

---

### Task 1: 复用严格校验，得到可安全整理的单件材料

**Files:** 上表两个现有state模块、`multi-patent-source.mjs`、`tests/fixtures/multi-patent-fixtures.mjs`、`tests/test_multi_patent_source.mjs`。

**Interfaces:**

- `checkEvidenceRunForReuse(run, record, publicationNumber, fulltext):Promise<EvidenceRun>`：在evidence-state导出；先以原稿来源重算hash及原记录身份复用`checkedRun`检查自一致性，再比较当前record/来源绑定。不信任稿内声明的expected值。内容/引用损坏抛带`kind=invalid_source`的Error，自洽旧版本与当前绑定不同抛`kind=stale`。
- `checkComparisonRevisionForReuse(revision, context):Promise<Revision>`：在comparison-state导出；以修订冻结的输入/来源/父身份构造只读basis/payload复用`checkedResponse`，核对confirmed_input与result及元数据自一致性，再与当前context比较。错误分类同上，不因来源变旧将合法旧稿称损坏。
- `verifyMultiPatentBundle(context:MultiContext, publicationNumber:string):Promise<VerifiedBundle>`：在multi-patent-source导出；调用上述只读入口，核对正文与现存采用稿的同件来源及单元；无条件对照仍可返回null供任务2分类。错误抛出，不访问网络或改变原状态。
- `makeMultiFixture(count=3):Promise<MultiContext>`：测试专用，生成独立公开号、重复局部ID、中文/emoji及可追踪来源；使用正常协议构造有效稿。

- [x] **Step 1: 写失败用例**，fixture先含3件可用材料，并扩展5件、partial及重复句子。用例`source_identity_and_unicode`断言：

```javascript
assert.equal(bundle.evidence_entry.run.schema_version, 'patent-evidence-card/1.1');
assert.equal(citation.publication_number, selectedPub);
assert.equal(citation.source_hash, bundle.source_hash);
assert.equal(Array.from(paragraph.text).slice(citation.start, citation.end).join(''), citation.quote);
assert.deepEqual(context, before); // 只读，重复调用不改变采用稿或备注
await assert.rejects(verifyMultiPatentBundle(tamperedContext, selectedPub));
```

篡改表逐项覆盖pub、provider/URL、来源query/field/page/position、hash、单元清单/码点/quote、model_selection与复制结果不符、父身份/confirmed_input不符；不能由matched字段遮盖。partial的missing_sections/warnings须保真；自洽旧稿与当前来源不同断言kind=stale，伪造引文断言kind=invalid_source，无对照断言comparison_revision=null。
- [x] **Step 2: RED**，运行`node --test tests/test_multi_patent_source.mjs`，确认因新入口未定义失败；记录真正失败原因，不为语法错误凑RED。
- [x] **Step 3: 实现上述三个只读入口**。最大复用原验证器，必要提取不改变旧入参/接收语义；规范化复制引文的位置来自重新生成的unit，绝不搜索第一个相同字符串来定位。
- [x] **Step 4: GREEN及兼容检查**，运行`node --test tests/test_multi_patent_source.mjs tests/test_patent_evidence_state.mjs tests/test_patent_comparison_state.mjs`，所有用例通过，旧1.0卡原有操作仍通过；测试仅合成材料。
- [x] **Step 5: 提交此任务指定文件**，提交信息`feat: verify adopted patent evidence for local reuse`；不使用`git add .`。

### Task 2: 精确条件对齐、冻结矩阵及独立导出

**Files:** 新增`app/static/multi-patent-state.mjs`、`tests/test_multi_patent_state.mjs`；复用任务1fixture。

**Interfaces:** 消费任务1的`verifyMultiPatentBundle`及现有`isSmartStale`/`comparisonIsStale`。

- `createMultiPatentState():MultiState`；`selectMultiPatents(state,ids,context):MultiState`允许准备时0—5件，重复/不在可展示候选/无有效正文或采用1.1卡/父卡pending拒绝；整理时才要求3—5件。
- `chooseMultiBasis(state,publicationNumber,context):MultiState`；`confirmMultiBasis(state,context,checked=true):MultiState`核对基准资格和1—8条件，保存不可变确认信息。
- `buildMultiPatentMatrix(state,readCurrent,requestId,nowISO):Promise<MultiState>`：组装前后核对state身份、requestId及需求/会话/选件/基准/选中版本签名，返回含新冻结matrix的状态；迟到抛错，旧matrix保留。
- `multiMatrixIsStale(state,context):{stale:boolean,reasons:string[]}`：无matrix返回false/空原因；仅比对原选中材料及对应快照，不因无关候选变化误报。
- `buildMultiMatrixExport(state,context,nowISO):object`：深复制matrix，添加exported_at与stale/reasons，不重新组装或更改input_snapshot。

- [x] **Step 1: 写失败测试**，`selection_and_basis_bounds`覆盖2/3/5/6件、重复pub、旧卡、无效基准和1/8/9条条件。`exact_basis_mapping`覆盖同ID不同文、同文不同ID/顺序、近义句、空格差异、类别/要求不同、缺少/额外条件和重复三元组；背景必须逐字相同。

```javascript
assert.equal(matrix.columns[1].availability, 'ready'); // 同三元组、ID/顺序不同
assert.equal(matrix.columns[1].condition_id_map.c0001, 'c0008');
assert.equal(mismatch.columns[1].availability, 'different_basis');
assert.equal(mismatch.columns[1].cells, undefined);
assert.deepEqual(readyCell.status, oldComparison.status);
assert.deepEqual(readyCell.explanation, oldComparison.explanation);
```

另写`availability_and_safe_export`：六种可用性均能分别出现；comparison.pending/pending_revision标需处理新稿，parent.pending_run禁止选择/新整理；模型insufficient只存在ready格。invalid_source列仅safe身份/原因，导出无疑似bundle/cells；其他列仍ready。结构/引用损坏优先invalid_source；其余按pending→stale→missing→different_basis→ready判断，任务1的stale错误与现有stale检查共同构成已过期状态，基准任一不可用阻止新表。
- [x] **Step 2: RED**，运行`node --test tests/test_multi_patent_state.mjs`，确认新模块/接口缺失引起失败。
- [x] **Step 3: 实现状态接口**。三元组键用`JSON.stringify([text,category,requirement])`避免分隔符碰撞，先检测重复，再按集合匹配并按基准顺序映射。签名覆盖现有stale检查及正文/metadata、当前采用稿、pending、备注，不依赖局部ID或生成时间单独判断版本。除当前采用结果外不混入pending/history。
- [x] **Step 4: 加写`late_assembly_rejected`及`frozen_stale_export`失败用例再补实现**：用可控WebCrypto digest延迟，在await间改变需求、查询、会话、基准、选择、正文或采用稿，均不采用迟到表。整理后修改当前输入/父稿/备注，旧matrix及原状态不被改写；新导出stale=true，仍保留旧输入/来源/原备注；恢复相同上下文可重新主动整理。导出断言如下：

```javascript
assert.equal(exported.schema_version, 'multi-patent-evidence-comparison/1.0');
assert.deepEqual(exported.assembly_usage, {api_calls: 0});
assert.equal(exported.stale, true);
assert.deepEqual(exported.input_snapshot, original.input_snapshot);
assert.deepEqual(exported.columns[0].bundle.evidence_entry.run.usage, originalUsage);
```

- [x] **Step 5: GREEN**，运行`node --test tests/test_multi_patent_source.mjs tests/test_multi_patent_state.mjs`，覆盖上述命名用例与真实计数；对旧smart导出断言不新增condition_comparisons或本矩阵字段。
- [x] **Step 6: 提交此任务指定文件**，`feat: assemble frozen multi-patent condition matrices`。

### Task 3: 页面接入、原文展开及零调用流程验收

**Files:** 新增`app/static/multi-patent.mjs`、`tests/test_multi_patent_browser.py`；修改`app/static/patent-smart.mjs`、`index.html`、`styles.css`。

**Interfaces:** `createMultiPatentPanel({state,context,locked,onSelect,onBasis,onConfirm,onBuild,onDownload}):HTMLElement`，回调分别传ids/pub/checked或无参数。复用任务2接口；`patent-smart.mjs`构造实时MultiContext及readCurrent，将既有全局忙闲传入；异步返回还须核对捕获的multiState身份/本次requestId再采用。

- [x] **Step 1: 写模拟浏览器失败用例**`test_multi_patent_confirm_compare_sources_and_download`：通过现有检索/正文/证据/条件功能的route模拟准备3件材料；选件→基准→核对→整理→展开→下载。断言新面板、三列/共同条件、原状态/解释、技术点/条件/局限/AI推断/备注分开、来源范围/时间、复合引用身份正确。记录准备结束请求计数，之后所有动作模型/CNIPA请求增量均为0；导出满足任务2协议。
- [x] **Step 2: RED**，运行`.venv\Scripts\python.exe -m pytest -q tests/test_multi_patent_browser.py -k confirm_compare_sources_and_download`，确认新面板缺失导致失败。
- [x] **Step 3: 实现view及最小接线**。在`#patent-smart-results`中摘要/快照之后、分组列表之前挂载独立`#multi-patent-panel`。选择区直接列当前可展示且符合资格的材料，不改原排序/阈值；无材料给操作说明，已有旧表继续显示。按钮分别为“整理多份证据对照”“下载多份证据对照”；严格区分程序可用性和模型判断，输出Global Constraints中的固定说明。文字用textContent/DOM节点，引用使用冻结来源及`createEvidenceCitation`，不读取之后变化的正文；view不引入fetch。
- [x] **Step 4: 补失败用例再修复**`test_multi_patent_unavailable_columns_and_late_result`与`test_multi_patent_editor_and_download_regression`：覆盖不同条件/待处理/无对照列、基准失效、重复点击及SHA中改变上游；旧表stale下载；现有单件中文IME、条件编辑、采用/保留/下载及锁定继续正常。1440px/390px截图目视核对，整页无横向溢出；宽矩阵仅容器滚动或小屏分列，引用可读、键盘label/焦点有效。
- [x] **Step 5: GREEN**，运行`.venv\Scripts\python.exe -m pytest -q tests/test_multi_patent_browser.py tests/test_patent_comparison_browser.py tests/test_patent_evidence_browser.py`及`node --test tests/*.mjs`，全部通过；没有请求打到真实模型或源站。记录实际数量，不沿用旧922/93数字。
- [x] **Step 6: 提交此任务指定文件**，`feat: show traceable multi-patent evidence comparisons`。

### Task 4: 完整回归、独立审查及团队交接

**Files:** `README.md`、`docs/verification/patent-condition-comparison.md`（沿用存在的单件验证说明，追加多件章节）、`docs/engineering/development-log.md`、`team-development-log-2026-10-21.md`、`technical-handoff-2026-10-20.md`、`third-party-sources.md`；必要的非敏感证据放`docs/engineering/evidence/multi-patent-2026-10-23/`。

**Interfaces:** 使用任务1—3的生产入口及测试；不新增付费执行器。沿用用户已选“当前会话连续开发，最后独立代码审查”。

- [x] **Step 1: 全量验收**，运行`.venv\Scripts\python.exe -m pytest -q`、`node --test tests/*.mjs`及`git diff --check`，记录各自实际通过/失败、耗时和既有提示；集合/子集不重复相加。检查0新增网络/模型调用的浏览器证据，保存合成演示与导出样例，不覆盖用户当前页面/草稿或历史实验原件。
- [x] **Step 2: 独立代码审查**，一位新上下文审阅者核对批准spec、全部实现diff、Review Focus及实际测试。收到可复现问题先写失败回归再修复，重跑受影响测试；重大修复后再跑完整回归。不因审查另调用收费模型API，不调整既有评测答案。
- [x] **Step 3: 更新日志与来源采用表**，清楚写实际工作流：现有稿→来源/ID核对→共同条件映射→状态矩阵→冻结/过期→JSON。列自编代码、原生Web Crypto、原有DeepSeek/BGE角色和Sci2Pol仅思想参考；分清模拟验收、未测真实语义与产业效果。给成员稿控制在几段，详细命令/缺陷保留工程日志。新验证说明链接按仓库实际文件位置核对。
- [x] **Step 4: 文档与最终状态检查**，运行`.venv\Scripts\python.exe outputs/comparison-dev/check_documents.py`、`git diff --check`，检查链接、敏感信息、截图及可分享导出。仅提交本轮指定文件，提交信息`docs: record multi-patent comparison validation`；不提交无关用户改动，不推送/合并/部署。最终交付本地入口、功能/验证结果、零API说明及仍未实现的下一阶段。

## 计划自查与执行状态

已按批准设计逐节核对：范围/操作对应任务2—3，条件规则与状态对应任务2，来源保真对应任务1，异步/过期/独立导出对应任务2—3，验收及采用记录对应任务4；五项Review Focus均有具名测试负责。接口及返回字段前后一致，未将后续路线/简报生成塞入本阶段。使用者已确认计划，按连续开发方式完成任务1—3；完整Python925项及Node128项通过，独立只读代码审查无需修复项，审阅者独立复跑Node128项通过；完整软件验收、合成样例及文档核对已完成，详见开发日志D039。
