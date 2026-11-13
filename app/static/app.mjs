import {createState, setInputText, editCard, buildExport, hasCardContent, applyModelRun} from './card-state.mjs';
import {initRetrieval} from './retrieval.mjs';
import {initPatents} from './patents.mjs';
import {initPatentSmart} from './patent-smart.mjs';
import {initTechnicalWorkspace} from './technical-workspace.mjs';
import {initProjectPersistence} from './project-storage.mjs';
import {validateDemand,projectObject,projectText} from './project-validation.mjs';
import {initRuntimeStatus} from './runtime-status.mjs';
import {initWorkbench} from './workbench.mjs';
import {deriveWorkbenchSummary} from './workbench-summary.mjs';

const $ = id => document.getElementById(id);
let state = createState();
let configured = false;
let busy = false;
let retrieval = null;
let patents = null;
let patentSmart = null;
let technicalWorkspace = null;
let projectPersistence = null;
let workbench = null;
let lastWorkbenchSummary = null;
const runtimeStatus=initRuntimeStatus();
const groups = [
  ['goals', '目标', '希望改善的指标或结果'], ['contexts', '应用场景', '对象、环境和用途'],
  ['existing_conditions', '已有条件', '已有方法、数据或设备'], ['constraints', '限制条件', '成本、资源、时延等要求'],
  ['open_questions', '待确认事项', '需要进一步确认的信息']
];
const example = '我们是一家生产通风设备的企业。设备在室内运行时噪声较高，希望在不更换主机的情况下，将运行噪声降至60分贝以下。已有噪声测试数据，新增材料成本不超过每台200元。';

function status(id, text, type = '') {
  $(id).textContent = text;
  $(id).className = `status ${type}`;
}

function refreshCardStatus() {
  $('card-mode').textContent = state.model_run ? 'AI 整理' : '手动填写';
  $('edit-status').textContent = state.edited_by_user ? '人工填写 / 修改 · 请核对后保存' : '未提供的信息不会自动补成事实。';
  retrieval?.updateDemand(state.current_draft);
  patents?.updateDemand(state.current_draft);
  patentSmart?.updateDemand(state.current_draft);
  technicalWorkspace?.updateDemand(state.current_draft);
  workbench?.refresh();
}

function setBusy(value) {
  const wasBusy=busy;
  busy = value;
  $('card-fields').disabled = busy;
  for (const id of ['input-text', 'example', 'confirm-generate', 'cancel-generate']) $(id).disabled = busy;
  $('generate').disabled = busy || !configured;
  $('generate').setAttribute('aria-busy', String(busy));
  retrieval?.setLocked(busy);
  patents?.setLocked(busy);
  patentSmart?.setLocked(busy);
  technicalWorkspace?.setLocked(busy);
  projectPersistence?.setLocked(busy);
  workbench?.refresh();
  if(wasBusy&&!busy){projectPersistence?.schedule();runtimeStatus.refresh();}
}

async function generate(confirmed = false) {
  if (busy || !configured) return;
  const text = state.input_text;
  if (!text.trim() || Array.from(text).length > 6000) {
    status('generation-status', '请输入非空需求描述，最多 6,000 字符。', 'error');
    return;
  }
  if (hasCardContent(state) && !confirmed) {
    $('replace-confirm').hidden = false;
    return;
  }
  $('replace-confirm').hidden = true;
  setBusy(true);
  status('generation-status', '正在整理需求，通常需要几秒到一分钟……');
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 65000);
  try {
    const response = await fetch('/api/demand-cards', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({text}), signal: controller.signal
    });
    const result = await response.json();
    if (!response.ok) {
      status('generation-status', result.error?.message || '整理失败，原有内容已保留。请稍后再试。', 'error');
      return;
    }
    state = applyModelRun(state, result);
    $('problem').value = state.current_draft.problem;
    renderLists(); refreshCardStatus();
    $('source-details').hidden = false;
    $('source-snapshot').textContent = state.model_run.source_text;
    status('download-status', '');
    status('generation-status', '已整理为需求卡。请核对原文、数字与条件，再修改或下载。', 'success');
  } catch (error) {
    status('generation-status', error.name === 'AbortError' ? '请求超时，原有内容已保留。请稍后再试。' : '无法完成整理，请检查服务连接与网络。原有内容已保留。', 'error');
  } finally {
    clearTimeout(timeout);
    setBusy(false);
  }
}

