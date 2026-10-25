/** Local, deterministic review cues. Never a semantic verifier or a model score. */
import {canonical,validateTechnicalAnalysis,validateTechnicalRoutes,freezeTechnical} from './technical-workspace-state.mjs';

export const TECHNICAL_QUALITY_SCOPE='引用位置已核对，语义仍需核对。以下为程序按词面和模型初读状态生成的复核提示，可能漏报或误报；没有提示也不表示解释成立。数字相同不能证明指标、单位、工况或适用范围相同。必须条件“一致”仅为模型初读，未证明工程可行；原始文字、引用和条件均保留。';
const clone=v=>JSON.parse(JSON.stringify(v));
const missingInformation=/(?:未(?:提及|提到|给出|说明|报告|披露|验证|提供|明确)|未在[^。；;]{0,80}(?:验证|测试)|没有(?:说明|给出|提供|报告|验证|实物|实测)|缺少|缺乏|未见|尚无|not\s+(?:reported|specified|provided|tested|validated)|no\s+(?:evidence|validation|experiment))/i;
const compound=text=>/[；;]/.test(text)||/(?:并|且|以及|同时|无需|\band\b|\bwhile\b|\bwhereas\b)/i.test(text)||(text.match(/[、]/g)||[]).length>=2;
const quantitativeTerms=text=>[...new Set((text.match(/(?:\d+(?:[.,]\d+)?(?:\s*[–—-]\s*\d+(?:\.\d+)?)?\s*(?:%|％|毫秒|微秒|纳秒|秒|分钟|小时|万元|元|倍|Mbps\b|Gbps\b|MHz\b|kHz\b|Hz\b|MB\b|ms\b|μs\b|us\b|ns\b|s\b))|零丢包|亚毫秒(?:级)?|sub[- ]?millisecond|zero(?:[- ]packet)? loss/gi)||[]))];
const normalized=text=>text.toLowerCase().replace(/\s/g,'').replace(/[–—]/g,'-').replace(/％/g,'%');

function checkFinding(flags,{text,citations},context,path){
 const base={...context,path,text,citation_unit_ids:citations.map(c=>c.unit_id)};
 if(path.startsWith('limitations[')&&missingInformation.test(text))flags.push({...base,code:'limitation_missing_information_review',message:'含缺失或未验证表述：请核对是否为原文明示局限，还是所附材料未说明的信息；规则不判断归类正误。',details:{}});
 if(compound(text))flags.push({...base,code:'compound_claim_review',message:'含并列或多个动作的词面线索：请逐项核对所选引文是否覆盖全部主张；全文其他位置存在相关内容不能代替当前出处。',details:{}});
 const claimTerms=quantitativeTerms(text);
 if(claimTerms.length){
  const quoteTerms=quantitativeTerms(citations.map(c=>c.quote).join('\n')),selected=new Set(quoteTerms.map(normalized));
  flags.push({...base,code:'quantitative_claim_review',message:'含量化说法：请核对所选引文的指标、单位、仿真/实验范围及适用工况。词面未出现可能是换算或改写；词面出现也不证明语义支持。',details:{claim_terms:claimTerms,quote_terms:quoteTerms,unmatched_terms:claimTerms.filter(t=>!selected.has(normalized(t)))}});
 }
}
function mandatorySummary(conditions){
 const mandatory={total:conditions.length,conflict:0,insufficient:0,consistent:0};
 for(const c of conditions)mandatory[c.status]++;
 return {mandatory,conditions};
}

export function deriveTechnicalQuality({analyses,routes=null}){
 if(!Array.isArray(analyses))throw Error('质量投影需要冻结的材料阅读。');
 analyses.forEach(validateTechnicalAnalysis);
 if(routes){
  validateTechnicalRoutes(routes);
  if(canonical(analyses)!==canonical(routes.input_snapshot.selected_analyses))throw Error('质量投影材料与路线冻结版本不同。');
 }
 const flags=[];
 for(const a of analyses){
  const s=a.source_snapshot,context={area:'analysis',source_id:s.source_id,route_id:null,coverage:s.coverage};
  for(const key of ['technical_points','limitations','inferences'])a[key].forEach((v,i)=>checkFinding(flags,v,context,`${key}[${i}]`));
  checkFinding(flags,a.relevance,context,'relevance');
  a.comparisons.forEach((v,i)=>checkFinding(flags,{text:v.explanation,citations:v.citations},context,`comparisons[${i}].explanation`));
 }
 if(routes)for(const route of routes.routes){
  const context={area:'route',source_id:null,route_id:route.route_id,coverage:null};
  route.technical_basis.forEach((v,i)=>checkFinding(flags,v,context,`technical_basis[${i}]`));
  // Proposals are explicitly inferences, but their quantified outcomes still need scope review.
  checkFinding(flags,{text:route.proposal,citations:route.technical_basis.flatMap(v=>v.citations)},context,'proposal');
 }
 const readingReadiness=analyses.map(a=>({source_id:a.source_snapshot.source_id,...mandatorySummary(a.comparisons.filter(c=>c.condition.requirement==='mandatory').map(c=>({condition:clone(c.condition),status:c.status})))}));
 const routeReadiness=routes?routes.routes.map(route=>({route_id:route.route_id,...mandatorySummary(route.condition_comparisons.filter(c=>c.condition.requirement==='mandatory').map(c=>({condition:clone(c.condition),status:c.comparisons.some(v=>v.status==='conflict')?'conflict':!c.comparisons.length||c.comparisons.some(v=>v.status==='insufficient')?'insufficient':'consistent',source_statuses:c.comparisons.map(v=>({source_id:v.source_id,status:v.status}))})))})):[];
 return freezeTechnical({schema_version:'technical-quality/1.0',method:'deterministic_review_hints',semantic_verification:'not_performed',scope_note:TECHNICAL_QUALITY_SCOPE,flags,readiness:{basis:'model_initial_reading',engineering_verified:false,analyses:readingReadiness,routes:routeReadiness}});
}
