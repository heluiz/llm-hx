'use strict';
/* LLM-HX — interface. Sem dependências externas; todo texto vindo do servidor passa por esc()
   (saídas de modelos e de comandos são dados não confiáveis). */

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = (n) => (n == null ? '–' : Number(n).toLocaleString('pt-BR'));
const ago = (ts) => { if (!ts) return '–'; const s = Math.max(0, Date.now() / 1000 - ts); return s < 60 ? `${s | 0}s` : s < 3600 ? `${(s / 60) | 0}min` : s < 86400 ? `${(s / 3600) | 0}h` : `${(s / 86400) | 0}d`; };
const hhmm = (ts) => new Date(ts * 1000).toLocaleTimeString('pt-BR');

let TOKEN = '';
const S = { view: 'chat', project: localStorage.getItem('hx_project') || '', pickFirst: localStorage.getItem('hx_project') === null,
  projects: [], tasks: [], agents: [], models: [], pending: [],
  avail: {}, roles: {}, events: [], metrics: [], status: {}, ws: null, wsRetry: 0, refreshTimer: null };

const STATES = { executando: 'executando', pendente: 'pendente', pronta: 'pronta', revisao: 'revisão', concluida: 'concluída',
  falhou: 'falhou', bloqueada: 'bloqueada', cancelada: 'cancelada', aguardando_aprovacao: 'aguardando aprovação' };
// a prova de cada entrega, em palavras
const EVIDENCIA = { testes: 'testes passaram', testes_independentes: 'testes criados pelo pedido passaram', revisada: 'revisada, sem testes', nenhuma: 'sem prova ainda' };
const evidencia = (t) => t.review_status === 'precisa_humano' ? 'precisa de você' : EVIDENCIA[(t.result && t.result.evidencia || {}).nivel] || '';
const origem = (orq) => ((S.avail[orq] || {}).source === 'local' ? 'local' : 'nuvem');
const AGENT_STATES = ['ativo', 'disponivel', 'aguardando', 'concluido', 'falha', 'desativado'];
const AGENT_STATE_LABEL = { ativo: 'ativo', disponivel: 'disponível', aguardando: 'aguardando', concluido: 'concluído', falha: 'com falha', desativado: 'desativado' };

// ------------------------------------------------------------------ infraestrutura
function toast(msg, bad = false) {
  const t = $('#toast'); t.textContent = msg; t.className = 'toast' + (bad ? ' bad' : '');
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.add('hidden'), 4500);
}

async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + TOKEN, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body) });
  if (r.status === 401) { sessionStorage.removeItem('hx_token'); showLogin(); throw new Error('token inválido'); }
  let data = null; try { data = await r.json(); } catch (e) { data = null; }
  if (!r.ok && r.status !== 409) throw new Error((data && data.erro) || `HTTP ${r.status}`);
  if (data && typeof data === 'object' && !Array.isArray(data)) data.__status = r.status;
  return data;
}
const GET = (p) => api('GET', p); const POST = (p, b = {}) => api('POST', p, b); const PUT = (p, b = {}) => api('PUT', p, b);
const DEL = (p) => api('DELETE', p);
// Envio de arquivo cru (application/octet-stream) com o nome na URL: sem multipart.
async function uploadRaw(path, file) {
  const r = await fetch(`${path}${path.includes('?') ? '&' : '?'}name=${encodeURIComponent(file.name)}`, {
    method: 'POST', headers: { Authorization: 'Bearer ' + TOKEN, 'Content-Type': 'application/octet-stream' }, body: file });
  if (r.status === 401) { sessionStorage.removeItem('hx_token'); showLogin(); throw new Error('token inválido'); }
  let data = null; try { data = await r.json(); } catch (e) { data = null; }
  if (!r.ok) throw new Error(`${file.name}: ${(data && data.erro) || 'HTTP ' + r.status}`);
  return data;
}
const fmtBytes = (n) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`);
const safe = (fn) => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message, true); } };

function showLogin() { $('#login').classList.remove('hidden'); $('#login-token').focus(); }
$('#login-go').addEventListener('click', () => {
  TOKEN = $('#login-token').value.trim(); if (!TOKEN) return;
  sessionStorage.setItem('hx_token', TOKEN); $('#login').classList.add('hidden'); boot();
});

function initToken() {
  const m = location.hash.match(/t=([^&]+)/);
  if (m) { TOKEN = decodeURIComponent(m[1]); sessionStorage.setItem('hx_token', TOKEN); history.replaceState(null, '', location.pathname); }
  else TOKEN = sessionStorage.getItem('hx_token') || '';
  if (!TOKEN) showLogin(); else boot();
}

// ------------------------------------------------------------------ navegação
$('#nav').addEventListener('click', (e) => { const a = e.target.closest('a[data-view]'); if (a) go(a.dataset.view); });
function go(view) {
  S.view = view;
  $$('#nav a').forEach((a) => a.classList.toggle('active', a.dataset.view === view));
  $$('.view').forEach((v) => v.classList.toggle('active', v.id === 'view-' + view));
  renderView();
}
const RENDER = {};
function renderView() { const f = RENDER[S.view]; if (f) safe(f)(); }

// ------------------------------------------------------------------ boot e dados gerais
async function boot() {
  try { await refreshCore(); } catch (e) { toast(e.message, true); return; }
  try { const recent = await GET('/api/events?limit=60'); const box = $('#mini-log'); box.innerHTML = ''; recent.forEach((ev) => appendLog(box, ev, 120)); } catch (e) { /* ok */ }
  connectWS(); renderView();
  clearInterval(S.refreshTimer);
  S.refreshTimer = setInterval(safe(async () => { await refreshCore(); if (['kanban', 'agents', 'chat', 'map'].includes(S.view)) renderView(); }), 6000);
}

async function refreshCore() {
  const [st, projects, orch, ag] = await Promise.all([GET('/api/status'), GET('/api/projects'), GET('/api/orchestrators'), GET('/api/agents')]);
  S.status = st; S.projects = projects; S.avail = orch.available; S.roles = orch.roles; S.agents = ag.agents; S.specialties = ag.specialties;
  if (S.project && !projects.find((p) => p.id === S.project)) S.project = '';
  // Só na primeira visita (nada escolhido ainda) abre no projeto mais recente. Depois, "— novo projeto —"
  // é uma escolha válida e não pode ser desfeita pela atualização automática.
  if (S.pickFirst && !S.project && projects.length) S.project = projects[0].id;
  S.pickFirst = false;
  S.tasks = await GET('/api/tasks' + (S.project ? `?project=${encodeURIComponent(S.project)}` : ''));
  renderTop();
}

function orchOptions(selected, withNone = false) {
  const opts = Object.values(S.avail).map((o) => `<option value="${esc(o.id)}" ${o.id === selected ? 'selected' : ''}>${esc(o.name)}${o.available ? '' : ' (indisponível)'}</option>`);
  if (withNone) opts.unshift(`<option value="nenhum" ${selected === 'nenhum' || !selected ? 'selected' : ''}>nenhum</option>`);
  return opts.join('');
}

function renderTop() {
  const st = S.status;
  $('#ver').textContent = 'v' + (st.versao || '');
  const pill = $('#engine-pill');
  pill.textContent = st.motor === 'executando' ? '● executando' : st.motor === 'pausado' ? '❚❚ pausado' : '■ PARADO';
  pill.className = 'pill ' + (st.motor === 'executando' ? '' : st.motor === 'pausado' ? 'warn' : 'bad');
  const bp = $('#bridge-pill'); bp.textContent = st.ponte ? 'ponte Windows ✓' : 'ponte Windows ✕'; bp.className = 'pill ' + (st.ponte ? '' : 'dim');
  const sel = $('#project-select');
  sel.innerHTML = '<option value="">— novo projeto —</option>' + S.projects.map((p) => `<option value="${esc(p.id)}" ${p.id === S.project ? 'selected' : ''}>${esc(p.name)} (${p.concluidas}/${p.tarefas})</option>`).join('');
  $('#top-orch').innerHTML = orchOptions(S.roles.primary);
  $('#chat-orch').innerHTML = `<option value="">cadeia padrão (${esc(S.roles.primary)} → ${esc(S.roles.secondary)} → ${esc(S.roles.fallback)})</option>` + orchOptions('');
  $('#top-autonomy').value = st.autonomia;
  $('#chat-project-name').classList.toggle('hidden', !!S.project);
  $('#chat-class').classList.toggle('hidden', !!S.project);
  const n = st.aprovacoes || 0;
  if (n) renderApprovalsMini(); else $('#mini-approvals').textContent = 'nenhuma';
}

$('#project-select').addEventListener('change', safe(async (e) => {
  S.project = e.target.value; localStorage.setItem('hx_project', S.project);
  await refreshCore(); renderView();
}));
$('#top-orch').addEventListener('change', safe(async (e) => { await PUT('/api/orchestrators', { primary: e.target.value }); toast('orquestrador principal: ' + e.target.value); await refreshCore(); }));
$('#top-autonomy').addEventListener('change', safe(async (e) => { await PUT('/api/settings', { autonomy: e.target.value }); toast('autonomia: ' + e.target.value); }));
$('#btn-pause').addEventListener('click', safe(async () => { await POST('/api/control/pause'); await refreshCore(); }));
$('#btn-resume').addEventListener('click', safe(async () => { await POST('/api/control/resume'); await refreshCore(); }));
$('#btn-emergency').addEventListener('click', safe(async () => {
  if (!confirm('PARADA DE EMERGÊNCIA: derrubar agora todos os agentes e orquestradores? O trabalho em andamento vira patch e o projeto volta ao último ponto seguro.')) return;
  const r = await POST('/api/control/emergency'); toast(`parado: ${r.killed_processes} processo(s) derrubado(s)`, true); await refreshCore();
}));

// ------------------------------------------------------------------ WebSocket (tempo real)
function connectWS() {
  try { if (S.ws) S.ws.close(); } catch (e) { /* ok */ }
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws?token=${encodeURIComponent(TOKEN)}`);
  S.ws = ws;
  ws.onopen = () => { S.wsRetry = 0; };
  ws.onclose = () => { S.wsRetry = Math.min(S.wsRetry + 1, 6); setTimeout(connectWS, 1000 * S.wsRetry); };
  ws.onmessage = (m) => {
    let msg; try { msg = JSON.parse(m.data); } catch (e) { return; }
    if (msg.type === 'event') onEvent(msg.event);
    else if (msg.type === 'metrics') onMetrics(msg.metrics, msg.state);
  };
}

