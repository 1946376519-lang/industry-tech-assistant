import {checkedEvidenceSource} from './patent-evidence-state.mjs';
import {comparisonIsStale} from './patent-comparison-state.mjs';
import {isSmartStale} from './patent-smart-state.mjs';
import {verifyMultiPatentBundle} from './multi-patent-source.mjs';

const copy = value => structuredClone(value);
const key = value => JSON.stringify(value);
const same = (a,b) => key(a) === key(b);
const fail = message => { throw Error(message); };
const conditionKey = item => key([item.text, item.category, item.requirement]);
export const MULTI_SCOPE = '本表汇集已采用的模型初步阅读结果，只比较本次所选材料及共同条件；引用位置可核对，判断和工程效果仍需人工核对与验证。';
export const MULTI_AVAILABILITY = {ready:'可用',missing_comparison:'尚未生成',pending_review:'需处理新稿',
  different_basis:'需要统一条件',stale:'已过期',invalid_source:'来源或引用无效'};

export function describeMaterialScope(selectedCount,includedCount) {
  if (!Number.isInteger(selectedCount) || selectedCount<1 || selectedCount>5
      || !Number.isInteger(includedCount) || includedCount<1 || includedCount>selectedCount) fail('材料范围数量无效。');
  const counts=`本次选择${selectedCount}件，纳入${includedCount}件可用材料`;
  if (includedCount===1) return `阶段性结果：${counts}；不构成跨材料对照，材料覆盖有限，仅按共同条件整理本件材料。`;
  if (includedCount===2) return `阶段性结果：${counts}；材料覆盖有限，仅比较本次材料及共同条件。`;
  return `${counts}；仅比较本次材料及共同条件，不代表覆盖全部相关成果。`;
}

