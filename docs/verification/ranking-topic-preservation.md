# 生成专利方案保留匹配主题

2026-10-24。用户明确批准上一步最小修复后要求“开始实现”。[设计](../superpowers/specs/2026-10-24-ranking-topic-preservation-design.md) · [计划](../superpowers/plans/2026-10-24-ranking-topic-preservation.md)。

## 根因与修改

`applySmartPlan`原本无条件把方案ranking_query写入当前匹配输入，并设ranking_manual=true；后端又要求该建议包含完整条件。这会覆盖人工主题，也会阻止默认主题随后自动同步需求卡。现有旧网络案例plan_snapshot=null，不能据它断言那次一定由AI方案造成；代码路径本身用合成响应复现。

现在有效方案只更新plan/queries，当前ranking_query、ranking_manual、need、demand和旧record不改。AI主题建议仍按原规则验证并复制到方案快照，UI用textContent展示“未自动应用”；实际评分继续取当前匹配框，下载分别保留实际输入与原建议。新默认仍随技术问题更新，人工输入保留；没有主题时不自动套用建议，提示手填，空主题检索在发来源请求前拒绝。没有新增采用按钮或协议版本。

后端提示词改为简短技术对象/问题/必要领域，不编造技术、不混入预算/部署/停机等适用性约束；完整用户需求仍进入原单次规划请求。调用次数、4096输出上限、strict schema、中文查询规则及错误处理不改。提示词改变的真实输出质量尚未实测，不新增语义正则改判。

## 逐步检查

- 4条新状态用例先见3失败/1通过，再见4通过：默认/人工主题、完整条件、空/超长建议仍拒收、原方案克隆、旧记录/导出冻结及实际新检索输入。
- 新默认主题浏览器例先见覆盖失败；实现后与原多路流程8项通过。随后空主题引导先见失败，再补提示；最终新浏览器3项通过，含实际mock评分请求/下载、完整条件、危险建议纯文本和人工填入后可检索。
- 旧make_plan测试准备现在显式填写匹配主题，后续证据/条件/路线测试继续执行原断言；不依赖已取消的自动覆盖行为。
- 后端新请求契约先见1失败，再使相关33项通过；仅核验发给模拟服务的指令、完整用户输入、单次调用和输出上限，不把mock响应当真实模型效果。

所有测试使用合成资料与模拟API；本单元真实DeepSeek/Kimi/BGE推理及CNIPA/OpenAlex检索调用0，无新第三方依赖或模型。原评分阈值、转换、权重及历史归档不变。多领域相关性回归、论文证据链和项目恢复仍留后续。

最终完整离线回归：Python **1024通过/79.45秒**（仅1条既有Starlette/httpx弃用提示）、JavaScript **164通过**。各相关子集和独立复跑不相加。新上下文只读审查无可操作发现，独立4条状态检查通过。默认主题、人工主题、空主题、完整条件、原文保护和旧记录均保留原边界，不将软件通过数称为模型准确率。

已核对并单独重启本地应用加载提示词，未重启BGE或刷新原用户标签。只读核对网页ok、DeepSeek Flash configured=true、固定BGE ready、3个静态文件与当前文件逐字节一致；没有触发生成或检索。新标签可加载新程序，原页面更新前先下载已有记录。

[合成状态检查](../engineering/evidence/ranking-topic-preservation-2026-10-24/state-check.json) · [合成界面截图](../engineering/evidence/ranking-topic-preservation-2026-10-24/topic-preserved.png) · [统计与边界](../engineering/evidence/ranking-topic-preservation-2026-10-24/summary.json) · [原字节清单](../engineering/evidence/ranking-topic-preservation-2026-10-24/manifest.json)。状态示例故意保留带约束的模拟AI建议，以证明不会自动覆盖实际主题，不代表改进提示词真的产生了该回复。