let _refreshSoon = null;
function onEvent(ev) {
  S.events.push(ev); if (S.events.length > 2000) S.events.splice(0, 500);
  appendLog($('#mini-log'), ev, 120);
  if (S.view === 'logs') appendLog($('#logs'), ev, 3000, true);
  if (ev.kind === 'aprovacao' && ev.level === 'warn' && ev.data && ev.data.approval_id) { toast('Aprovação necessária: ' + ev.message); renderApprovalsMini(); }
  if (ev.kind === 'contingencia') toast(ev.message, true);
  if (ev.kind === 'orquestrador' && S.view === 'chat' && ev.project_id === S.project) appendChatLine(ev);
  if (['tarefa', 'revisao', 'roteamento', 'escalonamento', 'orquestrador', 'projeto'].includes(ev.kind)) {
    clearTimeout(_refreshSoon);
    _refreshSoon = setTimeout(safe(async () => { await refreshCore(); if (['kanban', 'agents', 'map'].includes(S.view) || (S.view === 'chat' && ev.data && ev.data.resposta !== undefined)) renderView(); }), 700);
  }
}

function logLine(ev) {
  const div = document.createElement('div');
  div.className = 'log ' + (ev.level || '');
  div.innerHTML = `<span class="ts">${hhmm(ev.ts)}</span> <span class="k">${esc(ev.kind)}</span> ${esc(ev.message)}`;
  return div;
}
function appendLog(box, ev, max, filtered = false) {
  if (filtered && !logPasses(ev)) return;
  const stick = box.scrollTop + box.clientHeight >= box.scrollHeight - 30;
  box.appendChild(logLine(ev));
  while (box.childElementCount > max) box.removeChild(box.firstChild);
  if (stick) box.scrollTop = box.scrollHeight;
}

// ------------------------------------------------------------------ CHAT
const KIND_ICON = { imagem: '🖼', texto: '📄', binario: '⚙', documento: '📑', compactado: '🗜', video: '🎞', audio: '🔊', dados: '🗄' };
function renderAttachments(list) {
  const bar = $('#chat-attachments');
  bar.classList.toggle('hidden', !list.length);
  bar.innerHTML = list.length ? '<span class="label">anexos do projeto</span>' + list.map((a) => `<span class="chip" title="${esc(a.detail || a.kind)} · sha256 ${esc(String(a.sha256).slice(0, 16))}…">${KIND_ICON[a.kind] || '📎'} ${esc(a.name)} <small>${fmtBytes(a.size || 0)}</small> <a data-del-att="${esc(a.id)}" data-name="${esc(a.name)}" title="remover do projeto">✕</a></span>`).join('') : '';
}
function renderPending() {
  const box = $('#chat-pending');
  box.classList.toggle('hidden', !S.pending.length);
  if (!S.pending.length) { box.innerHTML = ''; return; }
  const hint = S.project ? 'vão junto da próxima mensagem (sem mensagem: só entram no projeto)' : 'vão junto da mensagem (o projeto novo já nasce com eles)';
  box.innerHTML = '<span class="label">para enviar</span>' + S.pending.map((f, i) => `<span class="chip">📎 ${esc(f.name)} <small>${fmtBytes(f.size)}</small> <a data-unpend="${i}" title="tirar">✕</a></span>`).join('') + `<span class="small">${hint}</span>`;
}
function addPending(files) { for (const f of files) if (f) S.pending.push(f); renderPending(); }
$('#chat-files').addEventListener('change', (e) => { addPending([...e.target.files]); e.target.value = ''; });
$('#chat-pending').addEventListener('click', (e) => { const a = e.target.closest('[data-unpend]'); if (!a) return; S.pending.splice(Number(a.dataset.unpend), 1); renderPending(); });
$('#chat-attachments').addEventListener('click', safe(async (e) => {
  const a = e.target.closest('[data-del-att]'); if (!a || !S.project) return;
  if (!confirm(`Remover o anexo ${a.dataset.name} do projeto?`)) return;
  await DEL(`/api/projects/${encodeURIComponent(S.project)}/attachments/${encodeURIComponent(a.dataset.delAtt)}`);
  toast('anexo removido'); renderView();
}));
// arrastar arquivos para o chat
for (const el of [$('#chat-log'), $('#chat-form')]) {
  el.addEventListener('dragover', (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { e.preventDefault(); el.classList.add('drop'); } });
  el.addEventListener('dragleave', () => el.classList.remove('drop'));
  el.addEventListener('drop', (e) => { if (!e.dataTransfer || !e.dataTransfer.files.length) return; e.preventDefault(); el.classList.remove('drop'); addPending([...e.dataTransfer.files]); });
}
// colar um print (Ctrl+V) no campo da mensagem
$('#chat-input').addEventListener('paste', (e) => {
  const items = [...((e.clipboardData && e.clipboardData.items) || [])].filter((it) => it.kind === 'file');
  const files = items.map((it) => it.getAsFile()).filter(Boolean);
  if (!files.length) return;
  e.preventDefault();
  const stamp = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
  addPending(files.map((f, i) => (f.name && f.name !== 'image.png') ? f
    : new File([f], `print-${stamp}${i ? '-' + i : ''}.${(f.type.split('/')[1] || 'png').replace('jpeg', 'jpg')}`, { type: f.type })));
});