function renderLists() {
  $('list-fields').replaceChildren();
  for (const [field, label, placeholder] of groups) {
    const section = document.createElement('section');
    section.className = 'list-group';
    section.dataset.field = field;
    const heading = document.createElement('div');
    heading.className = 'list-heading';
    const title = document.createElement('h3'); title.textContent = label;
    const add = document.createElement('button');
    add.type = 'button'; add.className = 'text-button'; add.textContent = '+ 添加'; add.setAttribute('aria-label', `添加${label}`);
    add.addEventListener('click', () => {
      state = editCard(state, {field, action: 'add'}); renderLists(); refreshCardStatus();
      $(`entry-${field}-${state.current_draft[field].length - 1}`).focus();
    });
    heading.append(title, add); section.append(heading);
    if (!state.current_draft[field].length) {
      const empty = document.createElement('p'); empty.className = 'empty-note'; empty.textContent = '未提供'; section.append(empty);
    }
    state.current_draft[field].forEach((item, index) => {
      const row = document.createElement('div'); row.className = 'entry';
      const editing = document.createElement('div'); editing.className = 'entry-edit';
      const input = document.createElement('textarea'); input.rows = 1;
      input.id = `entry-${field}-${index}`;
      input.setAttribute('aria-label', `${label} ${index + 1}`);
      input.placeholder = placeholder; input.value = typeof item === 'string' ? item : item.text;
      const meta = document.createElement('div'); meta.className = 'entry-meta';
      const renderMeta = () => {
        meta.replaceChildren();
        const current = state.current_draft[field][index];
        const originLabel = typeof current === 'string' ? '待确认建议 · 请核对'
          : current.origin === 'model' ? 'AI 整理 · 请核对原文' : '人工填写 / 修改';
        meta.append(document.createTextNode(originLabel));
        if (typeof current !== 'string' && current.source_quote) {
          const quote = document.createElement('span'); quote.className = 'quote'; quote.textContent = `原文：${current.source_quote}`; meta.append(quote);
        }
      };
      input.addEventListener('input', () => {
        state = editCard(state, {field, action: 'set', index, text: input.value}); renderMeta(); refreshCardStatus();
      });
      const remove = document.createElement('button'); remove.type = 'button'; remove.className = 'remove'; remove.textContent = '删除'; remove.setAttribute('aria-label', `删除${label} ${index + 1}`);
      remove.addEventListener('click', () => { state = editCard(state, {field, action: 'remove', index}); renderLists(); refreshCardStatus(); });
      editing.append(input, remove); row.append(editing, meta); section.append(row); renderMeta();
    });
    $('list-fields').append(section);
  }
}

$('problem').addEventListener('input', () => {
  state = editCard(state, {field: 'problem', action: 'set', text: $('problem').value}); refreshCardStatus();
});
function updateInput() {
  state = setInputText(state, $('input-text').value);
  $('char-count').textContent = `${Array.from(state.input_text).length.toLocaleString()} / 6,000 字符`;
}
$('input-text').addEventListener('input', updateInput);
$('example').addEventListener('click', () => { $('input-text').value = example; updateInput(); });
$('generate').addEventListener('click', () => generate());
$('confirm-generate').addEventListener('click', () => generate(true));
$('cancel-generate').addEventListener('click', () => { $('replace-confirm').hidden = true; });
$('download').addEventListener('click', () => {
  try {
    const now = new Date();
    const data = buildExport(state, now.toISOString());
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: 'application/json;charset=utf-8'}));
    const link = document.createElement('a'); link.href = url;
    const stamp = now.toISOString().replace(/[-:]/g, '').replace('T', '-').slice(0, 15);
    link.download = `demand-card-${stamp}.json`; document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status('download-status', '需求卡已下载，请保留文件以便后续使用。', 'success');
  } catch (error) { status('download-status', error.message, 'error'); }
});

