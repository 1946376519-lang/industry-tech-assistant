/** Explicit local recovery of frozen candidates. No fetches or model generation here. */
export const SCORE_FIELDS = ['raw_score','score','display_group','rerank_rank','unscored_reason','tokens_before','tokens_after','truncated','passage_used','input_ids'];
const copy = structuredClone;
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const eligible = paper => paper.abstract_status === 'available' && typeof paper.abstract === 'string' && Boolean(paper.abstract.trim());
const fail = message => { throw Object.assign(Error(message), {code:'invalid_response'}); };
const summaries = value => ({ranking_query:typeof value?.ranking_query === 'string' ? value.ranking_query : '',
  finished_at:typeof value?.finished_at === 'string' ? value.finished_at : null,
  status:typeof value?.status === 'string' ? value.status : 'unknown',
  model:typeof value?.model === 'string' ? value.model : null, revision:typeof value?.revision === 'string' ? value.revision : null,
  scores:(Array.isArray(value?.scores)?value.scores:[]).slice(0,5000).map(row=>Object.fromEntries(
    ['id','raw_score','score','display_group','rerank_rank','unscored_reason'].map(key=>[key,row[key]??null])))});

export function diagnosePaperRecord(record) {
  const papers=record?.papers||[],unscored_reasons={};
  let missing_abstract=0,failed=0,scored=0,negative=0;
  for(const paper of papers){
    if(!eligible(paper))missing_abstract++;
    if(Number.isFinite(paper.raw_score)&&Number.isFinite(paper.score)){scored++;if(paper.score<0)negative++;}
    else {
      const reason=eligible(paper)?paper.unscored_reason||record.rerank?.error?.code||'not_run':'missing_abstract';
      unscored_reasons[reason]=(unscored_reasons[reason]||0)+1;
      if(eligible(paper)&&!['not_run','rerank_pending'].includes(reason))failed++;
    }
  }
  return {total:papers.length,eligible:papers.filter(eligible).length,missing_abstract,failed,scored,negative,unscored_reasons};
}

export function validatePaperRecoveryRecord(record) {
  if(Object.hasOwn(record,'score_history')&&(!Array.isArray(record.score_history)||record.score_history.length>2||record.score_history.some(item=>
    !object(item)||!Array.isArray(item.scores)||item.scores.length>5000||item.scores.some(row=>!object(row)||typeof row.id!=='string'))))fail('旧评分历史格式无效，当前项目保留。');
  if(Object.hasOwn(record,'local_rerank')){
    const local=record.local_rerank;
    if(!object(local)||local.schema_version!=='paper-local-rerank/1.0'||local.source_basis!=='reused_client_candidates'||
      !['succeeded','stopped','failed'].includes(local.status)||typeof local.ranking_query!=='string'||
      !Number.isSafeInteger(local.scored_count)||local.scored_count<0||local.source_query!==record.query||local.source_retrieved_at!==record.retrieved_at)
      fail('本地重排记录格式或原来源快照不符，当前项目保留。');
  }
  return record;
}

export function beginPaperRecovery(record,{ranking_query,current_query,demand_snapshot,started_at,ranking_query_origin='manual'}) {
  if(!Array.isArray(record?.papers)||!record.papers.length||record.papers.length>5000)fail('没有可本地重排的有效候选。');
  if(typeof ranking_query!=='string'||!ranking_query.trim()||Array.from(ranking_query.trim()).length>600)fail('请填写1至600字符的匹配主题；不会自动截短。');
  const ids=new Set();
  for(const paper of record.papers){
    if(typeof paper.id!=='string'||!paper.id.trim()||ids.has(paper.id)||typeof paper.title!=='string'||!paper.title.trim()||!Number.isSafeInteger(paper.original_rank)||paper.original_rank<1)fail('已有候选编号、标题或来源名次无法核对。');
    ids.add(paper.id);
  }
  const materials=record.papers.filter(eligible).map(paper=>Object.fromEntries(['id','title','abstract','original_rank'].map(key=>[key,paper[key]])));
  if(!materials.length)fail('已有候选均缺少可用摘要，不能调用本地评分。');
  validatePaperRecoveryRecord(record);
  const previous=summaries({ranking_query:record.local_rerank?.ranking_query??record.ranking_query,
    finished_at:record.local_rerank?.finished_at??record.retrieved_at,status:record.rerank?.status,
    model:record.rerank?.metadata?.model,revision:record.rerank?.metadata?.revision,scores:record.papers});
  const working=copy(record);
  working.score_history=[...(record.score_history||[]).slice(-1).map(summaries),previous];
  working.papers=working.papers.map(paper=>({...paper,raw_score:null,score:null,display_group:'unscored',rerank_rank:null,
    unscored_reason:eligible(paper)?'rerank_pending':'missing_abstract',tokens_before:null,tokens_after:null,truncated:false,passage_used:null,input_ids:null}));
  working.ranking_query=ranking_query.trim();working.ranking_query_origin=ranking_query_origin;
  working.rerank={status:'pending',metadata:null};
  working.local_rerank={schema_version:'paper-local-rerank/1.0',source_basis:'reused_client_candidates',status:'running',started_at,
    finished_at:null,ranking_query:ranking_query.trim(),current_query,demand_snapshot:copy(demand_snapshot),
    source_query:record.query,source_retrieved_at:record.retrieved_at,total_count:working.papers.length,
    eligible_count:materials.length,scored_count:0,completed_batches:0,stop_reason:null};
  const batches=[];for(let i=0;i<materials.length;i+=30)batches.push(materials.slice(i,i+30));
  return {record:working,batches,next_batch:0};
}