RENDER.chat = async () => {
  const box = $('#chat-log');
  renderPending();
  if (!S.project) { renderAttachments([]); box.innerHTML = '<div class="msg sys">Nenhum projeto selecionado: escreva o pedido e um projeto novo será criado.</div>'; return; }
  const det = await GET(`/api/projects/${encodeURIComponent(S.project)}`);
  renderAttachments(det.anexos || []);
  const runs = (det.orchestrator_runs || []).slice().reverse();
  const evs = await GET(`/api/events?project=${encodeURIComponent(S.project)}&limit=400`);
  const html = [];
  if (!runs.length) html.push(`<div class="msg sys">Projeto <b>${esc(det.projeto.nome)}</b> (${esc(det.projeto.classificacao)}). Nenhuma conversa ainda.</div>`);
  for (const r of runs) {
    html.push(`<div class="msg user"><span class="who">você → ${esc(r.orchestrator)}</span>${esc(r.prompt)}</div>`);
    const lines = evs.filter((e) => e.kind === 'orquestrador' && e.data && e.data.run === r.id && e.data.resposta === undefined).slice(-12);
    if (lines.length) html.push(`<div class="msg sys mono">${lines.map((e) => esc(e.message)).join('\n')}</div>`);
    if (r.status === 'executando') html.push(`<div class="msg orch"><span class="who">${esc(r.orchestrator)}</span><span class="dot ativo"></span>trabalhando… <a data-cancel-run="${esc(r.id)}">cancelar</a></div>`);
    else if (r.status === 'aguardando_modelo') html.push(`<div class="msg orch"><span class="who">${esc(r.orchestrator)} · esperando o modelo local</span><span class="dot"></span>${esc(r.result || 'esperando o servidor do modelo local voltar')} <a data-cancel-run="${esc(r.id)}">cancelar</a></div>`);
    else html.push(`<div class="msg orch"><span class="who">${esc(r.orchestrator)} · ${esc(r.status)} · ${origem(r.orchestrator)} ${fmt(r.input_tokens)}↑ ${fmt(r.output_tokens)}↓</span>${esc(r.result || r.error || '(sem resposta)')}</div>`);
  }
  box.innerHTML = html.join('');
  box.scrollTop = box.scrollHeight;
};
function appendChatLine(ev) {
  if (ev.data && ev.data.resposta !== undefined) return; // a resposta final vem pelo refresh
  const box = $('#chat-log'); const d = document.createElement('div'); d.className = 'msg sys mono'; d.textContent = ev.message;
  box.appendChild(d); box.scrollTop = box.scrollHeight;
}
$('#chat-log').addEventListener('click', safe(async (e) => {
  const a = e.target.closest('[data-cancel-run]'); if (!a) return;
  await POST(`/api/orchestrator-runs/${a.dataset.cancelRun}/cancel`); toast('cancelamento enviado');
}));
$('#chat-form').addEventListener('submit', safe(async (e) => {
  e.preventDefault();
  const msg = $('#chat-input').value.trim();
  if (!msg && !S.pending.length) return;
  if (!msg) {  // só arquivos: entram no projeto atual, sem pedido ao orquestrador
    if (!S.project) { toast('escreva o pedido: o projeto novo é criado junto com os anexos', true); return; }
    while (S.pending.length) {
      const f = S.pending[0]; toast(`enviando ${f.name}…`);
      await uploadRaw(`/api/projects/${encodeURIComponent(S.project)}/attachments`, f);
      S.pending.shift(); renderPending();
    }
    toast('anexado ao projeto'); renderView(); return;
  }
  const ids = [];
  for (const f of S.pending) { toast(`enviando ${f.name}…`); ids.push((await uploadRaw('/api/uploads', f)).id); }
  const body = { message: msg, project_id: S.project || null, orchestrator: $('#chat-orch').value || null, attachments: ids };
  if (!S.project) { body.project_name = $('#chat-project-name').value.trim() || null; body.classification = $('#chat-class').value; }
  const r = await POST('/api/chat', body);
  $('#chat-input').value = ''; S.pending = []; renderPending();
  if (r.project_id) { S.project = r.project_id; localStorage.setItem('hx_project', S.project); }
  toast('enviado: ' + (r.chain || []).join(' → ') + (r.anexos && r.anexos.length ? ` · ${r.anexos.length} anexo(s)` : '') + (r.ficou_so_local ? ' · o projeto ficou “Só no computador” por causa do anexo (mude em Projetos)' : ''));
  await refreshCore(); renderView();
}));

// ------------------------------------------------------------------ KANBAN
const COLUMNS = [['pendente', ['pendente', 'pronta']], ['executando', ['executando', 'aguardando_aprovacao']], ['revisão', ['revisao']],
  ['concluída', ['concluida']], ['bloqueada/falhou', ['bloqueada', 'falhou']], ['cancelada', ['cancelada']]];