export function createMultiPatentState() {
  return {selected_ids:[],basis_id:null,basis_confirmation:null,matrix:null,matrix_guard:null,error:null};
}
function recordFor(context) {
  const record = context.smart_state?.record;
  if (!record) fail('请先完成本次专利检索。');
  return record;
}
function eligible(context,id) {
  const record = recordFor(context), row = record.records.find(item=>item.publication_number===id);
  if (!context.visible_ids.includes(id) || !row) fail('请选择当前可展示候选中的专利。');
  if (record.evidence_cards?.[id]?.run?.schema_version !== 'patent-evidence-card/1.1') fail('请先准备当前采用的1.1证据卡。');
  if (record.evidence_cards[id].pending_run) fail('父证据卡有新稿，请先采用或保留当前稿。');
  checkedEvidenceSource(record.fulltexts_loaded?.[id]);
}
export function selectMultiPatents(state,ids,context) {
  if (!Array.isArray(ids) || ids.length>5) fail('最多选择5件专利。');
  if (new Set(ids).size!==ids.length) fail('公开号不能重复选择。');
  ids.forEach(id=>eligible(context,id));
  return {...state,selected_ids:[...ids],basis_id:ids.includes(state.basis_id)?state.basis_id:null,
    basis_confirmation:null,error:null};
}
function commonInput(state,context) {
  if (!state.selected_ids.includes(state.basis_id)) fail('请从选中专利中选择共同条件基准。');
  const comparison = recordFor(context).condition_comparisons?.[state.basis_id];
  if (!comparison?.entry?.revision) fail('基准专利尚无采用的条件对照，请先在单件入口准备。');
  if (comparison.pending || comparison.entry.pending_revision) fail('基准条件对照有新稿，请先处理。');
  const {confirmed_input:input,result} = comparison.entry.revision;
  if (!input || input.conditions_confirmed!==true || input.need_context!==result.need_context || !same(input.conditions,result.conditions))
    fail('基准确认输入与结果不一致。');
  if (!Array.isArray(input.conditions) || input.conditions.length<1 || input.conditions.length>8) fail('共同条件须为1—8条。');
  if (new Set(input.conditions.map(conditionKey)).size!==input.conditions.length) fail('基准条件存在重复项歧义。');
  if (isSmartStale(context.smart_state) || comparisonIsStale(comparison,context.comparison_contexts[state.basis_id]))
    fail('基准或检索输入已变化，请重新核对。');
  return copy(input);
}
function confirmationKey(state,context) {
  const record = recordFor(context);
  return key({selected:state.selected_ids,basis:state.basis_id,input:commonInput(state,context),
    record_identity:context.record_identity,demand:context.smart_state.demand,
    revision:record.condition_comparisons[state.basis_id].entry.revision,
    parent:record.evidence_cards[state.basis_id]?.run,source:record.fulltexts_loaded[state.basis_id]});
}
export function chooseMultiBasis(state,publicationNumber,context) {
  const next = {...state,basis_id:publicationNumber,basis_confirmation:null,error:null};
  eligible(context,publicationNumber);commonInput(next,context);return next;
}
export function confirmMultiBasis(state,context,checked=true) {
  if (!checked) return {...state,basis_confirmation:null};
  return {...state,basis_confirmation:{checked:true,fingerprint:confirmationKey(state,context),
    input:commonInput(state,context)},error:null};
}
function signature(state,context) {
  const smart = context.smart_state, record = smart?.record;
  return key({selected_ids:state.selected_ids,basis_id:state.basis_id,confirmation:state.basis_confirmation,
    record_identity:context.record_identity,need:smart?.need,ranking_query:smart?.ranking_query,queries:smart?.queries,demand:smart?.demand,
    record:record && {need:record.need_snapshot,ranking:record.ranking_query,queries:record.query_snapshot,demand:record.demand_snapshot},
    materials:state.selected_ids.map(id=>({id,visible:context.visible_ids.includes(id),
      row:record?.records?.filter(row=>row.publication_number===id).map(row=>({publication_number:row.publication_number,title:row.title,origins:row.origins})),
      fulltext:record?.fulltexts_loaded?.[id],evidence:record?.evidence_cards?.[id],comparison:record?.condition_comparisons?.[id],
      context:context.comparison_contexts?.[id]}))});
}
function sameBasis(input,basis) {
  if (input.need_context!==basis.need_context || input.conditions.length!==basis.conditions.length) return false;
  const keys = input.conditions.map(conditionKey);
  return new Set(keys).size===keys.length && basis.conditions.every(item=>keys.includes(conditionKey(item)));
}
function freeze(value) {
  if (value && typeof value==='object') { Object.freeze(value); for(const item of Object.values(value))freeze(item); }
  return value;
}
export async function buildMultiPatentMatrix(state,readCurrent,requestId,nowISO) {
  const initial = readCurrent(), context = initial.context;
  if (initial.state!==state || initial.request_id!==requestId) fail('本次整理已失效，请重新操作。');
  if (state.selected_ids.length<1 || state.selected_ids.length>5) fail('整理时请选择1—5件专利。');
  state.selected_ids.forEach(id=>eligible(context,id));
  const basis = commonInput(state,context);
  if (!state.basis_confirmation?.checked || state.basis_confirmation.fingerprint!==confirmationKey(state,context))
    fail('共同条件或选件已变化，请重新核对确认。');
  const captured = signature(state,context);
  const current = () => {
    const live = readCurrent();
    if (live.state!==state || live.request_id!==requestId || signature(live.state,live.context)!==captured)
      fail('核对期间输入、选件或版本已变化，请重新整理。');
  };
  const record = recordFor(context), columns = [];
  for (const id of state.selected_ids) {
    const row=record.records.find(item=>item.publication_number===id), comparison=record.condition_comparisons?.[id];
    let availability='ready',reasons=[],bundle;
    try { bundle=await verifyMultiPatentBundle(context,id); }
    catch(error) { availability=error.kind==='stale'?'stale':'invalid_source';reasons=[error.message]; }
    current();
    if (availability!=='invalid_source' && (comparison?.pending || comparison?.entry?.pending_revision)) {
      availability='pending_review';reasons=['请在单件条件对照中完成新稿处理后再整理。'];
    } else if (availability==='ready' && comparison?.entry && comparisonIsStale(comparison,context.comparison_contexts[id])) {
      availability='stale';reasons=['该件条件对照已过期，请在原入口核对条件及来源。'];
    } else if (availability==='ready' && !bundle.comparison_revision) {
      availability='missing_comparison';reasons=['尚无采用的单件条件对照；整理不会自动调用模型。'];
    } else if (availability==='ready' && !sameBasis(bundle.comparison_revision.confirmed_input,basis)) {
      availability='different_basis';reasons=['企业背景或完整条件集合不同，请在单件入口统一条件。'];
    }
    const column={publication_number:id,title:row.title,availability,reasons};
    if(availability==='ready') {
      const revision=bundle.comparison_revision,byKey=new Map(revision.confirmed_input.conditions.map(item=>[conditionKey(item),item]));
      column.condition_id_map=Object.fromEntries(basis.conditions.map(item=>[item.condition_id,byKey.get(conditionKey(item)).condition_id]));
      column.bundle=bundle;
      column.cells=basis.conditions.map(condition=>{
        const local=byKey.get(conditionKey(condition)),item=revision.result.comparisons.find(row=>row.condition.condition_id===local.condition_id);
        return {baseline_condition_id:condition.condition_id,local_condition_id:local.condition_id,status:item.status,
          explanation:item.explanation,citations:copy(item.citations),follow_up_question:item.follow_up_question};
      });
    }
    columns.push(column);
  }
  const baseline=columns.find(col=>col.publication_number===state.basis_id);
  if (baseline.availability!=='ready') fail(`共同条件基准不可用：${baseline.reasons.join('；')}`);
  current();
  const matrix={schema_version:'multi-patent-evidence-comparison/1.0',generated_at:nowISO,
    input_snapshot:{demand:copy(context.smart_state.demand),record_identity:context.record_identity,
      need_snapshot:record.need_snapshot,ranking_query:record.ranking_query,query_snapshot:copy(record.query_snapshot),
      demand_snapshot:copy(record.demand_snapshot),selected_ids:[...state.selected_ids],
      selected_versions:columns.map(col=>({publication_number:col.publication_number,availability:col.availability,
        ...(col.bundle?{source_hash:col.bundle.source_hash,evidence_generated_at:col.bundle.evidence_entry.run.generated_at,
          comparison_generated_at:col.bundle.comparison_revision.result.generated_at}:{})}))},
    baseline:{publication_number:state.basis_id,parent_evidence:copy(baseline.bundle.comparison_revision.parent_evidence),
      comparison_generated_at:baseline.bundle.comparison_revision.result.generated_at},
    common_conditions:copy(basis.conditions),need_context:basis.need_context,confirmation:copy({checked:true,input:basis}),
    columns,assembly_usage:{api_calls:0},scope_note:MULTI_SCOPE};
  // The private guard contains untrusted revisions too; never include it in JSON exports.
  return {...state,matrix:freeze(matrix),matrix_guard:captured,error:null};
}
export function multiMatrixIsStale(state,context) {
  if (!state.matrix) return {stale:false,reasons:[]};
  try {
    if (signature(state,context)!==state.matrix_guard || isSmartStale(context.smart_state))
      return {stale:true,reasons:['需求、查询、共同基准、选件或采用版本已变化；本表保留整理时快照。']};
    return {stale:false,reasons:[]};
  } catch { return {stale:true,reasons:['当前检索或材料已不可用；本表仍保留原快照。']}; }
}
export function buildMultiMatrixExport(state,context,nowISO) {
  if (!state.matrix) fail('请先整理多份证据对照。');
  return {...copy(state.matrix),exported_at:nowISO,...multiMatrixIsStale(state,context),
    material_scope:describeMaterialScope(state.matrix.input_snapshot.selected_ids.length,state.matrix.columns.filter(col=>col.availability==='ready').length)};
}