function validateScore(row,ids) {
  if(!object(row)||!ids.has(row.id)||SCORE_FIELDS.some(key=>!Object.hasOwn(row,key))||
    !Number.isFinite(row.raw_score)||!Number.isFinite(row.score)||row.score< -1||row.score>1||Math.abs(row.score-Math.tanh(row.raw_score/2))>1e-9||
    row.display_group!==(row.score>=0?'recommended':row.score>=-.5?'supplementary':'below_threshold')||
    !Number.isSafeInteger(row.rerank_rank)||row.rerank_rank<1||row.rerank_rank>ids.size||row.unscored_reason!==null||
    !Number.isSafeInteger(row.tokens_before)||!Number.isSafeInteger(row.tokens_after)||row.tokens_after<1||row.tokens_after>512||row.tokens_after>row.tokens_before||
    typeof row.truncated!=='boolean'||row.truncated!==(row.tokens_before>row.tokens_after)||typeof row.passage_used!=='string'||!row.passage_used.trim()||
    !Array.isArray(row.input_ids)||row.input_ids.length!==row.tokens_after||row.input_ids.some(id=>!Number.isSafeInteger(id)||id<0))fail('本地评分批次的编号、分值或输入记录无法核对，本批未采用。');
}

export function acceptPaperRecoveryBatch(run,response) {
  const batch=run.batches[run.next_batch];
  if(!batch||response?.schema_version!=='paper-rerank-batch/1.0'||response.status!=='succeeded'||response.source_basis!=='reused_client_candidates'||
    !Array.isArray(response.scores)||response.scores.length!==batch.length||!object(response.metadata))fail('本地评分返回格式或数量不符，本批未采用。');
  const meta=response.metadata;
  if(['model','revision','device','dtype'].some(key=>typeof meta[key]!=='string'||!meta[key].trim())||
    ['max_length','query_max_tokens','batch_size'].some(key=>!Number.isSafeInteger(meta[key])||meta[key]<1)||
    !Number.isFinite(meta.duration_ms)||meta.duration_ms<0)fail('本地模型运行信息无法核对，本批未采用。');
  const previous=run.record.rerank.metadata;
  if(previous&&['model','revision','device','dtype','max_length','query_max_tokens','batch_size'].some(key=>previous[key]!==meta[key]))fail('同轮模型版本或运行配置已变化，本批未采用。');
  const expected=new Set(batch.map(paper=>paper.id)),updates=new Map();
  for(const row of response.scores){validateScore(row,expected);if(updates.has(row.id))fail('本地评分出现重复编号，本批未采用。');updates.set(row.id,row);}
  const papers=run.record.papers.map(paper=>updates.has(paper.id)?{...paper,...Object.fromEntries(SCORE_FIELDS.map(key=>[key,copy(updates.get(paper.id)[key])]))}:paper);
  const ranks=new Map(papers.filter(p=>Number.isFinite(p.raw_score)).sort((a,b)=>b.raw_score-a.raw_score||a.original_rank-b.original_rank).map((p,i)=>[p.id,i+1]));
  const record={...run.record,papers:papers.map(paper=>ranks.has(paper.id)?{...paper,rerank_rank:ranks.get(paper.id)}:paper),
    rerank:{status:'partial',metadata:{...copy(meta),duration_ms:(previous?.duration_ms||0)+meta.duration_ms}},local_rerank:{...run.record.local_rerank,scored_count:ranks.size,completed_batches:run.next_batch+1}};
  return {...run,record,next_batch:run.next_batch+1};
}

export function finishPaperRecovery(run,{reason=null,message=null,finished_at}) {
  if(!reason&&run.next_batch!==run.batches.length)fail('本轮仍有未评分批次，不能标为完成。');
  const record={...run.record,papers:run.record.papers.map(paper=>paper.raw_score===null&&eligible(paper)?{...paper,unscored_reason:reason||'not_run'}:paper)};
  record.rerank={...record.rerank,status:reason?(record.local_rerank.scored_count?'partial':'failed'):'succeeded',
    ...(reason?{error:{code:reason,message:message||'本地重排未完成，已校验新分与未评分候选保留。'}}:{})};
  record.local_rerank={...record.local_rerank,status:reason?(reason==='user_stopped'?'stopped':'failed'):'succeeded',finished_at,stop_reason:reason};
  return record;
}

export function paperSourceCooldown(snapshot,now=Date.now()) {
  const state=['unknown','ready','rate_limited','budget_exhausted','unavailable'].includes(snapshot?.state)?snapshot.state:'unknown';
  let until=typeof snapshot?.resets_at==='string'?Date.parse(snapshot.resets_at):NaN;
  if(!Number.isFinite(until)&&Number.isFinite(snapshot?.retry_after_seconds)&&snapshot.retry_after_seconds>=0)
    until=(snapshot.checked_at_ms??now)+snapshot.retry_after_seconds*1000;
  const limited=['rate_limited','budget_exhausted'].includes(state);
  return {state,blocked:limited&&Number.isFinite(until)&&until>now,until:Number.isFinite(until)?until:null,
    retry_after_seconds:Number.isFinite(until)?Math.max(0,Math.ceil((until-now)/1000)):null};
}