RENDER.kanban = async () => {
  const k = $('#kanban');
  if (!S.project) { k.innerHTML = '<div class="card">Selecione ou crie um projeto.</div>'; return; }
  k.innerHTML = COLUMNS.map(([title, sts]) => {
    const ts = S.tasks.filter((t) => sts.includes(t.status));
    return `<div class="col"><h4><span>${esc(title)}</span><span>${ts.length}</span></h4>${ts.map(taskCard).join('')}</div>`;
  }).join('');
  $('#tf-spec').innerHTML = '<option value="auto">especialidade automática</option>' + (S.specialties || []).map((s) => `<option>${esc(s)}</option>`).join('');
  $('#tf-agent').innerHTML = '<option value="">agente automático</option>' + S.agents.filter((a) => a.enabled).map((a) => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join('');
};
function taskCard(t) {
  const v = t.result && t.result.verification;
  const tests = evidencia(t) || (v ? (v.ran ? (v.passed ? '✓ testes' : '✕ testes') : 'sem testes') : '');
  const acts = [];
  if (['pendente', 'pronta', 'executando', 'aguardando_aprovacao'].includes(t.status)) acts.push(`<button class="btn small" data-act="cancel" data-id="${t.id}">cancelar</button>`);
  if (['falhou', 'bloqueada', 'cancelada'].includes(t.status)) acts.push(`<button class="btn small" data-act="retry" data-id="${t.id}">refazer</button>`);
  if (t.status === 'revisao') acts.push(`<button class="btn small" data-act="approve" data-id="${t.id}">aprovar</button><button class="btn small" data-act="reject" data-id="${t.id}">corrigir</button>`);
  return `<div class="tcard st-${esc(t.status)}" data-open="${t.id}"><div class="t">${esc(t.title)}</div>
    <div class="m">${esc(t.assigned_agent || t.specialty || '')} · tent. ${t.attempts || 0}/${t.max_attempts} ${esc(tests)}</div>
    ${t.error && ['falhou', 'bloqueada', 'revisao'].includes(t.status) ? `<div class="m">${esc(String(t.error).slice(0, 120))}</div>` : ''}
    <div class="acts">${acts.join('')}</div></div>`;
}
$('#kanban').addEventListener('click', safe(async (e) => {
  const b = e.target.closest('button[data-act]');
  if (b) {
    e.stopPropagation(); const id = b.dataset.id;
    if (b.dataset.act === 'cancel') await POST(`/api/tasks/${id}/cancel`);
    if (b.dataset.act === 'retry') await POST(`/api/tasks/${id}/retry`, { feedback: prompt('Instruções extras para a nova tentativa (opcional):') || '' });
    if (b.dataset.act === 'approve') await POST(`/api/tasks/${id}/review`, { approve: true });
    if (b.dataset.act === 'reject') { const f = prompt('O que precisa ser corrigido?'); if (f === null) return; await POST(`/api/tasks/${id}/review`, { approve: false, feedback: f }); }
    await refreshCore(); renderView(); return;
  }
  const c = e.target.closest('[data-open]'); if (c) openTask(c.dataset.open);
}));
$('#kanban-new').addEventListener('click', () => $('#task-form').classList.toggle('hidden'));
$('#task-form').addEventListener('submit', safe(async (e) => {
  e.preventDefault(); if (!S.project) return toast('selecione um projeto', true);
  await POST('/api/tasks', { project_id: S.project, title: $('#tf-title').value, spec: $('#tf-desc').value, acceptance: $('#tf-accept').value,
    specialty: $('#tf-spec').value, agent: $('#tf-agent').value || null });
  e.target.reset(); e.target.classList.add('hidden'); await refreshCore(); renderView();
}));

function diffHtml(d) {
  return esc(d).split('\n').map((l) => l.startsWith('+') && !l.startsWith('+++') ? `<span class="add">${l}</span>` : l.startsWith('-') && !l.startsWith('---') ? `<span class="del">${l}</span>` : l.startsWith('@@') ? `<span class="hunk">${l}</span>` : l).join('\n');
}
async function openTask(id) {
  const t = await GET(`/api/tasks/${id}`);
  const r = t.result || {}; const route = t.route || {}; const v = r.verification || {};
  let diff = '';
  if (r.base) { try { diff = (await GET(`/api/tasks/${id}/diff`)).diff || ''; } catch (e) { diff = ''; } }
  $('#modal-body').innerHTML = `<h2>${esc(t.title)}</h2>
    <div class="kv"><span>status</span><span>${esc(STATES[t.status] || t.status)}</span><span>evidência</span><span>${esc([evidencia(t), (r.evidencia || {}).motivo].filter(Boolean).join(' — ') || '–')}</span><span>agente</span><span>${esc(t.assigned_agent || '–')}</span>
    <span>rota</span><span>${esc(route.target || '–')} / ${esc(route.executor || '')} · ${esc(route.model || '')}</span>
    <span>motivos</span><span>${esc((route.reasons || []).join('; '))}</span><span>criada por</span><span>${esc(t.created_by)}</span>
    <span>classificação</span><span>${esc(t.privacy)}</span></div>
    <h3>Pedido</h3><pre class="mono small scroll">${esc(t.spec || '')}</pre>
    ${t.acceptance ? `<h3>Critérios de aceite</h3><pre class="mono small">${esc(t.acceptance)}</pre>` : ''}
    ${r.summary ? `<h3>Resumo do agente</h3><pre class="mono small scroll">${esc(r.summary)}</pre>` : ''}
    ${v.command ? `<h3>Verificação: ${esc(v.command)} → ${v.passed ? 'passou' : 'falhou'}</h3><pre class="mono small scroll">${esc(v.output || '')}</pre>` : ''}
    ${t.error ? `<h3>Erro / retorno</h3><pre class="mono small scroll">${esc(t.error)}</pre>` : ''}
    <h3>Tentativas</h3><table class="table"><tr><th>execução</th><th>status</th><th>executor</th><th>modelo</th><th>tokens</th><th>ferramentas</th><th>duração</th></tr>
    ${(t.runs || []).map((x) => `<tr><td>${esc(x.id)}</td><td>${esc(x.status)}</td><td>${esc(x.executor)}</td><td>${esc(x.model)}</td><td>${fmt(x.prompt_tokens)}↑ ${fmt(x.completion_tokens)}↓</td><td>${fmt(x.tool_calls)}</td><td>${x.finished_at ? ((x.finished_at - x.started_at) | 0) + 's' : '…'}</td></tr>`).join('')}</table>
    ${diff ? `<h3>Diff</h3><div class="diff">${diffHtml(diff)}</div>` : ''}
    <div class="row end">${t.status === 'revisao' ? `<button class="btn" data-review="${t.id}">pedir 2ª revisão ao revisor</button>` : ''}</div>`;
  $('#modal').classList.remove('hidden');
}
$('#modal-close').addEventListener('click', () => $('#modal').classList.add('hidden'));
$('#modal').addEventListener('click', safe(async (e) => {
  if (e.target.id === 'modal') $('#modal').classList.add('hidden');
  const b = e.target.closest('[data-review]'); if (b) { const r = await POST(`/api/tasks/${b.dataset.review}/request-review`); toast('revisão pedida: ' + r.run_id); }
}));

// ------------------------------------------------------------------ AGENTES
RENDER.agents = async () => {
  const models = (await GET('/api/models')).models || [];
  $('#agent-legend').innerHTML = AGENT_STATES.map((s) => `<span><span class="dot ${s}"></span>${AGENT_STATE_LABEL[s]}</span>`).join('');
  $('#agents').innerHTML = S.agents.map((a) => `<div class="card agent st-${esc(a.state)}">
    <span class="state"><span class="dot ${esc(a.state)}"></span>${esc(AGENT_STATE_LABEL[a.state] || a.state)}</span>
    <h3>${esc(a.name)}</h3><div class="small">${esc(a.id)} · ${esc(a.specialty)}</div>
    <label>Modelo <select data-f="model" data-id="${esc(a.id)}"><option value="">padrão (compartilhado)</option>${models.map((m) => `<option ${m.id === a.model ? 'selected' : ''}>${esc(m.id)}</option>`).join('')}</select></label>
    <label>Executor <select data-f="executor" data-id="${esc(a.id)}">${['nativo', 'opencode', 'claude-local', 'auto'].map((x) => `<option ${x === a.executor ? 'selected' : ''}>${x}</option>`).join('')}</select></label>
    <label>Comandos <select data-f="policy" data-id="${esc(a.id)}">${['restrito', 'padrao', 'livre'].map((x) => `<option ${x === (a.permissions || {}).command_policy ? 'selected' : ''}>${x}</option>`).join('')}</select></label>
    <label class="mini"><input type="checkbox" data-f="enabled" data-id="${esc(a.id)}" ${a.enabled ? 'checked' : ''}> ativo</label>
    <div>${(a.tools || []).map((t) => `<span class="tag">${esc(t)}</span>`).join('')}</div>
    <div class="kv"><span>execuções</span><span>${fmt(a.metrics.runs)}</span><span>sucesso</span><span>${a.metrics.success_rate == null ? '–' : (a.metrics.success_rate * 100).toFixed(0) + '%'}</span>
      <span>tempo médio</span><span>${a.metrics.avg_seconds == null ? '–' : a.metrics.avg_seconds + 's'}</span><span>tokens</span><span>${fmt(a.metrics.tokens_in)}↑ ${fmt(a.metrics.tokens_out)}↓</span>
      <span>tarefa atual</span><span>${esc(a.current_task || '–')}</span></div>
    ${(a.history || []).length ? `<details><summary class="small">histórico</summary>${a.history.map((h) => `<div class="small mono">${esc(h.status)} · ${esc(h.task)} · ${ago(h.started_at)}</div>`).join('')}</details>` : ''}
  </div>`).join('');
};
$('#agents').addEventListener('change', safe(async (e) => {
  const el = e.target.closest('[data-f]'); if (!el) return;
  const a = S.agents.find((x) => x.id === el.dataset.id); if (!a) return;
  const body = {};
  if (el.dataset.f === 'model') body.model = el.value;
  if (el.dataset.f === 'executor') body.executor = el.value;
  if (el.dataset.f === 'enabled') body.enabled = el.checked;
  if (el.dataset.f === 'policy') body.permissions = { ...(a.permissions || {}), command_policy: el.value };
  await PUT(`/api/agents/${a.id}`, body); toast(`agente ${a.name} atualizado`); await refreshCore();
}));

// ------------------------------------------------------------------ MODELOS
RENDER.models = async () => {
  const d = await GET('/api/models?refresh=1');
  $('#servers').innerHTML = Object.entries(d.servers || {}).map(([n, s]) => `<div class="card"><h3>${esc(n)}</h3>
    <div class="kv"><span>estado</span><span>${s.ok ? '<span class="dot ativo"></span>online' : '<span class="dot falha"></span>offline'}</span>
    <span>url</span><span class="mono">${esc(s.base_url)}</span><span>tipo</span><span>${esc(s.kind)}${s.router_mode ? ' (roteador)' : ''}</span>
    <span>latência</span><span>${fmt(s.latency_ms)} ms</span></div></div>`).join('') || '<div class="card">nenhum servidor configurado</div>';
  $('#models-table').innerHTML = '<tr><th>modelo</th><th>servidor</th><th>estado</th><th>contexto</th><th>visão</th><th>família</th><th>sucesso</th><th>tok/s</th><th></th></tr>' +
    (d.models || []).map((m) => `<tr><td class="mono">${esc(m.id)}</td><td>${esc(m.endpoint)}</td><td>${esc(m.status)}</td><td>${fmt(m.context)}</td>
    <td title="o servidor carregou o leitor de imagens (mmproj)">${m.vision ? '✓ imagens' : '–'}</td><td>${esc((m.prior || {}).family)}</td><td>${m.perf && m.perf.success != null ? (m.perf.success * 100).toFixed(0) + '%' : '–'}</td><td>${m.perf && m.perf.tok_s ? m.perf.tok_s.toFixed(1) : '–'}</td>
    <td><button class="btn small" data-load="${esc(m.id)}">carregar</button> <button class="btn small" data-unload="${esc(m.id)}">descarregar</button></td></tr>`).join('');
  const cat = d.catalog || [];
  $('#catalog-table').innerHTML = cat.length ? '<tr><th>pasta</th><th>arquivo</th><th>tamanho</th><th>visão</th><th></th></tr>' + cat.map((m) => `<tr><td>${esc(m.dir)}</td><td class="mono">${esc(m.file || '')}</td>
    <td>${m.size_gb ? m.size_gb.toFixed(1) + ' GB' : '–'}</td><td>${m.vision ? '✓' : '–'}</td><td><button class="btn small" data-load="${esc(m.dir)}">usar este</button></td></tr>`).join('') :
    '<tr><td class="small">Sem catálogo: abra a plataforma pelo atalho do Windows para a ponte enviar a lista de C:\\LLM\\models.</td></tr>';
};
$('#view-models').addEventListener('click', safe(async (e) => {
  const l = e.target.closest('[data-load]'); const u = e.target.closest('[data-unload]');
  if (l) { toast('carregando ' + l.dataset.load + '…'); await POST(`/api/models/${encodeURIComponent(l.dataset.load)}/load`); toast('ok'); renderView(); }
  if (u) { await POST(`/api/models/${encodeURIComponent(u.dataset.unload)}/unload`); toast('descarregado'); renderView(); }
}));
$('#models-refresh').addEventListener('click', () => renderView());

// ------------------------------------------------------------------ MAPA
const NODE_COLOR = { ativo: '#39ff88', executando: '#39ff88', disponivel: '#3a8f8f', carregado: '#39ff88', aguardando: '#ffb84d', concluido: '#5aa2ff',
  falha: '#ff4d5e', indisponivel: '#55595c', descarregado: '#55595c', desativado: '#333', offline: '#55595c' };
RENDER.map = async () => {
  const g = await GET('/api/graph' + (S.project ? `?project=${encodeURIComponent(S.project)}` : ''));
  const svg = $('#map'); const W = 1000; const H = 560;
  const cols = { usuario: 90, orquestrador: 90, agente: 500, modelo: 880 };
  const groups = {}; g.nodes.forEach((n) => { const k = n.type === 'usuario' ? 'orquestrador' : n.type; (groups[k] = groups[k] || []).push(n); });
  const used = new Set(g.edges.flatMap((e) => [e.source, e.target]));
  if (groups.agente) groups.agente = groups.agente.filter((n) => used.has(n.id) || n.state === 'ativo' || groups.agente.length <= 10);
  const pos = {};
  Object.entries(groups).forEach(([k, arr]) => { const step = H / (arr.length + 1); arr.forEach((n, i) => { pos[n.id] = { x: cols[k] || 500, y: step * (i + 1) }; }); });
  const edges = g.edges.filter((e) => pos[e.source] && pos[e.target]).map((e) => {
    const a = pos[e.source]; const b = pos[e.target]; const mx = (a.x + b.x) / 2;
    const color = e.last === 'executando' ? '#39ff88' : e.last === 'falhou' || e.last === 'bloqueada' ? '#ff4d5e' : e.last === 'concluida' ? '#5aa2ff' : '#2f4a52';
    return `<path d="M${a.x + 70},${a.y} C${mx},${a.y} ${mx},${b.y} ${b.x - 70},${b.y}" fill="none" stroke="${color}" stroke-width="${Math.min(1 + e.count, 7)}" stroke-opacity=".8" ${e.last === 'executando' ? 'stroke-dasharray="6 6"' : ''}><title>${esc(e.source)} → ${esc(e.target)}: ${e.count} tarefa(s), última ${esc(e.last)}</title></path>`;
  }).join('');
  const nodes = Object.values(groups).flat().map((n) => {
    const p = pos[n.id]; const c = NODE_COLOR[n.state] || '#3a8f8f';
    return `<g><rect x="${p.x - 70}" y="${p.y - 17}" width="140" height="34" rx="9" fill="#0c1215" stroke="${c}" stroke-width="1.5"/>
      <circle cx="${p.x - 56}" cy="${p.y}" r="5" fill="${c}"/><text x="${p.x - 44}" y="${p.y + 4}">${esc(String(n.label).slice(0, 17))}</text><title>${esc(n.type)}: ${esc(n.label)} (${esc(n.state)})</title></g>`;
  }).join('');
  const heads = `<text x="20" y="24" fill="#7d8f96">orquestradores</text><text x="440" y="24" fill="#7d8f96">agentes locais</text><text x="820" y="24" fill="#7d8f96">modelos</text>`;
  svg.innerHTML = heads + edges + nodes;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
};

// ------------------------------------------------------------------ TERMINAL
RENDER.terminal = async () => { if (!S.project) $('#term-out').textContent = 'Selecione um projeto no topo.'; };
$('#term-form').addEventListener('submit', safe(async (e) => {
  e.preventDefault(); if (!S.project) return toast('selecione um projeto', true);
  const cmd = $('#term-input').value.trim(); if (!cmd) return;
  const out = $('#term-out'); out.textContent += `\n$ ${cmd}\n`;
  let r = await POST('/api/terminal', { project_id: S.project, command: cmd });
  if (r.__status === 409) {
    if (r.needs_confirm && confirm(`Este comando precisa de aprovação: ${r.reason}. Executar mesmo assim?`)) r = await POST('/api/terminal', { project_id: S.project, command: cmd, confirm: true });
    else { out.textContent += `[bloqueado] ${r.reason}\n`; return; }
  }
  out.textContent += (r.output || '') + `\n[código ${r.exit_code}${r.timed_out ? ', tempo esgotado' : ''}, ${r.seconds}s]\n`;
  out.scrollTop = out.scrollHeight; $('#term-input').value = '';
}));

// ------------------------------------------------------------------ LOGS
function logPasses(ev) {
  const f = $('#logs-filter').value.toLowerCase();
  if ($('#logs-project-only').checked && ev.project_id !== S.project) return false;
  return !f || `${ev.kind} ${ev.message}`.toLowerCase().includes(f);
}
RENDER.logs = async () => {
  const evs = await GET('/api/events?limit=800');
  const box = $('#logs'); box.innerHTML = '';
  evs.filter(logPasses).forEach((ev) => box.appendChild(logLine(ev)));
  box.scrollTop = box.scrollHeight;
};
$('#logs-filter').addEventListener('input', () => renderView());
$('#logs-project-only').addEventListener('change', () => renderView());

// ------------------------------------------------------------------ RECURSOS
function gpuOf(m) { return (m.gpus && m.gpus[0]) || {}; }
function onMetrics(m, state) {
  if (!m) return;
  S.metrics.push({ t: Date.now(), cpu: m.cpu_percent, ram: m.ram_percent, gpu: gpuOf(m).util,
    vram: gpuOf(m).vram_total_mb ? (100 * gpuOf(m).vram_used_mb) / gpuOf(m).vram_total_mb : null });
  if (S.metrics.length > 200) S.metrics.shift();
  const g = gpuOf(m);
  $('#mini-res').innerHTML = `<div class="r"><span>CPU</span><span>${m.cpu_percent == null ? '–' : m.cpu_percent.toFixed(0) + '%'}</span></div>
    <div class="r"><span>RAM</span><span>${m.ram_used_gb == null ? '–' : m.ram_used_gb.toFixed(1) + '/' + m.ram_total_gb.toFixed(0) + ' GB'}</span></div>
    <div class="r"><span>GPU</span><span>${g.util == null ? '–' : g.util + '%'}</span></div>
    <div class="r"><span>VRAM</span><span>${g.vram_used_mb == null ? '–' : (g.vram_used_mb / 1024).toFixed(1) + '/' + (g.vram_total_mb / 1024).toFixed(0) + ' GB'}</span></div>
    <div class="r small"><span>fonte</span><span>${esc(m.source || '')}</span></div>`;
  if (state && S.status.motor !== state) { S.status.motor = state; renderTop(); }
  if (S.view === 'resources') drawResources(m);
}
function gauge(label, val, extra) {
  const v = val == null ? null : Math.max(0, Math.min(100, val));
  return `<div class="card gauge"><div class="val">${v == null ? '–' : v.toFixed(0) + '%'}</div><div class="lbl">${esc(label)} ${esc(extra || '')}</div>
    <div class="bar ${v > 90 ? 'crit' : v > 75 ? 'hot' : ''}"><i data-w="${v || 0}"></i></div></div>`;
}
function drawResources(m) {
  const g = gpuOf(m);
  $('#res-source').textContent = m.source === 'windows' ? 'números do Windows (ponte)' : 'números vistos pelo Linux/WSL (abra pelo atalho para ver o Windows)';
  $('#gauges').innerHTML = gauge('CPU', m.cpu_percent, m.cpu_count ? `${m.cpu_count} threads` : '') +
    gauge('RAM', m.ram_percent, m.ram_used_gb != null ? `${m.ram_used_gb.toFixed(1)}/${m.ram_total_gb.toFixed(0)} GB` : '') +
    gauge('GPU', g.util, g.name || '') +
    gauge('VRAM', g.vram_total_mb ? (100 * g.vram_used_mb) / g.vram_total_mb : null, g.vram_total_mb ? `${(g.vram_used_mb / 1024).toFixed(1)}/${(g.vram_total_mb / 1024).toFixed(0)} GB` : '');
  $$('#gauges .bar > i').forEach((i) => { i.style.width = i.dataset.w + '%'; });
  const c = $('#res-chart'); const ctx = c.getContext('2d'); const W = c.width; const H = c.height;
  ctx.clearRect(0, 0, W, H); ctx.strokeStyle = '#13201f'; ctx.lineWidth = 1;
  for (let y = 0; y <= 4; y++) { ctx.beginPath(); ctx.moveTo(0, (H * y) / 4); ctx.lineTo(W, (H * y) / 4); ctx.stroke(); }
  const series = [['cpu', '#33d6ff'], ['ram', '#b58cff'], ['gpu', '#39ff88'], ['vram', '#ffb84d']];
  series.forEach(([k, col]) => {
    ctx.strokeStyle = col; ctx.lineWidth = 2; ctx.beginPath(); let started = false;
    S.metrics.forEach((p, i) => { if (p[k] == null) return; const x = (W * i) / Math.max(1, S.metrics.length - 1); const y = H - (H * p[k]) / 100; if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y); });
    ctx.stroke();
  });
  ctx.font = '12px sans-serif'; series.forEach(([k, col], i) => { ctx.fillStyle = col; ctx.fillText(k.toUpperCase(), 10 + i * 70, 16); });
}
RENDER.resources = async () => { drawResources(await GET('/api/metrics')); };

