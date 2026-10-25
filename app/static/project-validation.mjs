import {assertSettledProject} from './project-state.mjs';

const fail=()=>{throw Error('项目工作区字段不完整或无效，当前内容已保留。');};
export const projectObject=value=>{if(!value||typeof value!=='object'||Array.isArray(value))fail();return value;};
export const projectArray=value=>{if(!Array.isArray(value))fail();return value;};
export const projectText=value=>{if(typeof value!=='string')fail();return value;};
export function validateDemand(draft){projectObject(draft);projectText(draft.problem);for(const key of ['goals','contexts','existing_conditions','constraints','open_questions'])for(const item of projectArray(draft[key]))projectText(typeof item==='string'?item:item?.text);return draft;}
export function validateStateFields(state,template){
 projectObject(state);assertSettledProject(state);
 for(const [key,value]of Object.entries(template)){
  if(!Object.hasOwn(state,key))fail();const candidate=state[key];
  if(value===null){continue;}
  else if(Array.isArray(value))projectArray(candidate);
  else if(typeof value==='object')projectObject(candidate);
  else if(typeof candidate!==typeof value)fail();
 }
 validateDemand(state.demand);return state;
}
export function validatePatentRecord(record,{smart=false}={}){
 projectObject(record);validateDemand(record.demand_snapshot);projectText(record.ranking_query??'');
 const rows=projectArray(record.records);projectObject(record.fulltexts_loaded);
 for(const row of rows){projectText(row.publication_number);projectText(row.title);projectArray(row.applicants);projectArray(row.ipc);projectText(row.abstract);if(smart)projectArray(row.origins);}
 for(const text of Object.values(record.fulltexts_loaded)){
  projectObject(text);projectText(text.publication_number);projectArray(text.missing_sections);projectArray(text.warnings);
  for(const section of ['claims','description'])for(const part of projectArray(text[section])){projectText(part.id);projectText(part.text);}
 }
 if(smart){for(const route of projectArray(record.routes)){projectText(route.query);projectArray(route.errors);if(route.search_state?.record)validatePatentRecord(route.search_state.record);}for(const field of ['score_batches','errors','partial_reasons','query_snapshot'])projectArray(record[field]);}
 else{const pages=projectArray(record.received_pages);if(!pages.length||!pages.some(page=>page.page===record.current_page))fail();for(const page of pages){projectText(page.retrieved_at);projectArray(page.records);}projectArray(record.warnings);projectObject(record.query_snapshot);}
 return record;
}
