const el = id => document.getElementById(id);
const format = n => typeof n === 'number' && Number.isFinite(n) ? n.toLocaleString('pt-BR', { maximumFractionDigits:1 }) : '—';
function card(label, value, detail) {
  const article = document.createElement('article');
  for (const [tag,text] of [['span',label],['strong',value],['small',detail]]) {
    const item = document.createElement(tag); item.textContent=text; article.append(item);
  }
  return article;
}
async function renderEvaluations() {
  const response=await fetch('/api/evaluations',{signal:AbortSignal.timeout(5000)});
  if(!response.ok)throw Error('Avaliações indisponíveis');
  const report=await response.json();
  const states={running:'em andamento',completed:'concluída',partial:'parcial',error:'com erro',cancelled:'interrompida'};
  el('evaluation-status').textContent=report.available?`Último registro: ${states[report.status]||report.status} · ${report.suite} · ${new Date(report.startedAt).toLocaleString('pt-BR')}`:report.unavailable?'Não foi possível ler o relatório.':'Nenhuma avaliação registrada.';
  el('evaluation-rows').replaceChildren(...report.models.map(model=>{
    const row=document.createElement('tr');
    const resources=model.resources;
    const score=model.passed===null?'Não avaliado':`${model.passed}/${model.assessed}${model.assessed<model.total?' · parcial':''}`;
    for(const value of [model.id,score,model.medianDecodeTokensPerSecond===null?'—':`${format(model.medianDecodeTokensPerSecond)} tok/s`,resources.processPeakRamMiB===null?'—':`${format(resources.processPeakRamMiB/1024)} GiB`,resources.gpuPeakUsedMiB===null?'—':`${format(resources.gpuPeakUsedMiB/1024)} GiB`,states[model.status]||model.status]) {
      const td=document.createElement('td');td.textContent=value;row.append(td);
    }
    return row;
  }));
}
let busy=false;
async function refresh() {
  if (busy) return;
  busy=true; el('refresh').disabled=true;
  try {
    const response=await fetch('/api/state', { signal:AbortSignal.timeout(20000) });
    if (!response.ok) throw Error('Coleta indisponível');
    const state=await response.json(); const m=state.metrics; const gpu=m.gpu?.[0];
    const ram=m.memory;
    el('metrics').replaceChildren(
      card('CPU', `${format(m.cpuPercent)} %`, 'Carga atual do processador'),
      card('MEMÓRIA RAM', ram ? `${format((ram.totalMiB-ram.freeMiB)/1024)} GiB` : '—', ram ? `${format(ram.totalMiB/1024)} GiB totais` : 'Não disponível'),
      card('GPU', gpu ? `${format(gpu.utilization)} %` : '—', gpu?.name || 'Não disponível'),
      card('MEMÓRIA VRAM', gpu ? `${format(gpu.usedMiB/1024)} GiB` : '—', gpu ? `${format(gpu.totalMiB/1024)} GiB totais` : 'Não disponível'));
    el('warnings').textContent=state.warnings.join(' · ');
    el('model-count').textContent=`${state.models.length} MODELOS`;
    el('model-rows').replaceChildren(...state.models.map(model => {
      const row=document.createElement('tr');
      for (const text of [model.id, `${format(model.bytes/2**30)} GiB`, model.tuning?.generation != null ? `${format(model.tuning.generation)} tok/s · ${model.tuning.date || 'sem data'}` : 'Sem medição', model.vision ? 'Projetor presente' : 'Texto']) {
        const td=document.createElement('td'); td.textContent=text; row.append(td);
      }
      return row;
    }));
    el('service-list').replaceChildren(...[[8080,'Chat llama.cpp'],[8090,'Agente llama.cpp'],[8188,'ComfyUI'],[8000,'Porta 8000'],[5432,'PostgreSQL']].map(([port,name]) =>
      card(name, m.listeningPorts ? m.listeningPorts.includes(port) ? 'Porta aberta' : 'Porta fechada' : 'Indisponível', `Porta ${port}`)));
    el('wsl').textContent=`Distros registradas: ${m.distros?.join(', ') || 'não disponíveis'}. A coleta não inicia distros.`;
    el('status').textContent=`Atualizado ${new Date(state.sampledAt).toLocaleTimeString('pt-BR')} · atualização a cada 20 s`;
    try{await renderEvaluations();}catch{el('evaluation-status').textContent='Avaliações indisponíveis; os registros anteriores podem estar desatualizados.';}
  } catch {
    el('status').textContent='Sem conexão com a coleta. Os valores anteriores podem estar desatualizados.';
    el('warnings').textContent='Falha ao atualizar. Use Atualizar para tentar novamente.';
  } finally { busy=false; el('refresh').disabled=false; }
}
el('refresh').addEventListener('click',refresh);
refresh(); setInterval(() => { if (!document.hidden) refresh(); },20000);