// ------------------------------------------------------------------ TOKENS
RENDER.usage = async () => {
  const d = await GET('/api/usage' + (S.project ? `?project=${encodeURIComponent(S.project)}` : ''));
  const s = d.summary; const total = s.cloud.input + s.cloud.output + s.local.input + s.local.output;
  const localShare = total ? (100 * (s.local.input + s.local.output)) / total : 0;
  $('#usage-cards').innerHTML = `
    <div class="card gauge"><div class="val">${fmt(s.cloud.input + s.cloud.output)}</div><div class="lbl">tokens na nuvem (${fmt(s.cloud.cached)} em cache)</div></div>
    <div class="card gauge"><div class="val">${fmt(s.local.input + s.local.output)}</div><div class="lbl">tokens processados localmente</div></div>
    <div class="card gauge"><div class="val">${localShare.toFixed(0)}%</div><div class="lbl">do trabalho feito no local</div><div class="bar"><i data-w="${localShare}"></i></div></div>
    <div class="card gauge"><div class="val">US$ ${s.cloud.cost_usd.toFixed(2)}</div><div class="lbl">custo estimado da nuvem (equivalente em API)</div></div>`;
  $$('#usage-cards .bar > i').forEach((i) => { i.style.width = i.dataset.w + '%'; });
  $('#usage-table').innerHTML = '<tr><th>origem</th><th>provedor</th><th>entrada</th><th>saída</th><th>cache</th><th>chamadas</th><th>custo est.</th></tr>' +
    s.by_provider.map((p) => `<tr><td>${esc(p.source)}</td><td>${esc(p.provider)}</td><td>${fmt(p.input)}</td><td>${fmt(p.output)}</td><td>${fmt(p.cached)}</td><td>${fmt(p.calls)}</td><td>US$ ${p.cost_usd.toFixed(4)}</td></tr>`).join('');
};

