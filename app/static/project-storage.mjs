import {PROJECT_MAX_BYTES,encodeProject,decodeProject,restoreProjectTransaction} from './project-state.mjs';

/** IndexedDB holds the whole packet atomically; localStorage size limits are avoided. */
export function createProjectStore(indexedDB=globalThis.indexedDB){
 let database;
 async function open(){if(database)return database;if(!indexedDB)throw Error('浏览器未提供本地项目存储。');database=await new Promise((resolve,reject)=>{
  const request=indexedDB.open('industry-tech-projects',1);request.onupgradeneeded=()=>{if(!request.result.objectStoreNames.contains('projects'))request.result.createObjectStore('projects');};
  request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(Error('无法打开浏览器本地项目存储。'));request.onblocked=()=>reject(Error('本地项目存储被其他页面占用。'));
 });return database;}
 async function transaction(mode,operation){const db=await open();return new Promise((resolve,reject)=>{
  const tx=db.transaction('projects',mode),request=operation(tx.objectStore('projects'));let result;
  request.onsuccess=()=>{result=request.result;};tx.oncomplete=()=>resolve(result);tx.onabort=tx.onerror=()=>reject(Error('浏览器本地存储失败或空间不足，请导出项目 JSON 保留当前工作。'));
 });}
 return {load:()=>transaction('readonly',store=>store.get('current')),save:packet=>transaction('readwrite',store=>store.put(packet,'current'))};
}