renderLists();
retrieval = initRetrieval({getDraft: () => state.current_draft, isBusy: () => busy, setBusy});
patents = initPatents({getDraft: () => state.current_draft, isBusy: () => busy, setBusy});
patentSmart = initPatentSmart({getDraft: () => state.current_draft, isBusy: () => busy, setBusy});
technicalWorkspace = initTechnicalWorkspace({getDraft:()=>state.current_draft,isBusy:()=>busy,setBusy});
document.addEventListener('technical-source-selected',()=>requestAnimationFrame(()=>{
  $('technical-workspace-panel')?.scrollIntoView({block:'start',behavior:'smooth'});
  $('technical-workspace-panel')?.focus({preventScroll:true});
}));
const cardController={captureProject(){if(busy)throw Error('请等待当前操作结束再保存项目。');return state;},validateProject(snapshot){projectObject(snapshot);projectText(snapshot.input_text);validateDemand(snapshot.current_draft);if(typeof snapshot.edited_by_user!=='boolean'||!Object.hasOwn(snapshot,'model_run'))throw Error('需求卡项目字段无效。');if(snapshot.model_run!==null){projectObject(snapshot.model_run);projectText(snapshot.model_run.source_text);validateDemand(snapshot.model_run.model_draft);}},
  restoreProject(snapshot){cardController.validateProject(snapshot);state=snapshot;$('input-text').value=state.input_text;$('problem').value=state.current_draft.problem;
    $('char-count').textContent=`${Array.from(state.input_text).length.toLocaleString()} / 6,000 字符`;renderLists();$('replace-confirm').hidden=true;
    $('source-details').hidden=!state.model_run;$('source-snapshot').textContent=state.model_run?.source_text||'';
  }};
projectPersistence=initProjectPersistence({controllers:{card:cardController,retrieval,patents,patentSmart,technical:technicalWorkspace},host:$('workbench-project-host')||document.querySelector('main'),isBusy:()=>busy,onRestored:refreshCardStatus,onRestoring:setBusy});
function readWorkbenchSummary(){
  if(!busy){
    try{lastWorkbenchSummary=deriveWorkbenchSummary({projectName:$('project-name')?.value,draft:state.current_draft,retrieval:retrieval.captureProject(),patents:patents.captureProject(),patentSmart:patentSmart.captureProject(),technical:technicalWorkspace.getOverviewState()});}
    catch{
      // A failed read cannot preserve an earlier claim that evidence or a brief is current.
      lastWorkbenchSummary={...deriveWorkbenchSummary({projectName:$('project-name')?.value,draft:state.current_draft}),materialCount:'—',paperCount:'—',patentCount:'—',readingCount:'—',pendingCount:'—',staleCount:'—',routeCount:'—',briefStatus:'暂无法核对',nextStep:'请等待当前操作结束，或修正草稿后核对项目状态。',nextPage:'analysis'};
    }
  }
  const base=lastWorkbenchSummary||deriveWorkbenchSummary({projectName:$('project-name')?.value,draft:state.current_draft});
  const view={...base,projectName:base.projectName.trim()?base.projectName:'未命名项目',problem:base.problem.trim()?base.problem:'先定义需要解决的企业技术问题。'};
  return busy?{...view,nextStep:'当前操作正在进行，切换页面不会中断任务。'}:view;
}
workbench=initWorkbench({getSummary:readWorkbenchSummary});
const projectStatus=$('project-status'),saveStatus=$('workbench-save-status');
if(projectStatus&&saveStatus){
  const syncSaveStatus=()=>{saveStatus.textContent=projectStatus.textContent;saveStatus.title=projectStatus.textContent;saveStatus.classList.toggle('is-error',projectStatus.classList.contains('error'));};
  new MutationObserver(syncSaveStatus).observe(projectStatus,{childList:true,subtree:true,attributes:true,attributeFilter:['class']});syncSaveStatus();
}
$('project-name')?.addEventListener('input',()=>workbench.refresh());
projectPersistence.ready?.then(()=>workbench.refresh()).catch(()=>workbench.refresh());
fetch('/api/config-status').then(response => {
  if (!response.ok) throw new Error();
  return response.json();
}).then(config => {
  configured = config.configured === true;
  retrieval.setConfigured(configured);
  $('config-badge').textContent = config.configured ? '模型已配置' : '未配置模型';
  $('config-note').textContent = config.configured ? `模型 ${config.model} 已配置。每次整理会调用一次模型，请核对后再使用结果。` : '手动填写和下载可直接使用。如需 AI 整理，请由维护者配置服务端 DeepSeek。';
  setBusy(busy);
}).catch(() => {
  $('config-badge').textContent = '配置检查失败'; $('config-note').textContent = '无法读取模型配置，手动填写和下载仍然可用。';
});