// ------------------------------------------------------------------ RELATÓRIOS
RENDER.reports = async () => {
  const d = await GET('/api/reports');
  $('#rep-models').innerHTML = '<tr><th>modelo</th><th>execuções</th><th>sucesso</th><th>tempo médio</th><th>tok/s</th><th>tokens</th></tr>' +
    Object.entries(d.by_model).map(([m, x]) => `<tr><td class="mono">${esc(m)}</td><td>${x.runs}</td><td>${x.success_rate == null ? '–' : (x.success_rate * 100).toFixed(0) + '%'}</td><td>${x.avg_seconds ?? '–'}s</td><td>${x.tok_s ?? '–'}</td><td>${fmt(x.in)}↑ ${fmt(x.out)}↓</td></tr>`).join('');
  $('#rep-agents').innerHTML = '<tr><th>agente</th><th>execuções</th><th>sucesso</th><th>tempo médio</th><th>tokens</th></tr>' +
    d.agents.filter((a) => a.runs).map((a) => `<tr><td>${esc(a.name)}</td><td>${a.runs}</td><td>${a.success_rate == null ? '–' : (a.success_rate * 100).toFixed(0) + '%'}</td><td>${a.avg_seconds ?? '–'}s</td><td>${fmt(a.tokens_in)}↑ ${fmt(a.tokens_out)}↓</td></tr>`).join('');
  const o = d.orchestrator_runs;
  $('#rep-orch').innerHTML = `<div class="card gauge"><div class="val">${o.total}</div><div class="lbl">execuções de orquestrador (${o.ok} ok)</div></div>
    <div class="card gauge"><div class="val">${fmt(o.cloud_in)}</div><div class="lbl">tokens de entrada na nuvem</div></div>
    <div class="card gauge"><div class="val">${fmt(o.cloud_out)}</div><div class="lbl">tokens de saída na nuvem</div></div>`;
  await renderBench();
};
$('#reports-refresh').addEventListener('click', () => renderView());