export function initProjectPersistence({controllers,isBusy,onRestored=()=>{},onRestoring=()=>{},host=document.querySelector('main'),store=createProjectStore(),delay=700}){
 if(!document.getElementById('project-styles')){const stylesheet=document.createElement('link');stylesheet.id='project-styles';stylesheet.rel='stylesheet';stylesheet.href=new URL('./project.css',import.meta.url).href;document.head.append(stylesheet);}
 const root=document.createElement('section');root.id='project-toolbar';root.className='panel';root.setAttribute('aria-label','项目保存与恢复');
 const title=document.createElement('h2');title.textContent='项目保存与恢复';
 const description=document.createElement('p');description.className='help';description.textContent='自动保存已完成的需求、来源正文、分析、路线、简报和备注。恢复项目不会调用模型；项目 JSON 可跨浏览器导入。';
 const name=document.createElement('input');name.id='project-name';name.value='未命名项目';name.maxLength=200;name.setAttribute('aria-label','项目名称');
 const notes=document.createElement('textarea');notes.id='project-notes';notes.rows=2;notes.maxLength=20000;notes.setAttribute('aria-label','项目备注');notes.placeholder='项目人工备注';
 const status=document.createElement('p');status.id='project-status';status.className='status';status.setAttribute('role','status');status.textContent='正在检查本地保存项目……';
 const actions=document.createElement('div');actions.className='actions';
 function button(id,text,handler){const element=document.createElement('button');element.type='button';element.id=id;element.textContent=text;element.className='secondary';element.addEventListener('click',handler);actions.append(element);return element;}
 const report=(text,error=false)=>{status.textContent=text;status.className=`status ${error?'error':'success'}`;};
 let ready=false,suspended=false,timer=null,sequence=Promise.resolve(),editRevision=0,autosave=true;
 const metadata={captureProject:()=>({name:name.value,notes:notes.value}),validateProject:snapshot=>{if(!snapshot||typeof snapshot.name!=='string'||snapshot.name.length>200||typeof snapshot.notes!=='string'||snapshot.notes.length>20000)throw Error('项目名称或备注无效。');},restoreProject:snapshot=>{metadata.validateProject(snapshot);name.value=snapshot.name;notes.value=snapshot.notes;}};
 const all={metadata,...controllers};
 function capture(){if(isBusy())throw Error('请等待当前操作结束再保存或导入项目。');return Object.fromEntries(Object.entries(all).map(([key,controller])=>[key,controller.captureProject()]));}
 async function restore(snapshot){if(isBusy())throw Error('请等待当前操作结束再恢复项目。');suspended=true;try{await restoreProjectTransaction(snapshot,all,onRestored,onRestoring);}finally{suspended=false;}}
 function enqueue(callback){sequence=sequence.catch(()=>{}).then(callback);return sequence;}
 async function persist(explicit=false){
  if(!ready||suspended||isBusy()||(!autosave&&!explicit))return;
  const revision=editRevision;try{const packet=await encodeProject(capture());await store.save(packet);autosave=true;report(`项目已保存到此浏览器 · ${new Date(packet.saved_at).toLocaleTimeString()}`);}
  catch(error){autosave=false;report(`${error.message} 当前项目已保留，可导出项目 JSON。`,true);}finally{if(editRevision!==revision)schedule();}
 }
 function schedule(){if(suspended)return;editRevision++;clearTimeout(timer);if(!ready||!autosave)return;timer=setTimeout(()=>{if(!isBusy())enqueue(()=>persist());},delay);}
 const save=button('project-save','保存项目',()=>{clearTimeout(timer);enqueue(()=>persist(true));});
 const load=button('project-restore','恢复本地项目',()=>enqueue(async()=>{if(isBusy()){report('请等待当前操作结束再恢复项目。',true);return;}try{const packet=await store.load();if(!packet)throw Error('此浏览器尚无已保存项目。');await restore(await decodeProject(JSON.stringify(packet)));autosave=true;report('本地项目已恢复，未发起模型或检索请求。');}catch(error){report(`${error.message} 当前项目已保留。`,true);}}));
 const download=button('project-export','导出项目 JSON',()=>enqueue(async()=>{try{const packet=await encodeProject(capture()),url=URL.createObjectURL(new Blob([JSON.stringify(packet)],{type:'application/json;charset=utf-8'}));const link=document.createElement('a');link.href=url;link.download=`industry-project-${new Date().toISOString().replace(/[:.]/g,'-')}.json`;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);report('项目 JSON 已导出，请妥善保存。');}catch(error){report(`${error.message} 当前项目已保留。`,true);}}));
 const file=document.createElement('input');file.type='file';file.id='project-file';file.accept='.json,application/json';file.hidden=true;
 const importButton=button('project-import','导入项目 JSON',()=>file.click());
 file.addEventListener('change',()=>{const chosen=file.files?.[0];if(!chosen)return;clearTimeout(timer);enqueue(async()=>{try{if(chosen.size>PROJECT_MAX_BYTES)throw Error('项目文件超过 25 MB 上限。');if(isBusy())throw Error('请等待当前操作结束再导入。');const decoded=await decodeProject(await chosen.text());await restore(decoded);autosave=true;report('项目已恢复，未发起模型或检索请求。');schedule();}catch(error){report(`${error.message} 当前项目已保留。`,true);}finally{file.value='';}});});
 root.append(title,description,name,notes,actions,file,status);host.prepend(root);
 for(const event of ['input','change','click'])document.addEventListener(event,event=>{if(root.contains(event.target)&&![name,notes].includes(event.target))return;schedule();});
 const initialRevision=editRevision;
 const initialized=enqueue(async()=>{try{const packet=await store.load();if(packet){const decoded=await decodeProject(JSON.stringify(packet));if(editRevision===initialRevision){await restore(decoded);report('本地项目已恢复，未发起模型或检索请求。');}else{autosave=false;report('发现已保存项目。当前输入已保留，请主动恢复本地项目，或点击保存覆盖。',true);}}else report('此浏览器尚无项目，完成操作后将自动保存。');}
  catch(error){autosave=false;report(`${error.message} 当前项目已保留，可导入或导出 JSON。`,true);}finally{ready=true;if(autosave&&editRevision!==initialRevision)schedule();}});
 return {ready:initialized,schedule,flush:()=>enqueue(()=>persist(true)),setLocked(value){for(const el of [save,load,download,importButton,name,notes])el.disabled=value;},captureProject:capture,restoreProject:restore};
}
