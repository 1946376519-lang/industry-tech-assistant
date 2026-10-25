/** Read-only overview of captured controller snapshots; no requests or model calls. */
import {createTechnicalState,currentAnalyses,technicalStale,routesStale} from './technical-workspace-state.mjs';

const rows=value=>Array.isArray(value)?value:[];
const text=value=>typeof value==='string'?value:'';
const stale=(result,state)=>{
  try{return technicalStale(result,state).stale;}catch{return true;}
};
const currentRoutes=(result,state)=>{
  if(!result||!Array.isArray(result.routes))return false;
  try{return !routesStale(result,state).stale;}catch{return false;}
};

export function deriveWorkbenchSummary({projectName='',draft,retrieval,patents,patentSmart,technical}={}){
  const state={...createTechnicalState(),...technical};
  for(const key of ['conditions','source_versions','analyses'])state[key]=rows(state[key]);
  const paperCount=rows(retrieval?.state?.record?.papers).length;
  const publications=new Set([...rows(patents?.state?.record?.records),...rows(patentSmart?.state?.record?.records)]
    .map(row=>text(row?.publication_number)).filter(id=>id.trim()));
  const patentCount=publications.size,materialCount=paperCount+patentCount;
  let adopted=[];
  try{adopted=currentAnalyses(state);}catch{/* Incomplete snapshots cannot establish current reading evidence. */}
  const pendingCount=state.analyses.filter(entry=>entry.status==='pending'&&!stale(entry.result,state)).length;
  // Expired versions include pending, adopted and archived history; they are not all outstanding work.
  const staleCount=state.analyses.filter(entry=>stale(entry.result,state)).length;
  const activeStale=state.analyses.some(entry=>entry.status!=='archived'&&stale(entry.result,state));
  const routesCurrent=currentRoutes(state.adopted_routes,state);
  const routeCount=routesCurrent?state.adopted_routes.routes.length:0;
  const briefStatus=!state.brief?'尚未生成':routesCurrent&&currentRoutes(state.brief.routes_result,state)?'已生成':'已过期';
  const problem=text(draft?.problem);
  let nextStep,nextPage;
  if(!problem.trim()){
    nextStep='先定义需要解决的技术问题。';nextPage='demand';
  }else if(pendingCount){
    nextStep='核对当前阅读结果，选择要采用的材料。';nextPage='analysis';
  }else if(activeStale){
    nextStep='部分阅读已过期，请核对材料与共同条件后重新阅读并采用。';nextPage='analysis';
  }else if(!adopted.length){
    const hasMaterial=materialCount>0||state.source||state.source_draft||state.analyses.length>0;
    nextStep=hasMaterial?'核对材料与共同条件，生成技术阅读并人工采用。':'检索与技术问题相关的论文或专利。';
    nextPage=hasMaterial?'analysis':'search';
  }else if(adopted.every(result=>result.relevance?.level==='unrelated')){
    nextStep='当前采用阅读均为不同领域，请补充与需求关联的材料。';nextPage='search';
  }else if(!state.confirmed){
    nextStep='核对并确认共同需求与条件，再继续编排路线。';nextPage='analysis';
  }else if(!routesCurrent){
    nextStep=currentRoutes(state.route_revision,state)?'核对并人工采用当前候选路线稿。':'根据当前采用阅读生成候选技术路线，再核对采用。';
    nextPage='brief';
  }else{
    nextStep=briefStatus==='已生成'?'查看或下载当前技术简报。':briefStatus==='已过期'?'根据当前采用路线重新生成技术简报。':'根据当前采用路线生成技术简报。';
    nextPage='brief';
  }
  return {projectName:text(projectName),problem,materialCount,paperCount,patentCount,readingCount:adopted.length,
    pendingCount,staleCount,routeCount,briefStatus,nextStep,nextPage};
}