async function renderBench() {
  const [rep, st] = await Promise.all([GET('/api/bench/report'), GET('/api/bench/status')]);
  const j = st.job || {};
  $('#bench-state').textContent = j.estado === 'executando' ? `executando ${j.atual || ''}…` : (j.estado ? `último: ${j.estado} ${j.erro || ''}` : '');
  $('#rep-bench').innerHTML = '<tr><th>cenário</th><th>execuções</th><th>testes ocultos</th><th>tempo médio</th><th>tokens nuvem (entrada/saída)</th><th>entrada em cache</th><th>tokens locais</th><th>custo nuvem</th><th>intervenções</th></tr>' +
    rep.resumo.map((r, i) => (r.grupo !== (rep.resumo[i - 1] || {}).grupo ? `<tr><th colspan="9">${esc(r.grupo_nome || '')}</th></tr>` : '') + (r.execucoes
      ? `<tr><td><b>${esc(r.cenario)}</b> ${esc(r.nome)}</td><td>${r.execucoes}</td><td>${r.aprovadas_nos_testes_ocultos}/${r.execucoes}</td><td>${r.segundos_medio}s</td><td>${fmt(r.tokens_nuvem_entrada)} / ${fmt(r.tokens_nuvem_saida)}</td><td>${fmt(r.tokens_nuvem_cache || 0)}</td><td>${fmt(r.tokens_locais_total)}</td><td>US$ ${Number(r.custo_usd_total).toFixed(4)} <span class="small muted">${esc(r.tipos_de_custo.join('; '))}</span></td><td>${r.intervencoes}</td></tr>`
      : `<tr><td><b>${esc(r.cenario)}</b> ${esc(r.nome)}</td><td>0</td><td colspan="7" class="muted">não executado</td></tr>`)).join('');
  $('#rep-bench-runs').innerHTML = '<tr><th>quando</th><th>cenário</th><th>tarefa</th><th>orquestrador</th><th>modelo local</th><th>ocultos</th><th>s</th><th>nuvem</th><th>local</th><th>estado</th></tr>' +
    rep.resultados.slice(0, 40).map((r) => `<tr><td>${ago(r.ts)}</td><td>${esc(r.scenario)}</td><td class="mono small">${esc(r.task)}</td><td>${esc(r.orchestrator)}</td><td class="mono small">${esc(r.executor_model || '–')}</td>
      <td>${r.passed ? '<span class="ok">passou</span>' : '<span class="bad">falhou</span>'}</td><td>${r.seconds}</td><td>${fmt(r.cloud_input + r.cloud_output)}</td><td>${fmt(r.local_input + r.local_output)}</td><td title="${esc(benchTasksTip(r))}">${esc(r.status)}${(r.notes && r.notes.tarefas) ? ' <span class="small muted">ⓘ</span>' : ''}</td></tr>`).join('');
}
// o que aconteceu com cada tarefa da rodada (C e D), mostrado ao passar o mouse no estado
const benchTasksTip = (r) => ((r.notes && r.notes.tarefas) || []).map((t) =>
  `${t.titulo} — ${t.status}${t.tentativas ? ` (${t.tentativas} tent.)` : ''}${t.erro ? `: ${t.erro}` : ''}`).join('\n');
const benchStart = (body) => POST('/api/bench/run', { ...body, tarefas: [$('#bench-grupo').value] }).then((d) => {
  if (d && d.__status && d.__status >= 400) { toast(d.erro, true); return; }
  toast('benchmark iniciado (veja os logs)'); renderBench();
}).catch((e) => toast(e.message, true));
$('#bench-c').addEventListener('click', () => benchStart({ cenarios: ['C'] }));
$('#bench-d-claude').addEventListener('click', () => benchStart({ cenarios: ['D'], orquestrador: 'claude' }));
$('#bench-d-codex').addEventListener('click', () => benchStart({ cenarios: ['D'], orquestrador: 'codex' }));
$('#bench-cancel').addEventListener('click', () => POST('/api/bench/cancel').then(() => { toast('benchmark cancelado'); renderBench(); }));

