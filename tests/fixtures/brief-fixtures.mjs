import {makeMultiFixture} from './multi-patent-fixtures.mjs';
import * as M from '../../app/static/multi-patent-state.mjs';
import * as R from '../../app/static/candidate-routes-state.mjs';

export async function makeBriefFixture({empty=false}={}){
 const source=await makeMultiFixture(),ids=source.visible_ids;
 let multi=M.selectMultiPatents(M.createMultiPatentState(),ids,source);
 multi=M.confirmMultiBasis(M.chooseMultiBasis(multi,ids[0],source),source);
 multi=await M.buildMultiPatentMatrix(multi,()=>({state:multi,context:source,request_id:'brief-m'}),'brief-m','2026-10-24T01:03:00Z');
 const context={multi_state:multi,multi_context:source};
 let state=await R.beginRoutes(R.confirmRoutes(R.createRoutesState(),context,true),context,'brief-r');
 const payload=R.routesPayload(state),registry=R.routesRegistry(payload);
 const selection={routes:empty?[]:[{route_id:'r0001',title:'候选风冷思路',target_problem:'降低温度',proposal:'考虑外部风冷；需核对安装条件。',
  technical_basis:[{text:'原文提供调查线索。',reference_ids:registry.slice(0,2).map(r=>r.reference_id)}],
  assumptions:['安装空间待确认'],gaps:['连续运行效果未知'],verification_steps:['在相同负载下比较改造前后温度。']}],
  no_route_reason:empty?'现有证据不足，暂不提出技术路线。':null,open_questions:['补充实际负载和安装空间。']};
 const result={schema_version:'candidate-technical-routes/1.0',input_snapshot:payload,reference_registry:registry,model_selection:selection,
  routes:R.expandRouteSelection(selection,payload,registry),no_route_reason:selection.no_route_reason,open_questions:selection.open_questions,
  model:'synthetic-flash',provider_response_model:null,generated_at:'2026-10-24T01:04:00Z',usage:null,usage_status:'unknown',scope_note:R.ROUTES_SCOPE};
 state=await R.acceptRoutes(state,context,'brief-r',result);
 return {pending:state,state:R.adoptRoutes(state,context),context};
}
