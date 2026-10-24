import {briefReadiness,briefIsStale,buildBriefExport,renderBriefHTML} from './industry-brief.mjs';

const node=(tag,text,className)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(className)el.className=className;return el;};
export function createIndustryBriefPanel({brief,routeState,context,locked,error,onBuild,onDownloadHTML,onDownloadJSON,onPrint}){
 const panel=node('section',undefined,'industry-brief-content'),ready=briefReadiness(routeState,context);
 panel.append(node('h4','产业技术简报'),node('p','将已采用的路线整理为可回看原文的简报工作稿。本次整理不调用模型，不新增技术判断。','help'));
 if(!ready.available)panel.append(node('p',ready.reason,'help'));
 const actions=node('div',undefined,'patent-card-actions');
 function action(label,callback,blocked){const b=node('button',label,'secondary');b.type='button';b.dataset.briefControl='true';b.dataset.briefBlocked=String(blocked);b.disabled=locked||blocked;b.addEventListener('click',callback);actions.append(b);}
 action('整理产业技术简报',onBuild,!ready.available);
 const noExport=!brief;
 action('下载简报HTML',onDownloadHTML,noExport);action('下载简报JSON',onDownloadJSON,noExport);action('打印/另存PDF',onPrint,noExport);
 panel.append(actions);
 if(error)panel.append(node('p',error,'status error brief-error'));
 if(brief){
  const stale=briefIsStale(brief,routeState,context);
  panel.append(node('p',`整理时间：${brief.document.created_at} · 本次新增模型调用0次`,'help'));
  if(stale.stale)panel.append(node('p',`需重新整理：${stale.stale_reasons.join('；')} 下载仍保留原简报快照并标记过期。`,'patent-warning brief-stale'));
  try{
   const html=renderBriefHTML(buildBriefExport(brief,routeState,context,new Date().toISOString()));
   const frame=node('iframe');frame.id='industry-brief-preview';frame.title='产业技术简报预览';
   // Scripts and external resources are blocked; same-origin + modals permits parent-driven print.
   frame.setAttribute('sandbox','allow-same-origin allow-modals');
   // srcdoc resolves relative links against the parent URL. Keep reference jumps inside the document.
   frame.addEventListener('load',()=>frame.contentDocument?.addEventListener('click',event=>{
    const link=event.target.closest?.('a[href^="#ref-"]');if(!link)return;
    event.preventDefault();const target=frame.contentDocument.getElementById(link.getAttribute('href').slice(1));
    for(let ancestor=target?.parentElement;ancestor;ancestor=ancestor.parentElement)if(ancestor.tagName==='DETAILS')ancestor.open=true;
    target?.scrollIntoView({block:'start'});
   }));
   frame.srcdoc=html;panel.append(frame);
  }catch(e){panel.append(node('p',e.message,'status error brief-error'));}
 }
 return panel;
}