// ------------------------------------------------------------------ PROJETOS
RENDER.projects = async () => {
  const modos = (await GET('/api/settings')).nuvem_modos;
  $('#projects-table').innerHTML = '<tr><th>nome</th><th>classificação</th><th>tarefas</th><th>concluídas</th><th>pasta</th><th>criado</th><th>uso da nuvem</th><th></th></tr>' +
    S.projects.map((p) => `<tr><td>${esc(p.name)}</td><td>${esc(p.classification)}</td><td>${p.tarefas}</td><td>${p.concluidas}</td><td class="mono small">${esc(p.path)}</td><td>${ago(p.created_at)}</td>
    <td><select data-nuvem="${esc(p.id)}" ${p.nuvem_travado ? 'disabled' : ''}>${modos.map((m) => `<option value="${esc(m.id)}" ${m.id === (p.nuvem_travado ? 'so_local' : p.nuvem_modo) ? 'selected' : ''}>${m.id === 'automatico' ? 'Igual ao geral (Ajustes)' : esc(m.nome)}</option>`).join('')}</select><div class="small">${esc((modos.find((m) => m.id === p.nuvem_efetivo) || {}).frase || '')}</div></td>
    <td><button class="btn small" data-pick="${esc(p.id)}">abrir</button></td></tr>`).join('');
  const runs = await GET('/api/orchestrator-runs');
  $('#orch-runs-table').innerHTML = '<tr><th>quando</th><th>orquestrador</th><th>papel</th><th>status</th><th>tokens (origem)</th><th>custo est.</th><th>pedido</th></tr>' +
    runs.map((r) => `<tr><td>${ago(r.started_at)}</td><td>${esc(r.orchestrator)}</td><td>${esc(r.role)}</td><td>${esc(r.status)}</td><td>${origem(r.orchestrator)} · ${fmt(r.input_tokens)}↑ ${fmt(r.output_tokens)}↓</td><td>US$ ${(r.cost_usd || 0).toFixed(3)}</td><td>${esc(String(r.prompt || '').slice(0, 90))}</td></tr>`).join('');
};
$('#projects-table').addEventListener('click', safe(async (e) => {
  const b = e.target.closest('[data-pick]'); if (!b) return;
  S.project = b.dataset.pick; localStorage.setItem('hx_project', S.project); await refreshCore(); go('kanban');
}));
$('#projects-table').addEventListener('change', safe(async (e) => {
  const s = e.target.closest('[data-nuvem]'); if (!s) return;
  await PUT(`/api/projects/${encodeURIComponent(s.dataset.nuvem)}/nuvem`, { modo: s.value });
  toast('uso da nuvem salvo'); await refreshCore(); renderView();
}));
$('#project-form').addEventListener('submit', safe(async (e) => {
  e.preventDefault();
  const p = await POST('/api/projects', { name: $('#pf-name').value, description: $('#pf-desc').value, classification: $('#pf-class').value });
  S.project = p.id; localStorage.setItem('hx_project', S.project); e.target.reset(); await refreshCore(); renderView(); toast('projeto criado');
}));

// ------------------------------------------------------------------ AJUSTES / APROVAÇÕES / DIAGNÓSTICO
RENDER.settings = async () => {
  const [o, s] = await Promise.all([GET('/api/orchestrators?refresh=1'), GET('/api/settings')]);
  S.avail = o.available; S.roles = o.roles;
  [['set-primary', 'primary'], ['set-secondary', 'secondary'], ['set-fallback', 'fallback'], ['set-reviewer', 'reviewer']]
    .forEach(([id, k]) => { $('#' + id).innerHTML = orchOptions(o.roles[k], k !== 'primary'); });
  $('#orch-avail').innerHTML = Object.values(o.available).map((x) => `<div><span class="dot ${x.available ? 'ativo' : 'falha'}"></span><b>${esc(x.name)}</b> — ${esc(x.detail)}</div>`).join('');
  $('#set-autonomy').value = s.autonomy; $('#set-policy').value = s.command_policy; $('#set-parallel').value = s.max_parallel_tasks;
  $('#set-reasoning').value = s.raciocinio || 'auto';
  const frase = () => { $('#set-nuvem-frase').textContent = (s.nuvem_modos.find((m) => m.id === $('#set-nuvem').value) || {}).frase || ''; };
  $('#set-nuvem').innerHTML = s.nuvem_modos.map((m) => `<option value="${esc(m.id)}">${esc(m.nome)}</option>`).join('');
  $('#set-nuvem').value = s.nuvem_modo; $('#set-nuvem').onchange = frase; frase();
  $('#limits').textContent = `sandbox: ${s.sandbox_mode} · projetos: ${s.projects_dir}\n` + Object.entries(s.limits).map(([k, v]) => `${k} = ${v}`).join('\n');
  await renderApprovals();
};
$('#save-orch').addEventListener('click', safe(async () => {
  await PUT('/api/orchestrators', { primary: $('#set-primary').value, secondary: $('#set-secondary').value, fallback: $('#set-fallback').value, reviewer: $('#set-reviewer').value });
  toast('orquestradores salvos'); await refreshCore();
}));
$('#save-settings').addEventListener('click', safe(async () => {
  await PUT('/api/settings', { autonomy: $('#set-autonomy').value, command_policy: $('#set-policy').value, max_parallel_tasks: Number($('#set-parallel').value), raciocinio: $('#set-reasoning').value, nuvem_modo: $('#set-nuvem').value });
  toast('ajustes salvos'); await refreshCore();
}));
function approvalHtml(a) {
  return `<div class="appr"><b>${esc(a.kind)}</b> · ${esc(a.task_id || '')}<pre class="mono small">${esc(JSON.stringify(a.request, null, 1))}</pre>
    <button class="btn small primary" data-appr="${esc(a.id)}" data-ok="1">aprovar</button> <button class="btn small danger" data-appr="${esc(a.id)}" data-ok="0">negar</button></div>`;
}
async function renderApprovals() { const list = await GET('/api/approvals'); $('#approvals').innerHTML = list.length ? list.map(approvalHtml).join('') : '<div class="small">nenhuma</div>'; }
async function renderApprovalsMini() { try { const list = await GET('/api/approvals'); $('#mini-approvals').innerHTML = list.length ? list.map(approvalHtml).join('') : 'nenhuma'; } catch (e) { /* ignora */ } }
document.addEventListener('click', safe(async (e) => {
  const b = e.target.closest('[data-appr]'); if (!b) return;
  await POST(`/api/approvals/${b.dataset.appr}`, { approve: b.dataset.ok === '1' }); toast(b.dataset.ok === '1' ? 'aprovado' : 'negado');
  renderApprovalsMini(); if (S.view === 'settings') renderApprovals();
}));
$('#doctor-run').addEventListener('click', safe(async () => { $('#doctor').textContent = 'verificando…'; $('#doctor').textContent = JSON.stringify(await GET('/api/doctor'), null, 2); }));

// ------------------------------------------------------------------ MANUTENÇÃO
async function manut(run) {
  const box = $('#manut'), btns = [$('#manut-read'), $('#manut-run')];
  box.textContent = run ? 'gerando (leva alguns minutos; só leitura)…' : 'lendo…'; btns.forEach((b) => { b.disabled = true; });
  try {
    const r = await (run ? POST : GET)('/api/maintenance');
    box.textContent = `${r.relatorio}\n\n${JSON.stringify(r.resumo, null, 2)}`;
  } catch (e) { box.textContent = e.message; } finally { btns.forEach((b) => { b.disabled = false; }); }
}
$('#manut-read').addEventListener('click', () => manut(false));
$('#manut-run').addEventListener('click', () => manut(true));

// ------------------------------------------------------------------ AUDITORIA
RENDER.audit = async () => {
  const rows = await GET('/api/audit?limit=300');
  $('#audit-table').innerHTML = '<tr><th>quando</th><th>quem</th><th>ação</th><th>alvo</th><th>decisão</th><th>detalhes</th></tr>' +
    rows.map((r) => `<tr><td>${hhmm(r.ts)}</td><td>${esc(r.actor)}</td><td>${esc(r.action)}</td><td class="mono">${esc(r.target)}</td><td>${esc(r.decision)}</td><td class="mono small">${esc(String(r.details).slice(0, 200))}</td></tr>`).join('');
};
$('#audit-verify').addEventListener('click', safe(async () => {
  const r = await GET('/api/audit/verify'); const p = $('#audit-status');
  p.textContent = r.integro ? 'íntegra ✓' : `ALTERADA a partir do registro ${r.primeiro_registro_alterado}`; p.className = 'pill ' + (r.integro ? '' : 'bad');
}));

initToken();
