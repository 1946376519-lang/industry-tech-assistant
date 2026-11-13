/** Browser-local catalog. Evidence packets remain industry-tech-project/1.0. */
const CATALOG='project-registry',PREFIX='project:',BACKUP='legacy-current-backup';
const storageError=()=>Error('浏览器本地存储失败或空间不足，请导出项目 JSON 保留当前工作。');
const conflict=()=>Object.assign(Error('此项目已在其他标签页更新，未覆盖存档；请导出 JSON 或另存当前副本，或恢复本地项目读取最新版本。'),{code:'project_conflict'});
const title=value=>typeof value==='string'&&value.trim()?value.slice(0,200):'未命名项目';
const savedAt=packet=>typeof packet?.saved_at==='string'?packet.saved_at:new Date().toISOString();
const summary=entry=>({id:entry.id,name:entry.name,saved_at:entry.saved_at,revision:entry.revision});
function checkedCatalog(value){
 if(!value||value.schema_version!=='local-project-registry/1.0'||!Array.isArray(value.projects)||value.projects.length>100||new Set(value.projects.map(p=>p.id)).size!==value.projects.length||value.projects.some(p=>typeof p.id!=='string'||typeof p.name!=='string'||!Number.isSafeInteger(p.revision)||p.revision<1)||value.active_id!==null&&!value.projects.some(p=>p.id===value.active_id))throw Error('本地项目目录无效；原存档已保留，请导出当前工作。');
 return value;
}

export function createProjectRegistry(indexedDB=globalThis.indexedDB){
 let database,cursor=null;
 async function open(){
  if(database)return database;if(!indexedDB)throw Error('浏览器未提供本地项目存储。');
  database=await new Promise((resolve,reject)=>{const request=indexedDB.open('industry-tech-projects',1);
   request.onupgradeneeded=()=>{if(!request.result.objectStoreNames.contains('projects'))request.result.createObjectStore('projects');};
   request.onsuccess=()=>{const db=request.result;db.onversionchange=()=>{db.close();database=null;};resolve(db);};
   request.onerror=()=>reject(storageError());request.onblocked=()=>reject(Error('本地项目存储被其他页面占用。'));
  });return database;
 }
 async function run(operation){
  const db=await open();return new Promise((resolve,reject)=>{
   const tx=db.transaction('projects','readwrite'),store=tx.objectStore('projects');let output,failure;
   const abort=error=>{failure=error;try{tx.abort();}catch{reject(error);}};
   const perform=fn=>{try{fn();}catch(error){abort(error);}};
   const get=(key,fn)=>{const request=store.get(key);request.onsuccess=()=>perform(()=>fn(request.result));};
   const apply=catalog=>perform(()=>operation({store,catalog:checkedCatalog(catalog),get,done:value=>{output=value;},abort}));
   tx.oncomplete=()=>resolve(output);tx.onabort=tx.onerror=()=>reject(failure||storageError());
   get(CATALOG,existing=>{
    if(existing){apply(existing);return;}
    const catalog={schema_version:'local-project-registry/1.0',active_id:null,projects:[]};
    get('current',legacy=>{
     if(legacy===undefined){store.put(catalog,CATALOG);apply(catalog);return;}
     // Migration is atomic; the historical key and first backup are never overwritten or removed.
     get(BACKUP,backup=>{
      const entry={id:crypto.randomUUID(),name:'恢复的旧项目',revision:1,saved_at:savedAt(legacy),packet:legacy};
      if(backup===undefined)store.put(legacy,BACKUP);
      catalog.active_id=entry.id;catalog.projects.push(summary(entry));store.put(entry,PREFIX+entry.id);store.put(catalog,CATALOG);apply(catalog);
     });
    });
   });
  });
 }
 const entryFor=(ctx,id,callback)=>ctx.get(PREFIX+id,entry=>{
  const meta=ctx.catalog.projects.find(p=>p.id===id);
  if(!meta||!entry||entry.id!==id||entry.revision!==meta.revision)throw Error('本地项目记录无效，当前项目已保留。');callback(entry);
 });
 async function create(packet,name='未命名项目'){
  const entry=await run(ctx=>{
   if(ctx.catalog.projects.length>=100)throw Error('此浏览器最多保留100个项目；请先导出备份。');
   const value={id:crypto.randomUUID(),name:title(name),revision:1,saved_at:savedAt(packet),packet};
   ctx.catalog.projects.push(summary(value));ctx.catalog.active_id=value.id;ctx.store.put(value,PREFIX+value.id);ctx.store.put(ctx.catalog,CATALOG);ctx.done(value);
  });cursor={id:entry.id,revision:entry.revision};return summary(entry);
 }
 return {
  registry:true,
  current:()=>cursor?{...cursor}:null,
  list:()=>run(ctx=>ctx.done(ctx.catalog)),
  read:id=>run(ctx=>entryFor(ctx,id,ctx.done)),
  async load(){const entry=await run(ctx=>ctx.catalog.active_id?entryFor(ctx,ctx.catalog.active_id,ctx.done):ctx.done(null));cursor=entry?{id:entry.id,revision:entry.revision}:null;return entry?.packet;},
  create,
  async activate(id,revision){const entry=await run(ctx=>entryFor(ctx,id,entry=>{if(entry.revision!==revision)throw conflict();ctx.catalog.active_id=id;ctx.store.put(ctx.catalog,CATALOG);ctx.done(entry);}));cursor={id:entry.id,revision:entry.revision};return summary(entry);},
  async save(packet,name='未命名项目'){
   const expected=cursor?{...cursor}:null;if(!expected)return create(packet,name);
   const entry=await run(ctx=>entryFor(ctx,expected.id,previous=>{
    if(previous.revision!==expected.revision)throw conflict();
    const value={id:previous.id,name:title(name),revision:previous.revision+1,saved_at:savedAt(packet),packet};
    ctx.store.put(value,PREFIX+value.id);ctx.catalog.projects=ctx.catalog.projects.map(p=>p.id===value.id?summary(value):p);ctx.store.put(ctx.catalog,CATALOG);ctx.done(value);
   }));cursor={id:entry.id,revision:entry.revision};return summary(entry);
  }
 };
}
