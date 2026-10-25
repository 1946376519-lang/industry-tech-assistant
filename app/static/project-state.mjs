/** Local project interchange. Data only: no executable values, settings or network work. */
export const PROJECT_SCHEMA = 'industry-tech-project/1.0';
export const PROJECT_MAX_BYTES = 25 * 1024 * 1024;
const MAX_NODES=250000, MAX_STRING=2000000, MAX_DEPTH=128;
const forbidden=new Set(['__proto__','prototype','constructor']);
const credentials=/^(?:api_?key|authorization|password|secret|access_?token|refresh_?token|configured|config)$/i;
const encoder=new TextEncoder();
const fail=message=>{throw Error(message);};
const plain=value=>value&&typeof value==='object'&&(Object.getPrototypeOf(value)===Object.prototype||Object.getPrototypeOf(value)===null);
const exact=(value,keys)=>plain(value)&&Object.keys(value).length===keys.length&&keys.every(key=>Object.hasOwn(value,key));
function field(key){if(forbidden.has(key))fail('项目包含不允许的字段。');if(credentials.test(key))fail('项目不能包含模型配置或凭据。');}
function scalar(value){
 if(value===null||typeof value==='boolean')return true;
 if(typeof value==='string'){if(value.length>MAX_STRING)fail('项目文字超过上限。');return true;}
 if(typeof value==='number'){if(!Number.isFinite(value))fail('项目数值无效。');return true;}return false;
}
export function assertSettledProject(root){
 const seen=new Set(),stack=[[root,0]];
 while(stack.length){const [value,depth]=stack.pop();if(value===undefined||scalar(value))continue;
  if(!value||typeof value!=='object'||(!Array.isArray(value)&&!plain(value)))fail('项目只支持普通对象、数组和文字数值。');
  if(depth>MAX_DEPTH)fail('项目层级超过上限。');if(seen.has(value))continue;seen.add(value);if(seen.size>MAX_NODES)fail('项目对象数量超过上限。');
  if(Object.getOwnPropertySymbols(value).length)fail('项目含有不支持的字段。');
  for(const [key,descriptor]of Object.entries(Object.getOwnPropertyDescriptors(value))){if(key==='length'&&Array.isArray(value))continue;field(key);
   if(!Object.hasOwn(descriptor,'value')||!descriptor.enumerable)fail('项目含有不支持的对象字段。');
   if(['pending','fulltext_pending','evidence_pending','active_request'].includes(key)&&descriptor.value!==null&&descriptor.value!==undefined)fail('进行中的请求不能保存或恢复，请等待操作结束。');
   stack.push([descriptor.value,depth+1]);
  }
 }
}
async function digest(graph){const bytes=encoder.encode(JSON.stringify(graph));if(bytes.length>PROJECT_MAX_BYTES)fail('项目文件超过 25 MB 上限。');return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),n=>n.toString(16).padStart(2,'0')).join('');}
export async function encodeProject(root){
 assertSettledProject(root);const nodes=[],seen=new Map(),queue=[];
 function reference(value){if(value===undefined)return {$undefined:true};if(scalar(value))return value;
  if(seen.has(value))return {$ref:seen.get(value)};const id=nodes.length;seen.set(value,id);nodes.push(null);queue.push(value);return {$ref:id};}
 const rootRef=reference(root);
 for(let id=0;id<queue.length;id++){const value=queue[id];nodes[id]={kind:Array.isArray(value)?'array':'object',frozen:Object.isFrozen(value),entries:Object.entries(value).map(([key,item])=>[key,reference(item)])};}
 const graph={root:rootRef,nodes};return {schema_version:PROJECT_SCHEMA,saved_at:new Date().toISOString(),integrity:{algorithm:'SHA-256',digest:await digest(graph)},graph};
}
export async function decodeProject(text){
 if(typeof text!=='string'||encoder.encode(text).length>PROJECT_MAX_BYTES)fail('项目文件超过 25 MB 上限。');
 let packet;try{packet=JSON.parse(text);}catch{fail('项目文件不是有效 JSON。');}
 if(!exact(packet,['schema_version','saved_at','integrity','graph'])||packet.schema_version!==PROJECT_SCHEMA||typeof packet.saved_at!=='string'||Number.isNaN(Date.parse(packet.saved_at)))fail('项目文件版本或格式无效。');
 if(!exact(packet.integrity,['algorithm','digest'])||packet.integrity.algorithm!=='SHA-256'||!(/^[a-f0-9]{64}$/).test(packet.integrity.digest)||packet.integrity.digest!==await digest(packet.graph))fail('项目完整性校验失败，当前内容已保留。');
 const graph=packet.graph;if(!exact(graph,['root','nodes'])||!Array.isArray(graph.nodes)||graph.nodes.length>MAX_NODES)fail('项目对象图无效。');
 const values=graph.nodes.map(item=>{if(!exact(item,['kind','frozen','entries'])||!['array','object'].includes(item.kind)||typeof item.frozen!=='boolean'||!Array.isArray(item.entries))fail('项目对象格式无效。');return item.kind==='array'?[]:{};});
 function read(value){if(scalar(value))return value;if(exact(value,['$undefined'])&&value.$undefined===true)return undefined;
  if(exact(value,['$ref'])&&Number.isSafeInteger(value.$ref)&&value.$ref>=0&&value.$ref<values.length)return values[value.$ref];fail('项目引用无效。');}
 for(let id=0;id<values.length;id++){const item=graph.nodes[id],target=values[id],keys=new Set();
  for(const pair of item.entries){if(!Array.isArray(pair)||pair.length!==2||typeof pair[0]!=='string')fail('项目字段无效。');const [key,value]=pair;field(key);if(keys.has(key))fail('项目含有重复字段。');keys.add(key);
   if(item.kind==='array'&&(!/^(0|[1-9]\d*)$/.test(key)||Number(key)!==keys.size-1))fail('项目数组无效。');
   Object.defineProperty(target,key,{value:read(value),writable:true,configurable:true,enumerable:true});
  }
 }
 const root=read(graph.root);assertSettledProject(root);
 // Reject cycles so downstream snapshot comparisons remain safe JSON operations.
 const visiting=new Set(),done=new Set();function acyclic(value,depth=0){if(!value||typeof value!=='object')return;if(depth>MAX_DEPTH||visiting.has(value))fail('项目层级或循环引用无效。');if(done.has(value))return;visiting.add(value);for(const item of Object.values(value))acyclic(item,depth+1);visiting.delete(value);done.add(value);}acyclic(root);
 if(done.size!==values.length)fail('项目包含未引用的数据。');
 for(let id=0;id<values.length;id++)if(graph.nodes[id].frozen)Object.freeze(values[id]);return root;
}
export async function restoreProjectTransaction(snapshot,controllers,onRestored=()=>{},onRestoring=()=>{}){
 if(!plain(snapshot)||Object.keys(snapshot).length!==Object.keys(controllers).length||Object.keys(controllers).some(key=>!Object.hasOwn(snapshot,key)))fail('项目工作区不完整，当前内容已保留。');
 assertSettledProject(snapshot);
 const previous=Object.fromEntries(Object.entries(controllers).map(([key,controller])=>[key,controller.captureProject()]));
 let mutating=false;onRestoring(true);
 try{for(const [key,controller]of Object.entries(controllers))await controller.validateProject(snapshot[key]);mutating=true;
  for(const [key,controller]of Object.entries(controllers))await controller.restoreProject(snapshot[key]);await onRestored();}
 catch(error){if(mutating)for(const [key,controller]of Object.entries(controllers))await controller.restoreProject(previous[key]);throw error;}
 finally{onRestoring(false);}
}
