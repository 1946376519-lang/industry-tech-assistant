/** Display server-side accounting metadata only. No model call or client-side budget decision. */
export function runtimeStatusText(value){
 if(value?.enabled===false)return '服务未开启共享预算保护，请联系维护者核对；未知费用不按零计。';
 const fields=['budget_microcny','charged_microcny','attempts','inflight','queued'];
 if(value?.enabled!==true||fields.some(k=>!Number.isSafeInteger(value[k])||value[k]<0)||typeof value.halted!=='boolean'||typeof value.day_local!=='string')return '未取得服务费用状态；未将费用记为零。已完成的项目仍可保存与导出。';
 const money=n=>(n/1000000).toFixed(2);
 return `今日共享预算估算 ¥${money(value.charged_microcny)} / ¥${money(value.budget_microcny)} · 已请求${value.attempts}次 · 处理中${value.inflight} · 等待${value.queued}${value.halted?' · 付费调用已暂停':''}。预留与未知用量计入估算，以服务商账单为准。`;
}

export function initRuntimeStatus({host=document.getElementById('service-status'),fetcher=globalThis.fetch}={}){
 if(!host)return {refresh:async()=>{}};
 let active=null;
 const refresh=()=>{
  if(active)return active;
  active=(async()=>{const abort=new AbortController(),timer=setTimeout(()=>abort.abort(),5000);
   try{const response=await fetcher('/api/model-usage',{cache:'no-store',signal:abort.signal});host.textContent=runtimeStatusText(response.ok?await response.json():null);}
   catch{host.textContent=runtimeStatusText(null);}finally{clearTimeout(timer);active=null;}
  })();return active;
 };
 document.getElementById('refresh-service-status')?.addEventListener('click',()=>refresh());
 refresh();return {refresh};
}
