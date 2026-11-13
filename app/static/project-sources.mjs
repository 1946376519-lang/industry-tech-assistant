export function patentTechnicalSource(row,fulltext){
 return {kind:'patent',source_id:row.publication_number,title:row.title,origin_url:fulltext.source_url,
  provider:fulltext.provider,retrieved_at:fulltext.retrieved_at,
  coverage:fulltext.status==='available'&&fulltext.claims.length&&fulltext.description.length&&!fulltext.missing_sections.length?'full_text':'excerpt',
  paragraphs:[...fulltext.claims.map(part=>({id:`cl:${part.id}`,text:part.text})),...fulltext.description.map(part=>({id:`p:${part.id}`,text:part.text}))]};
}
export function appendTechnicalSourceButton(host,getSource,isLocked){
 const button=document.createElement('button');button.type='button';button.className='secondary';button.dataset.technicalSource='patent';button.textContent='加入联合分析（已读取正文）';
 button.addEventListener('click',()=>{if(!isLocked())document.dispatchEvent(new CustomEvent('technical-source-selected',{detail:getSource()}));});host.append(button);
}
