/** Presentation-only navigation. Controllers and their business visibility remain in place. */
const pages = new Set(['overview', 'demand', 'search', 'analysis', 'brief', 'all']);
const labels = {overview: '研究工作台', demand: '需求梳理', search: '论文与专利', analysis: '技术分析', brief: '产业技术简报', all: '全部展开'};

function fragment(hash) {
  try { return decodeURIComponent(String(hash || '').replace(/^#/, '')); }
  catch { return ''; }
}

export function resolveWorkbenchPage(hash, doc) {
  const id = fragment(hash);
  if (pages.has(id)) return {page: id, source: 'paper'};
  if (id === 'patents') return {page: 'search', source: 'patent'};
  if (id === 'card-heading' || id === 'input-heading') return {page: 'demand', source: 'paper'};
  if (id === 'technical-workspace-panel') return {page: 'analysis', source: 'paper'};
  if (/^patent(?:-|$)/.test(id)) return {page: 'search', source: 'patent'};
  if (/^(?:retrieval|result|recommended)(?:-|$)/.test(id)) return {page: 'search', source: 'paper'};
  const target = doc?.getElementById(id);
  const part = target?.closest('[data-workbench-part]')?.dataset.workbenchPart;
  if (part === 'analysis' || part === 'brief') return {page: part, source: 'paper'};
  const source = target?.closest('[data-workbench-source]')?.dataset.workbenchSource;
  if (source === 'paper' || source === 'patent') return {page: 'search', source};
  const owners = target?.closest('[data-workbench-view]')?.dataset.workbenchView?.split(/\s+/) || [];
  const page = owners.find(owner => pages.has(owner)) || 'overview';
  return {page, source: 'paper'};
}

export function initWorkbench({getSummary = () => ({})} = {}) {
  const sidebar = document.getElementById('workbench-sidebar');
  const toggle = document.getElementById('workbench-menu-toggle');
  const backdrop = document.getElementById('workbench-menu-backdrop');
  const breadcrumb = document.getElementById('workbench-breadcrumb');
  const narrowScreen = window.matchMedia('(max-width: 1023px)');

  function syncPatentBrief(page) {
    const host = document.getElementById('patent-brief-workbench');
    const content = document.getElementById('patent-brief-workbench-content');
    if (!host || !content) return;
    const source = document.querySelector('#industry-brief-panel #industry-brief-preview');
    host.hidden = page !== 'brief' || !source;
    if (!source) { content.replaceChildren(); return; }
    const warning = document.querySelector('#industry-brief-panel .brief-stale')?.textContent || '';
    let notice = content.querySelector('.brief-stale');
    if (!notice && warning) {
      notice = document.createElement('p'); notice.className = 'patent-warning brief-stale';
      content.prepend(notice);
    }
    if (notice) {
      if (warning) notice.textContent = warning;
      else notice.remove();
    }
    let frame = content.querySelector('#patent-brief-workbench-preview');
    // Navigation and unrelated state updates preserve the current reading position.
    if (frame?.srcdoc === source.srcdoc && frame.getAttribute('sandbox') === source.getAttribute('sandbox')) return;
    frame?.remove();
    frame = document.createElement('iframe'); frame.id = 'patent-brief-workbench-preview';
    frame.title = '专利产业技术简报预览'; frame.className = 'technical-brief-preview';
    frame.setAttribute('sandbox', source.getAttribute('sandbox') || '');
    frame.addEventListener('load', () => frame.contentDocument?.addEventListener('click', event => {
      const link = event.target.closest?.('a[href^="#ref-"]');
      if (!link) return;
      event.preventDefault();
      const target = frame.contentDocument.getElementById(link.getAttribute('href').slice(1));
      for (let ancestor = target?.parentElement; ancestor; ancestor = ancestor.parentElement) {
        if (ancestor.tagName === 'DETAILS') ancestor.open = true;
      }
      target?.scrollIntoView({block: 'start'});
    }));
    frame.srcdoc = source.srcdoc;
    content.append(frame);
  }

  function closeMenu(returnFocus = false) {
    const wasOpen = toggle?.getAttribute('aria-expanded') === 'true';
    toggle?.setAttribute('aria-expanded', 'false');
    sidebar?.classList.remove('is-open');
    if (sidebar) sidebar.inert = narrowScreen.matches;
    document.body.classList.remove('workbench-menu-open');
    if (backdrop) backdrop.hidden = true;
    if (returnFocus && wasOpen) toggle?.focus();
    return wasOpen;
  }

  function refresh() {
    const {page, source} = resolveWorkbenchPage(location.hash, document);
    document.body.dataset.workbenchPage = page;
    for (const node of document.querySelectorAll('[data-workbench-view]')) {
      node.hidden = page !== 'all' && !node.dataset.workbenchView.split(/\s+/).includes(page);
    }
    for (const node of document.querySelectorAll('[data-workbench-part]')) {
      node.hidden = page !== 'all' && node.dataset.workbenchPart !== page;
    }
    for (const node of document.querySelectorAll('[data-workbench-source]')) {
      node.hidden = page !== 'all' && (page !== 'search' || node.dataset.workbenchSource !== source);
    }
    syncPatentBrief(page);
    for (const link of document.querySelectorAll('a[data-workbench-page]')) {
      const active = link.dataset.workbenchPage === page;
      link.classList.toggle('is-active', active);
      if (active) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    for (const link of document.querySelectorAll('[data-workbench-search]')) {
      const active = page === 'search' && link.dataset.workbenchSearch === source;
      link.classList.toggle('is-active', active);
      if (active) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    if (breadcrumb) breadcrumb.textContent = labels[page];
    const summary = getSummary() || {};
    for (const node of document.querySelectorAll('[data-workbench-summary]')) {
      const key = node.dataset.workbenchSummary;
      if (Object.hasOwn(summary, key)) node.textContent = summary[key] == null ? '' : String(summary[key]);
    }
    for (const stage of document.querySelectorAll('[data-workbench-stage]')) {
      stage.classList.toggle('active', stage.dataset.workbenchStage === summary.nextPage);
    }
    for (const link of document.querySelectorAll('a[data-workbench-next]')) {
      link.setAttribute('href', `#${pages.has(summary.nextPage) ? summary.nextPage : 'demand'}`);
    }
    return {page, source};
  }

  function scrollToFragment() {
    const id = fragment(location.hash);
    if (pages.has(id) || id === 'patents') {
      requestAnimationFrame(() => window.scrollTo({top: 0, left: 0, behavior: 'instant'}));
      return;
    }
    const target = document.getElementById(id);
    if (target) requestAnimationFrame(() => target.scrollIntoView({block: 'start'}));
  }

  function showPage(page) {
    const target = String(page || '').replace(/^#/, '');
    const hash = pages.has(target) || target === 'patents' ? `#${target}` : '#overview';
    const menuWasOpen = closeMenu();
    const changed = location.hash !== hash;
    if (changed) location.hash = hash;
    const result = refresh();
    if (menuWasOpen) document.getElementById('workbench-main')?.focus({preventScroll: true});
    if (!changed) scrollToFragment();
    return result;
  }

  document.addEventListener('click', event => {
    const link = event.target.closest?.('a[href^="#"]');
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const hash = link.getAttribute('href');
    const id = fragment(hash);
    const target = document.getElementById(id);
    if (id === 'workbench-main' && target) {
      event.preventDefault();
      closeMenu();
      target.focus({preventScroll: true});
      target.scrollIntoView({block: 'start'});
      return;
    }
    const known = pages.has(id) || id === 'patents' || target?.closest('[data-workbench-view]');
    if (!known) return;
    event.preventDefault();
    const menuWasOpen = closeMenu();
    const changed = location.hash !== hash;
    if (changed) location.hash = hash;
    refresh();
    if (menuWasOpen) document.getElementById('workbench-main')?.focus({preventScroll: true});
    if (!changed) scrollToFragment();
  });
  window.addEventListener('hashchange', () => { closeMenu(); refresh(); scrollToFragment(); });
  document.addEventListener('workbench-state-updated', refresh);
  document.addEventListener('patent-brief-updated', () => syncPatentBrief(resolveWorkbenchPage(location.hash, document).page));
  document.addEventListener('technical-source-selected', () => {
    if (resolveWorkbenchPage(location.hash, document).page === 'all') refresh();
    else showPage('analysis');
  });
  toggle?.addEventListener('click', () => {
    if (toggle.getAttribute('aria-expanded') === 'true') closeMenu();
    else {
      toggle.setAttribute('aria-expanded', 'true');
      sidebar?.classList.add('is-open');
      if (sidebar) sidebar.inert = false;
      document.body.classList.add('workbench-menu-open');
      if (backdrop) backdrop.hidden = false;
      sidebar?.querySelector('a[aria-current="page"], a')?.focus();
    }
  });
  backdrop?.addEventListener('click', () => closeMenu(true));
  narrowScreen.addEventListener('change', () => closeMenu());
  document.addEventListener('keydown', event => { if (event.key === 'Escape') closeMenu(true); });
  closeMenu();
  refresh();
  scrollToFragment();
  return {refresh, showPage};
}
