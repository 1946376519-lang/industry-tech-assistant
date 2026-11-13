import {PROJECT_MAX_BYTES,encodeProject,decodeProject,restoreProjectTransaction} from './project-state.mjs';
import {createProjectRegistry as createProjectStore} from './project-registry.mjs';
export {createProjectRegistry as createProjectStore} from './project-registry.mjs';

/** Existing controller boundary; registry metadata never enters frozen project packets. */
export function initProjectPersistence({controllers,isBusy,onRestored=()=>{},onRestoring=()=>{},host=document.querySelector('main'),store=createProjectStore(),delay=700}){
 if(!document.getElementById('project-styles')){const css=document.createElement('link');css.id='project-styles';css.rel='stylesheet';css.href=new URL('./project.css',import.meta.url).href;document.head.append(css);}
 const element=(tag,id,text)=>{const e=document.createElement(tag);if(id)e.id=id;if(text)e.textContent=text;return e;};
 const root=element('section','project-toolbar');root.className='panel';root.setAttribute('aria-label','项目保存与恢复');
 const title=element('h2',null,'我的本机项目');
 const description=element('p',null,'项目只保存在此浏览器；导入默认另存为新项目。导出 JSON 可在其他电脑恢复，保存、切换和恢复不调用模型。');description.className='help';
 const name=element('input','project-name');name.value='未命名项目';name.maxLength=200;name.setAttribute('aria-label','项目名称');
 const notes=element('textarea','project-notes');notes.rows=2;notes.maxLength=20000;notes.setAttribute('aria-label','项目备注');notes.placeholder='项目人工备注';
 const selector=element('select','project-select');selector.setAttribute('aria-label','选择本机项目');
 const status=element('p','project-status','正在检查本地保存项目……');status.className='status';status.setAttribute('role','status');
 const actions=element('div');actions.className='actions';
 const buttons=[];function button(id,text,handler){const b=element('button',id,text);b.type='button';b.className='secondary';b.addEventListener('click',handler);actions.append(b);buttons.push(b);return b;}
 const report=(text,error=false)=>{status.textContent=text;status.className=`status ${error?'error':'success'}`;};
 const registry=store.registry===true;
 let ready=false,suspended=false,operating=false,locked=false,timer=null,sequence=Promise.resolve(),editRevision=0,autosave=true,lastDigest=null,unrestored=false;
 const metadata={captureProject:()=>({name:name.value,notes:notes.value}),validateProject:s=>{if(!s||typeof s.name!=='string'||s.name.length>200||typeof s.notes!=='string'||s.notes.length>20000)throw Error('项目名称或备注无效。');},restoreProject:s=>{metadata.validateProject(s);name.value=s.name;notes.value=s.notes;}};
 const all={metadata,...controllers};
 function capture(){if(isBusy())throw Error('请等待当前操作结束再保存或导入项目。');return Object.fromEntries(Object.entries(all).map(([key,c])=>[key,c.captureProject()]));}
 // Capture the initial empty controllers now, before any stored project is loaded.
 const blankPacket=encodeProject(capture()).catch(()=>null);
 function lockControls(){for(const e of [...buttons,name,notes,selector])e.disabled=locked||operating||!ready;selector.disabled=selector.disabled||!registry||!selector.options.length;}
 async function refreshList(){if(!registry)return;const catalog=await store.list();selector.replaceChildren();for(const p of catalog.projects){const option=element('option',null,p.name);option.value=p.id;selector.append(option);}selector.value=store.current()?.id||'';lockControls();}
 async function validate(snapshot){if(!snapshot||Object.keys(snapshot).length!==Object.keys(all).length||Object.keys(all).some(k=>!Object.hasOwn(snapshot,k)))throw Error('项目工作区不完整。');for(const [key,c]of Object.entries(all))await c.validateProject(snapshot[key]);}
 async function restore(snapshot,commit=async()=>{}){
  if(isBusy())throw Error('请等待当前操作结束再恢复项目。');suspended=true;
  try{await restoreProjectTransaction(snapshot,all,async()=>{await onRestored();await commit();},onRestoring);}
  catch(error){try{await onRestored();}catch{}throw error;}
  finally{suspended=false;}
 }
 function enqueue(work){sequence=sequence.catch(()=>{}).then(work);return sequence;}
 async function saveCurrent(){
  if(isBusy())throw Error('请等待当前操作结束再保存或导入项目。');
  if(unrestored)throw Error('尚未恢复原存档，不能直接覆盖；请另存当前副本或主动恢复本地项目。');
  const revision=editRevision,snapshot=capture(),packet=await encodeProject(snapshot);
  if(editRevision!==revision||isBusy())throw Error('保存期间输入已变化，请稍后重试；当前修改已保留。');
  if(packet.integrity.digest!==lastDigest){await store.save(packet,snapshot.metadata.name);lastDigest=packet.integrity.digest;}
  else if(registry&&store.current()){const expected=store.current(),entry=await store.read(expected.id);if(entry.revision!==expected.revision)throw Error('此项目已在其他标签页更新；请另存当前副本或恢复本地项目，未覆盖存档。');}
  if(editRevision!==revision||isBusy())throw Error('操作期间输入已变化，请稍后重试；当前修改已保留。');
  autosave=true;await refreshList();if(editRevision!==revision||isBusy())throw Error('操作期间输入已变化，请稍后重试；当前修改已保留。');return packet;
 }
 async function persist(explicit=false){
  if(!ready||suspended||operating||isBusy()||!autosave&&!explicit)return false;
  try{const packet=await saveCurrent();report(`项目已保存到此浏览器 · ${new Date(packet.saved_at).toLocaleTimeString()}`);return true;}
  catch(error){autosave=false;report(`${error.message} 当前项目已保留，可导出项目 JSON。`,true);return false;}
 }
 function schedule(){if(suspended)return;editRevision++;clearTimeout(timer);if(!ready||!autosave)return;timer=setTimeout(()=>{if(!isBusy()&&!operating)enqueue(()=>persist());},delay);}
 async function operation(work){
  clearTimeout(timer);if(isBusy()||locked){report('请等待当前操作结束再切换、恢复或导入项目。',true);return;}
  operating=true;lockControls();
  try{await work();}
  catch(error){autosave=false;report(`${error.message} 当前项目已保留，可导出项目 JSON。`,true);try{await refreshList();}catch{}}
  finally{operating=false;lockControls();}
 }
 async function adoptSnapshot(snapshot,{entry=null,copy=false,saveBefore=true,expectedRevision=editRevision}={}){
  const revision=expectedRevision;
  await validate(snapshot);
  if(editRevision!==revision||isBusy())throw Error('操作期间输入已变化，请重试；当前修改已保留。');
  if(saveBefore)await saveCurrent();
  const packet=await encodeProject(snapshot);
  if(editRevision!==revision||isBusy())throw Error('操作期间输入已变化，请重试；当前修改已保留。');
  await restore(snapshot,async()=>{if(registry){if(entry)await store.activate(entry.id,entry.revision);else await store.create(packet,snapshot.metadata.name);}});
  lastDigest=registry?packet.integrity.digest:null;autosave=true;unrestored=false;await refreshList();
  if(!registry)schedule();
  report(copy?'已另存当前副本，原项目保留。':'项目已恢复，未发起模型或检索请求。');
 }
 if(registry){
  button('project-new','新建空白项目',()=>enqueue(()=>operation(async()=>{const packet=await blankPacket;if(!packet)throw Error('无法取得初始空白项目，请重新打开页面后重试。');await adoptSnapshot(await decodeProject(JSON.stringify(packet)));})));
  button('project-copy','另存当前副本',()=>enqueue(()=>operation(async()=>{const revision=editRevision;const snapshot=await decodeProject(JSON.stringify(await encodeProject(capture())));snapshot.metadata.name=(snapshot.metadata.name||'未命名项目').slice(0,190)+' · 副本';await adoptSnapshot(snapshot,{copy:true,saveBefore:false,expectedRevision:revision});})));
  selector.addEventListener('change',()=>{const id=selector.value;enqueue(()=>operation(async()=>{if(id===store.current()?.id)return;const entry=await store.read(id);await adoptSnapshot(await decodeProject(JSON.stringify(entry.packet)),{entry});}));});
 }
 button('project-save','保存项目',()=>{clearTimeout(timer);enqueue(()=>persist(true));});
 button('project-restore','恢复本地项目',()=>enqueue(()=>operation(async()=>{
  if(registry){const current=store.current();if(!current)throw Error('此浏览器尚无已保存项目。');const entry=await store.read(current.id);await adoptSnapshot(await decodeProject(JSON.stringify(entry.packet)),{entry,saveBefore:false});}
  else{const packet=await store.load();if(!packet)throw Error('此浏览器尚无已保存项目。');await restore(await decodeProject(JSON.stringify(packet)));autosave=true;report('本地项目已恢复，未发起模型或检索请求。');}
 })));
 button('project-export','导出项目 JSON',()=>enqueue(async()=>{try{const packet=await encodeProject(capture()),url=URL.createObjectURL(new Blob([JSON.stringify(packet)],{type:'application/json;charset=utf-8'}));const link=element('a');link.href=url;link.download=`industry-project-${new Date().toISOString().replace(/[:.]/g,'-')}.json`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);report('项目 JSON 已导出，请妥善保存。');}catch(error){report(`${error.message} 当前项目已保留。`,true);}}));
 const file=element('input','project-file');file.type='file';file.accept='.json,application/json';file.hidden=true;
 button('project-import','导入项目 JSON',()=>file.click());
 file.addEventListener('change',()=>{const chosen=file.files?.[0];if(!chosen)return;if(isBusy()||locked){file.value='';report('请等待当前操作结束再导入项目。',true);return;}enqueue(()=>operation(async()=>{try{if(chosen.size>PROJECT_MAX_BYTES)throw Error('项目文件超过 25 MB 上限。');const decoded=await decodeProject(await chosen.text());await adoptSnapshot(decoded);}finally{file.value='';}}));});
 if(registry)root.append(title,description,selector,name,notes,actions,file,status);else root.append(title,description,name,notes,actions,file,status);host.prepend(root);lockControls();
 for(const event of ['input','change','click'])document.addEventListener(event,event=>{if(root.contains(event.target)&&![name,notes].includes(event.target))return;schedule();});
 const initialRevision=editRevision;
 const initialized=enqueue(async()=>{try{const packet=await store.load();unrestored=Boolean(packet);if(packet){const decoded=await decodeProject(JSON.stringify(packet));if(editRevision===initialRevision){await restore(decoded);unrestored=false;lastDigest=packet.integrity?.digest||null;report('本地项目已恢复，未发起模型或检索请求。');}else{autosave=false;report('发现已保存项目。当前输入已保留，请主动恢复本地项目，或另存当前副本。',true);}}else report('此浏览器尚无项目，完成操作后将自动保存。');await refreshList();}
  catch(error){autosave=false;report(`${error.message} 当前项目已保留，可导入或导出 JSON。`,true);}finally{ready=true;lockControls();if(autosave&&editRevision!==initialRevision)schedule();}});
 return {ready:initialized,schedule,flush:()=>enqueue(()=>persist(true)),setLocked(value){locked=Boolean(value);lockControls();},captureProject:capture,restoreProject:restore};
}
