import {evidenceSourceUnits} from './evidence-units.mjs';
import {describeMaterialScope} from './multi-patent-state.mjs';

// Reading aids are deterministic navigation/work-planning hints, never new evidence judgments.
const copy=structuredClone;
const MAX_HINTS=4;
const generic=new Set(['原文','未明','明确','说明','未列','列出','未提','提供','完整','具体','本次','相关','条件','技术','方案','是否','需要','补充','关系','范围','数据','问题','验证','信息','适用','未知','尚未','没有','未能','不能','情况','进行']);
function terms(text){
 const normalized=text.normalize('NFKC').toLowerCase(),result=new Set();
 for(const word of normalized.match(/[a-z][a-z0-9_-]*|\d+(?:\.\d+)?/gu)||[])result.add(word);
 for(const run of normalized.match(/[\p{Script=Han}]+/gu)||[]){const chars=Array.from(run);
  for(let i=0;i<chars.length-1;i++){const word=chars[i]+chars[i+1];if(!generic.has(word))result.add(word);}
 }
 return result;
}
function overlap(a,b){return [...a].filter(t=>b.has(t));}
function sourceHints(route,gap,snapshot,gapIndex){
 const queryTerms=terms(gap),candidates=[];
 for(const material of snapshot.materials.filter(m=>route.source_ids.includes(m.publication_number))){
  const units=evidenceSourceUnits(material.source_snapshot);
  for(const [index,unit]of units.entries()){
   const matched=overlap(queryTerms,terms(unit.text));
   if(matched.length<3)continue;
   candidates.push({material,unit,index,units,matched,rank:matched.length/Math.sqrt(Math.max(1,terms(unit.text).size))});
  }
 }
 candidates.sort((a,b)=>b.rank-a.rank||b.matched.length-a.matched.length||a.material.publication_number.localeCompare(b.material.publication_number)||a.index-b.index);
 const chosen=[];
 const add=item=>{if(chosen.length<MAX_HINTS&&!chosen.some(x=>x.material.publication_number===item.material.publication_number&&x.unit.unit_id===item.unit.unit_id))chosen.push(item);};
 // Adjacent formulas often have no Chinese query terms. Only include a following formula
 // if it shares named symbols with a matched sentence; it remains an unverified hint.
 for(const candidate of candidates.slice(0,3)){
  add(candidate);
  for(let offset=1;offset<=3;offset++){
   const next=candidate.units[candidate.index+offset];if(!next||next.section!==candidate.unit.section)break;
   if(/[a-z]\d*\s*=.*[+\-*/]/i.test(next.text.normalize('NFKC'))){
    const symbols=text=>new Set(text.normalize('NFKC').toLowerCase().match(/\b[a-z]\d*\b/g)||[]);
    if(overlap(symbols(candidate.unit.text),symbols(next.text)).length)add({...candidate,unit:next,matched:[]});
    break;
   }
   if(next.paragraph_id!==candidate.unit.paragraph_id)break;
  }
 }
 return chosen.map((item,index)=>({review_id:`ref-review-${route.route_id}-${gapIndex}-${index}`,
  publication_number:item.material.publication_number,source_hash:item.material.source_hash,
  unit_id:item.unit.unit_id,section:item.unit.section,paragraph_id:item.unit.paragraph_id,
  start:item.unit.start,end:item.unit.end,quote:item.unit.text,
  matched_terms:item.matched.slice(0,12),method:item.matched.length?'lexical_overlap':'adjacent_formula'}));
}
function acquisition(text,category){
 if(/预算|成本|费用|报价/.test(text))return {needed:'改造涉及的设备、软件、施工与维护清单及报价依据',method:'先列改造清单，再取得供应商报价；逐项核对是否计入原预算范围。'};
 if(/停机|施工|安装时间|改造时间/.test(text))return {needed:'安装、配置、回退和恢复生产各环节所需时间',method:'取得施工与回退计划，在可控环境演练并记录各环节时间；由现场人员确认可用窗口。'};
 if(/恢复|时延|响应|延迟/.test(text))return {needed:'业务起止口径、故障场景及实测记录',method:'先明确端到端计时的起止事件和故障场景，再在测试环境记录结果；不把部件切换时间直接等同于业务恢复。'};
 if(/本地|上传|出厂|云端|数据外/.test(text))return {needed:'组件部署位置、外部依赖与数据流向',method:'核对部署清单与数据流图，逐项确认是否需要外部服务、哪些数据会离开现场。'};
 if(/接口|兼容|不.*更换|网关|PLC|协议/i.test(text))return {needed:'现有设备型号、接口协议及允许改造范围',method:'整理现场设备和接口清单，对照候选结构确认连接、替换与配置要求；未说明的关系继续保留为待核实。'};
 if(category==='context'||category==='existing')return {needed:'已确认背景下仍缺少的具体适配信息',method:'请现场人员补充型号、工况和接口等相关资料；背景本身作为用户提供的前提，继续核对技术关系。'};
 return {needed:'与该问题有关的现场参数、原文说明或可重复试验记录',method:'先回看原文并收集相关现场资料，再确定可比较的工况、观测量和试验方法；不预设性能结果。'};
}
export function buildBriefReadingAids(result){
 const snapshot=result.input_snapshot,comparison=[],tasks=[],rechecks=[];
 for(const route of result.routes){
  const conflicts=[],unknown=[];
  for(const row of route.condition_comparisons){
   const bad=row.comparisons.filter(c=>c.status==='conflict'),missing=row.comparisons.filter(c=>c.status==='insufficient');
   if(row.condition.requirement==='mandatory'&&bad.length)conflicts.push({condition_id:row.condition.condition_id,text:row.condition.text,source_ids:bad.map(c=>c.publication_number)});
   if(missing.length)unknown.push({condition_id:row.condition.condition_id,text:row.condition.text,source_ids:missing.map(c=>c.publication_number)});
   const plan=acquisition(row.condition.text,row.condition.category);
   tasks.push({task_id:`${route.route_id}-${row.condition.condition_id}`,route_id:route.route_id,kind:'enterprise_condition',condition_id:row.condition.condition_id,
    question:row.condition.text,priority:bad.length?'先核对已记录冲突':missing.length?'补充条件信息':'后续验证条件',
    criterion_original:row.condition.text,criterion_requirement:row.condition.requirement,
    information_needed:plan.needed,acquisition_method:plan.method,
    recorded_statuses:row.comparisons.map(c=>({publication_number:c.publication_number,status:c.status})),
    recorded_questions:row.comparisons.map(c=>c.follow_up_question).filter(Boolean),status:'未执行，待核对'});
  }
  comparison.push({route_id:route.route_id,title:route.title,target_problem:route.target_problem,source_ids:copy(route.source_ids),
   mandatory_conflicts:conflicts,unknown_conditions:unknown,assumptions:copy(route.assumptions),gaps:copy(route.gaps),model_verification_steps:copy(route.verification_steps)});
  for(const [index,gap]of route.gaps.entries()){
   const hints=sourceHints(route,gap,snapshot,index),review={route_id:route.route_id,gap_index:index,query:gap,resolved:false,hints,
    note:'程序按词片查找的原文回查线索，尚未确认原文能否填补该缺口；未新增或替换已采用证据。'};
   rechecks.push(review);
   tasks.push({task_id:`${route.route_id}-gap-${index}`,route_id:route.route_id,kind:'source_gap',condition_id:null,question:gap,
    priority:hints.length?'先核对已有原文线索':'补充取证',criterion_original:null,criterion_requirement:null,
    information_needed:'确认这是原文已有信息、本次未获取内容，还是仍待验证的问题。',
    acquisition_method:hints.length?'先核对本简报列出的原文单元；确认信息范围后再决定是否需要补取材料或安排试验。':'回看本次取得范围和相关原文；必要时补取资料，再由技术人员确定试验问题和判定口径。',
    recorded_statuses:[],recorded_questions:[],status:'未执行，待核对'});
  }
 }
 return {schema_version:'industry-reading-aids/1.0',method:'deterministic_reading_and_verification_hints',new_model_calls:0,
  scope_note:'以下为程序生成的阅读与取证建议，不是原文技术结论或新增模型判断。词片相近不能据此认定语义支持、缺口已补齐或工程可行；不生成路线成功率或适用性排名。',
  material_coverage:{selected_count:snapshot.selected_ids.length,included_count:snapshot.materials.length,excluded_count:snapshot.excluded.length,
   statement:describeMaterialScope(snapshot.selected_ids.length,snapshot.materials.length)},
  route_comparison:comparison,verification_tasks:tasks,source_rechecks:rechecks};
}
