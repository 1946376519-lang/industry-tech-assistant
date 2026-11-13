import test from 'node:test';
import assert from 'node:assert/strict';
import * as S from '../app/static/patent-smart-state.mjs';

const draft=()=>({problem:'恢复工业网络通信',goals:['业务恢复不超过60秒'],contexts:['制造车间'],
 existing_conditions:['保留网关与PLC'],constraints:['预算5万元','本地部署，数据不上传','停机不超过2小时'],open_questions:[]});
const plan=()=>({technical_concepts:['网络自愈'],application_contexts:['工业网络'],expansion_terms:[],
 queries:[{query:'网络自愈',field:'title',rationale:'合成测试查询'}],
 ranking_query:'恢复工业网络通信，预算5万元，本地部署，停机不超过2小时',
 explanation_zh:'合成AI建议，仅作软件验证',model:'synthetic-flash',generated_at:'2026-10-24T10:00:00Z'});

test('applying a plan preserves a manual topic and complete enterprise need',()=>{
 let state=S.createSmartState(draft());state=S.editSmartInput(state,'ranking_query','工业以太网故障恢复');
 const before=structuredClone(state),proposal=plan(),next=S.applySmartPlan(state,proposal);
 assert.equal(next.ranking_query,'工业以太网故障恢复');assert.equal(next.ranking_manual,true);
 assert.equal(next.need,before.need);assert.deepEqual(next.demand,before.demand);assert.deepEqual(state,before);
 assert.deepEqual(next.queries,[{query:'网络自愈',field:'title'}]);assert.equal(next.plan.ranking_query,proposal.ranking_query);
 proposal.ranking_query='后来改写';proposal.queries[0].query='后来改写';assert.notEqual(next.plan.ranking_query,proposal.ranking_query);
 assert.equal(next.plan.queries[0].query,'网络自愈');
 const pending=S.beginSmartRound(next).pending.record;
 assert.equal(pending.ranking_query,'工业以太网故障恢复');assert.match(pending.need_snapshot,/预算5万元/);
 assert.match(pending.need_snapshot,/数据不上传/);assert.match(pending.need_snapshot,/60秒/);
 assert.equal(pending.plan_snapshot.ranking_query,next.plan.ranking_query);
});

test('applying a plan leaves default topic automatic and preserves manual text on later demand changes',()=>{
 let state=S.applySmartPlan(S.createSmartState(draft()),plan());
 assert.equal(state.ranking_query,'恢复工业网络通信');assert.equal(state.ranking_manual,false);
 state=S.syncSmartDemand(state,{...draft(),problem:'识别工业网络故障'});
 assert.equal(state.ranking_query,'识别工业网络故障');assert.match(state.need,/预算5万元/);
 state=S.editSmartInput(state,'ranking_query','人工确认的恢复主题');
 state=S.applySmartPlan(state,plan());state=S.syncSmartDemand(state,draft());
 assert.equal(state.ranking_query,'人工确认的恢复主题');assert.equal(state.ranking_manual,true);
});

test('unused model topic remains strictly validated without mutating current fields',()=>{
 const state=S.editSmartInput(S.createSmartState(draft()),'ranking_query','当前匹配主题'),before=structuredClone(state);
 for(const value of ['', ' ', '长'.repeat(601),null])assert.throws(()=>S.applySmartPlan(state,{...plan(),ranking_query:value}),/方案|字段|600/);
 assert.deepEqual(state,before);
});

test('new plans cannot rewrite a previously frozen record or its actual score input',()=>{
 let state=S.applySmartPlan(S.createSmartState(draft()),plan());
 state=S.beginSmartRound(state);
 state=S.acceptSmartPage(state,{query:'网络自愈',field:'title',page:1,page_size:10,reported_total:0,reported_pages:0,
  has_next:false,has_previous:false,upstream_count:0,invalid_count:0,duplicate_count:0,records:[],warnings:[],retrieved_at:'2026-10-24T10:00:01Z'});
 state=S.finishSmartRound(state);const old=state.record,oldBytes=JSON.stringify(old);
 const next=S.applySmartPlan(S.editSmartInput(state,'ranking_query','新匹配主题'),{...plan(),ranking_query:'另一个AI建议'});
 assert.equal(next.record,old);assert.equal(JSON.stringify(old),oldBytes);
 const exported=S.buildSmartExport(next,'2026-10-24T10:01:00Z');
 assert.equal(exported.ranking_query,'恢复工业网络通信');assert.equal(next.ranking_query,'新匹配主题');
 assert.equal(exported.plan_snapshot.ranking_query,plan().ranking_query);
});

test('explicitly adopting a Chinese proposal changes only the next ranking topic',()=>{
 let state=S.editSmartInput(S.createSmartState(draft()),'ranking_query','industrial network recovery');
 state=S.applySmartPlan(state,{...plan(),ranking_query:'PLC工业网络故障恢复'});
 state=S.beginSmartRound(state);
 state=S.acceptSmartPage(state,{query:'网络自愈',field:'title',page:1,page_size:10,reported_total:0,reported_pages:0,
  has_next:false,has_previous:false,upstream_count:0,invalid_count:0,duplicate_count:0,records:[],warnings:[],retrieved_at:'2026-11-09T10:00:01Z'});
 state=S.finishSmartRound(state);const before=structuredClone(state),old=state.record;
 const next=S.useSmartPlanTopic?.(state);
 assert.equal(next?.ranking_query,'PLC工业网络故障恢复');assert.equal(next.ranking_manual,true);
 assert.equal(next.record,old);assert.equal(old.ranking_query,'industrial network recovery');
 assert.equal(next.need,before.need);assert.deepEqual(next.demand,before.demand);assert.deepEqual(state,before);
 assert.equal(S.syncSmartDemand(next,{...draft(),problem:'另一项技术问题'}).ranking_query,'PLC工业网络故障恢复');
});

test('a pure English proposal cannot be silently translated or adopted as a Chinese topic',()=>{
 const state=S.applySmartPlan(S.createSmartState(draft()),{...plan(),ranking_query:'industrial motor cooling'});
 const before=structuredClone(state);
 assert.throws(()=>S.useSmartPlanTopic?.(state),/中文|汉字/);assert.deepEqual(state,before);
});

test('changed need or demand makes the generated topic stale without changing saved records',()=>{
 const state=S.applySmartPlan(S.createSmartState(draft()),{...plan(),ranking_query:'工业网络故障恢复'});
 for(const changed of [S.editSmartInput(state,'need','新的人工需求'),S.syncSmartDemand(state,{...draft(),constraints:['新的限制']})]){
  const before=structuredClone(changed);
  assert.throws(()=>S.useSmartPlanTopic?.(changed),/变化|重新生成/);assert.deepEqual(changed,before);
 }
});

test('legacy plans remain data-readable but require renewed review before adopting a topic',()=>{
 const state={...S.createSmartState(draft()),plan:plan()},before=structuredClone(state);
 assert.equal(state.plan.ranking_query,plan().ranking_query);
 assert.throws(()=>S.useSmartPlanTopic?.(state),/原始需求|重新生成|旧方案/);assert.deepEqual(state,before);
});
