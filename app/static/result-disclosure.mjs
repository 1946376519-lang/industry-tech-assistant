/** View-only, per-search disclosure state. It never fetches or changes records. */
export function createResultDisclosures(){
 let opened=new Map(),generation={};
 const owners=new WeakMap();
 return {
  reset(){opened=new Map();generation={};},
  remember(root){
   // Native toggle is asynchronous; read the live open property before replacing DOM.
   for(const item of root.querySelectorAll('details.result-disclosure')){
    if(owners.get(item)===generation)opened.set(item.dataset.resultKey,item.open);
   }
  },
  wrap(article,{key,identity}){
   const current=generation,details=document.createElement('details'),summary=document.createElement('summary');
   details.className='result-disclosure';details.dataset.resultKey=String(key);
   owners.set(details,current);details.open=opened.get(String(key))===true;
   const label=document.createElement('div');label.className='result-summary-label';
   if(article.firstChild)label.append(article.firstChild);
   const meta=document.createElement('span');meta.className='result-summary-meta';meta.textContent=identity;
   label.append(meta);summary.append(label);
   const body=document.createElement('div');body.className='result-body';
   body.append(...article.childNodes);details.append(summary,body);article.append(details);
   details.addEventListener('toggle',()=>{
    // Late events from replaced cards or a previous search must not reopen new results.
    if(current===generation&&details.isConnected)opened.set(String(key),details.open);
   });
   return article;
  },
 };
}
