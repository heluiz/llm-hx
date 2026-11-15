import { join } from 'node:path';

export function tradingPause(config, when = new Date()) {
  const pause=config?.pausaPregao;
  if (!pause?.ativa) return false;
  const parts=Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:'America/Sao_Paulo',weekday:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(when).map(p => [p.type,p.value]));
  const days=['dom','seg','ter','qua','qui','sex','sab'];
  const day=['Sun','Mon','Tue','Wed','Thu','Fri','Sat'].indexOf(parts.weekday);
  const parse = text => {
    if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(text)) throw Error('Horario de pausa invalido');
    return Number(text.slice(0,2))*60+Number(text.slice(3));
  };
  const start=parse(pause.inicio), end=parse(pause.fim), now=Number(parts.hour)*60+Number(parts.minute);
  const selected=String(pause.dias).normalize('NFD').replace(/\p{Diacritic}/gu,'').toLowerCase().split(/[,; ]+/).map(s => s.slice(0,3));
  if (!selected.length || selected.some(d => !days.includes(d))) throw Error('Dias de pausa invalidos');
  return start<=end ? selected.includes(days[day]) && now>=start && now<end
    : (selected.includes(days[day]) && now>=start) || (selected.includes(days[(day+6)%7]) && now<end);
}

export function serverArguments(root, model, port, key, context=4096) {
  if (!/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$/.test(model.id) || !/^[^\\/]+\.gguf$/i.test(model.file)) throw Error('Modelo invalido');
  if (!Number.isInteger(port) || port<1024 || port>65535) throw Error('Porta invalida');
  if(![4096,16384].includes(context))throw Error('Contexto invalido');
  return ['-m',join(root,'models',model.id,model.file),'-a',model.id,'--host','127.0.0.1','--port',String(port),
    '--offline','--no-webui','--api-key',key,'-c',String(context),'--fit','on','--fit-target','768','--load-mode','none',
    '--cache-type-k','q8_0','--cache-type-v','q8_0','--parallel','1','--cache-ram','0',
    '--threads','8','-ub','512','--jinja','--reasoning','off'];
}

export function requiredFreeRamMiB(modelBytes, gpuTotalMiB) {
  if(!Number.isFinite(modelBytes)||modelBytes<=0||!Number.isFinite(gpuTotalMiB)||gpuTotalMiB<=0)throw Error('Estimativa de memoria indisponivel');
  return Math.max(6144,Math.ceil(modelBytes/2**20)-Math.max(0,gpuTotalMiB-768)+3072);
}
