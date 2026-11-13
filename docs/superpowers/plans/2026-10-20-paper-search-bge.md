# 论文检索与 BGE 接入实施计划

> 执行采用当前会话连续开发、测试驱动和最终独立审查；独立组件可分工，接口与验收由主代理统一核对。

**目标**：在现有需求卡之后实现真实候选检索、BGE重排、来源展示与完整JSON导出。
**设计依据**：[已讨论的接入设计](../specs/2026-10-20-paper-search-bge-design.md)。使用者2026-10-20要求记录反馈并开始后续工作，继续该既定范围。
**架构**：原FastAPI应用调用OpenAlex与独立回环BGE服务，浏览器只访问应用后端；使用已验证的本地权重，不导入探针脚本。
**技术栈**：Python/FastAPI/Pydantic/httpx、独立Torch/Transformers、原生HTML/CSS/JavaScript。

## 全局约束

- 单次OpenAlex请求最多30条，25秒与8MiB上限；仅发送检索词，不发企业需求全文。
- 查询200字符、匹配需求600字符；BGE查询192tokens、配对512tokens、only_second、batch3、单任务。
- 固定模型 BAAI/bge-reranker-v2-m3，revision 953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e，校验本地权重。
- score=tanh(raw_score/2)；推荐[0,1]、默认折叠[-0.5,0)、低于-0.5仅完整导出、未评分为null。
- 原始分排序与同分原序；不以四舍五入或浮点饱和值重排，不把分数当概率。
- 不自动重试、下载、改CPU或升级付费服务；失败保留旧记录，重排失败保留本次候选。
- 原需求卡导出1.0不变；检索独立导出paper-search/2.0；源文本使用textContent。

## 接口与记录约定

- GET /api/retrieval-status：`{status:"ready"|"unavailable", model?,revision?,device?,dtype?,...}`。
- POST /api/search-plans：输入`{problem,goals,contexts,existing_conditions,constraints}`，四类为字符串数组；输出`{query,explanation_zh,terms:[{zh,en}],model,generated_at}`。
- POST /api/papers/search：输入`{query,ranking_query}`；输出`{provider:"OpenAlex",retrieved_at,query,ranking_query,reported_total,upstream_count,invalid_count,duplicate_count,papers,rerank,score_transform,thresholds}`。
- papers始终为全部有效候选，包含规范题录、完整摘要、abstract_status、original_rank，以及raw_score、score、display_group、rerank_rank、unscored_reason、tokens_before、tokens_after、truncated、passage_used、input_ids；未运行的评分字段为null。
- rerank为`{status:"succeeded"|"failed"|"unavailable"|"not_applicable",reason?,error?,metadata:null|{model,revision,device,dtype,max_length,query_max_tokens,batch_size,duration_ms}}`。
- BGE服务GET /healthz返回`{status:"ready"|"unavailable",model,revision,device,dtype,max_length,query_max_tokens,batch_size}`；POST /rerank使用设计原契约，返回扁平模型元数据与scores。
- 前端为本次记录补入demand_snapshot、输入来源、原始检索词建议及exported_at，不修改后端分组结果。

## 重点检查

1. 错误摘要位置、重复DOI、不可信URL或外部HTML不能伪造来源或执行脚本。
2. BGE版本错误、缺项、重复ID、非有限数须全批未评分，不能部分成功。
3. 长需求不可静默裁剪；材料截断需保存实际token与片段。
4. 输入变更、生成/检索并发、80秒超时后晚到响应不能覆盖新状态。
5. 缺摘要、零推荐、低于阈值与原序切换不能使页面或导出丢失候选。

## 任务一 数据源与应用接口

文件：app/paper_models.py、app/openalex.py、app/retrieval.py、app/search_plans.py；修改app/main.py、app/config.py；测试tests/test_paper_search.py。

- [x] 先写失败测试：索引重建与坏索引、去重与安全链接、上游限流/超限/空结果、分数边界及非有限值、重排失败候选保留、生成仅发送明确需求。
- [x] 观察RED，再实现独立Pydantic输入模型和固定外部HTTP适配；generate_search_plan沿用DeepSeek JSON模式、60秒及无重试。
- [x] 校验本地重排响应完整性与运行参数；应用只接受回环地址，不转发外部任意URL。
- [x] 运行测试确认GREEN，并保留既有32项非浏览器及10项Node测试。

## 任务二 常驻本地重排服务

文件：bge_service/__init__.py、bge_service/main.py、bge_service/engine.py、requirements-reranker.txt；测试tests/test_bge_service.py。

- [x] 先写可替换评分器测试，观察RED：输入限制、ID、单任务忙碌、超长查询、截断记录、异常状态与不泄露路径。
- [x] 实现create_app(engine=None,model_path=None)，启动固定本地权重校验，CUDA FP16推理；生产代码不导入outputs。
- [x] 仅加载一次，以only_second保留查询并返回真实input_ids与采用片段；请求取消后任务实际结束前保持忙碌。
- [x] 离线GREEN后由主代理安装独立HTTP依赖并实际启动；禁止运行时下载或CPU静默退化。

## 任务三 前端与导出

文件：app/static/retrieval-state.mjs、app/static/retrieval.mjs；修改app/static/index.html、styles.css、app.mjs；测试tests/test_retrieval_state.mjs、tests/test_retrieval_browser.py。

- [x] 先写失败状态/浏览器测试：旧快照保留、默认查询组合、人工输入不覆盖、分区与同组排序、全部导出、取消与过期响应。
- [x] 实现检索词与匹配需求双输入、主动生成、状态检查一次、请求互斥、结果与评分详情。
- [x] 推荐前10与展开、补充默认关闭、未评分单列；低分不另设显示区。只按后端display_group分区。
- [x] 保留原需求卡下载；检索JSON包含全量候选和独立需求快照。
- [x] 离线GREEN，旧浏览器流程及窄屏无溢出通过。

## 任务四 实际验收与交接

- [x] 使用公开通风降噪需求完成一次真实OpenAlex→BGE→网页→完整下载；记录查询、候选数、摘要数、分区、最长输入、截断、耗时及实际模型元数据。
- [x] 同进程第二次评分确认复用，补充接近512tokens的材料负载检查；不把合成性能外推。
- [x] DeepSeek检索词建议为可选独立验收，不重复付费调用充数。
- [x] 独立只读代码审查，必要修复后重跑相关检查；不把运行成功当成检索效果提高。
- [x] 更新简洁交接、第三方来源、开发日志、启动说明与验证记录；同步本地Git版本，不擅自推送或发布。

执行结果：2026-10-20完成本计划产品范围；144项Python、17项Node通过及真实单例验收。详情见 docs/verification/paper-search.md。推荐0是保留的实际结果，检索效果评价和技术简报仍待后续阶段。
