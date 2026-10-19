export const ITEM_FIELDS = ['goals', 'contexts', 'existing_conditions', 'constraints'];
const ARRAY_FIELDS = [...ITEM_FIELDS, 'open_questions'];

export function createState() {
  return {input_text: '', model_run: null, edited_by_user: false,
    current_draft: {problem: '', goals: [], contexts: [], existing_conditions: [], constraints: [], open_questions: []}};
}

export function setInputText(state, text) {
  return {...state, input_text: text};
}

export function hasCardContent(state) {
  return Boolean(state.current_draft.problem.trim() || ARRAY_FIELDS.some(field =>
    state.current_draft[field].some(item => (typeof item === 'string' ? item : item.text).trim())));
}

export function editCard(state, {field, action, index, text = ''}) {
  const next = structuredClone(state);
  const card = next.current_draft;
  if (field === 'problem' && action === 'set') {
    card.problem = text;
  } else if (ARRAY_FIELDS.includes(field)) {
    const item = field === 'open_questions' ? text : {text, source_quote: null, origin: 'manual'};
    if (action === 'add') card[field].push(item);
    else if (Number.isInteger(index) && index >= 0 && index < card[field].length) {
      if (action === 'set') card[field][index] = item;
      else if (action === 'remove') card[field].splice(index, 1);
      else throw new Error('未知编辑操作');
    } else throw new Error('条目不存在');
  } else throw new Error('未知需求卡字段');
  next.edited_by_user = next.model_run ? true : hasCardContent(next);
  return next;
}

export function applyModelRun(state, run) {
  const next = structuredClone(state);
  next.model_run = structuredClone(run);
  next.current_draft = structuredClone(run.model_draft);
  for (const field of ITEM_FIELDS) {
    next.current_draft[field] = next.current_draft[field].map(item => ({...item, origin: 'model'}));
  }
  next.edited_by_user = false;
  return next;
}

export function buildExport(state, nowISO) {
  if (!state.current_draft.problem.trim()) throw new Error('请先填写技术问题，再下载需求卡。');
  const result = structuredClone(state);
  for (const field of ARRAY_FIELDS) {
    result.current_draft[field] = result.current_draft[field].filter(item =>
      (typeof item === 'string' ? item : item.text).trim());
  }
  return {schema_version: '1.0', exported_at: nowISO, input_text: result.input_text,
    model_run: result.model_run, current_draft: result.current_draft,
    mode: result.model_run ? 'ai_assisted' : 'manual', edited_by_user: result.edited_by_user};
}
