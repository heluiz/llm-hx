// Teste com o llama.cpp REAL: so a resposta "cota diaria esgotada" do OpenRouter e simulada (nao gasta cota).
// node agente-rota.real.mjs [--porta 8090] [--modelo pasta-do-modelo]      Conversa ficticia; o resultado vai para logs\teste-troca-local.txt
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { once } from 'node:events'
import { bridge, makeRoute, pauseReason, supervisor } from './agente-rota.mjs'
import { isQwen4 } from './agente-contexto.mjs'
import { daily, fakeCloud } from './agente-falsos.mjs'

const root = import.meta.dirname
const cfg = JSON.parse(readFileSync(join(root, 'config.json'), 'utf8').replace(/^\uFEFF/, ''))
const at = process.argv.indexOf('--porta')
const port = Number(at > 0 ? process.argv[at + 1] : cfg.porta)
const pick = process.argv.indexOf('--modelo')
const model = pick > 0 ? process.argv[pick + 1] : cfg.modeloPadrao
const lines = []
const say = text => { console.log(text); lines.push(text) }
const alive = () => fetch(`http://127.0.0.1:${port}/health`, { signal: AbortSignal.timeout(3000) }).then(r => r.ok, () => false)
let failed = 0
const check = (ok, text) => { if (!ok) failed++; say((ok ? '  OK     ' : '  FALHA  ') + text) }

const wasOn = await alive()
const paused = pauseReason(cfg, existsSync(join(root, 'PAUSADO.flag')))
if (!wasOn && paused) { console.log(`Agora nao: ${paused}. Rode este teste depois da pausa.`); process.exit(2) }
say(`Teste da troca para o modelo local - ${new Date().toLocaleString('pt-BR')}`)
if (wasOn && pick > 0) {
  const now = (await (await fetch(`http://127.0.0.1:${port}/v1/models`)).json()).data[0].id
  if (now !== model) { console.log(`O servidor esta com ${now}. Feche o 1-LIGAR-SERVIDOR e rode de novo para testar ${model}.`); process.exit(2) }
}
say('Modelo: ' + (pick > 0 || !wasOn ? model : 'o que ja esta ligado'))
say(wasOn ? 'O servidor ja estava ligado: ele deve continuar ligado no fim.' : 'Servidor desligado: o teste liga o modelo e desliga no fim.')

const cloud = await fakeCloud({ remaining: 0, next: (body, res) => daily(res) })
const start = supervisor('powershell.exe', ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
  '-File', join(root, 'agente-servidor.ps1'), '-DonoPid', String(process.pid), '-Dir', model])
const events = []
const route = makeRoute({ key: 'chave-falsa', port, cloud: cloud.url, start, log: text => events.push(text), notify: s => { process.title = 'LLM-HX teste - ' + s.texto } })
const server = bridge('teste', route)
server.listen(0, '127.0.0.1')
await once(server, 'listening')
const tools = [{ type: 'function', function: { name: 'read', description: 'Le um arquivo de texto do projeto',
  parameters: { type: 'object', properties: { filePath: { type: 'string' } }, required: ['filePath'] } } }]
async function send(messages, { signal, onText } = {}) {
  const began = Date.now()
  const r = await fetch(`http://127.0.0.1:${server.address().port}/v1/chat/completions`, { method: 'POST', signal,
    headers: { authorization: 'Bearer teste' }, body: JSON.stringify({ model: 'z-ai/glm-5.3:free', stream: true, max_tokens: 8000, temperature: isQwen4(model) ? 0.6 : 0.1, messages, tools }) })
  const out = { text: '', reasoning: '', calls: [], chunks: 0, first: 0, error: null, usage: null }
  let tail = ''
  const decoder = new TextDecoder()
  for await (const part of r.body) {
    const rows = (tail + decoder.decode(part, { stream: true })).split('\n')
    tail = rows.pop()
    for (const row of rows) {
      if (!row.startsWith('data: {')) continue
      const data = JSON.parse(row.slice(6)), delta = data.choices?.[0]?.delta
      if (data.error) out.error = data.error.message
      if (data.usage) out.usage = data.usage
      if (delta?.content || delta?.reasoning || delta?.tool_calls) { out.chunks++; out.first ||= Date.now() - began }
      out.text += delta?.content ?? ''
      out.reasoning += delta?.reasoning ?? ''
      for (const c of delta?.tool_calls ?? []) {
        const call = out.calls[c.index] ??= { id: '', name: '', arguments: '' }
        call.id ||= c.id ?? ''; call.name += c.function?.name ?? ''; call.arguments += c.function?.arguments ?? ''
      }
      onText?.(out)
    }
  }
  if (!r.ok) { try { out.error = JSON.parse(tail).error.message } catch { out.error = 'HTTP ' + r.status } }
  out.seconds = (Date.now() - began) / 1000
  return out
}
const speed = r => `${r.usage?.prompt_tokens ?? '?'} tokens no contexto, 1a palavra em ${(r.first / 1000).toFixed(1)} s, total ${r.seconds.toFixed(1)} s`
const user = content => ({ role: 'user', content })
const used = (id, path) => ({ role: 'assistant', content: '', tool_calls: [{ id, type: 'function', function: { name: 'read', arguments: JSON.stringify({ filePath: path }) } }] })
const result = (id, content) => ({ role: 'tool', tool_call_id: id, content })
const system = { role: 'system', content: 'Voce e um assistente de programacao. Responda em portugues, curto.' }

try {
  say('\n1) Troca com uma ferramenta ja usada na nuvem')
  const chat = [system, user('Leia o arquivo segredo.txt e guarde o codigo dele.'), used('call_nuvem_1', 'segredo.txt'), result('call_nuvem_1', 'O codigo ficticio do projeto e AZUL-4217.')]
  let r = await send(chat)
  check(!r.error && r.chunks > 1, `resposta em partes (${r.chunks}), ${speed(r)}${r.error ? ' - ' + r.error : ''}`)
  chat.push({ role: 'assistant', content: r.text || 'Guardado.' })
  say('\n2) Ferramenta nova, ja no modelo local')
  chat.push(user('Agora use a ferramenta read para ler o arquivo cor.txt.'))
  r = await send(chat)
  const c = r.calls[0]
  let argumentsOk = false
  try { argumentsOk = /cor\.txt/.test(JSON.parse(c.arguments).filePath) } catch { }
  check(c?.name === 'read' && argumentsOk, 'o modelo local chamou a ferramenta com argumentos validos')
  if (c) chat.push({ role: 'assistant', content: r.text, tool_calls: [{ id: c.id, type: 'function', function: { name: c.name, arguments: c.arguments } }] }, result(c.id, 'A cor ficticia e LARANJA.'))
  chat.push(user('Qual era o codigo do segredo.txt? Responda so o codigo.'))
  r = await send(chat)
  check(r.text.includes('AZUL-4217'), `lembrou a informacao de antes da troca (${speed(r)})`)

  say('\n3) Historico maior que a janela do modelo')
  const props = await (await fetch(`http://127.0.0.1:${port}/props`)).json()
  const ctx = props.default_generation_settings.n_ctx
  const long = [system, user('Regra do projeto: o arquivo final se chama relatorio-violeta.md. Guarde isso.'), { role: 'assistant', content: 'Guardado: relatorio-violeta.md.' }]
  for (let i = 0; JSON.stringify(long).length < ctx * 4.5; i++) long.push(user(`Leia o modulo ${i}.`), used('m' + i, `modulo${i}.py`),
    result('m' + i, Array.from({ length: 60 }, (_, n) => `def funcao_${i}_${n}(valor): return valor * ${i + n} + ${n}`).join('\n')), { role: 'assistant', content: `O modulo ${i} tem 60 funcoes simples.` })
  long.push(user('Qual e o nome do arquivo final, segundo a regra do projeto? Responda so o nome.'))
  events.length = 0
  r = await send(long)
  const blocks = events.filter(e => e.startsWith('Resumindo')).length
  check(!r.error && route.state.resumo, `resumiu em ${blocks} bloco(s) e respondeu (${speed(r)})${r.error ? ' - ' + r.error : ''}`)
  check(/relatorio-violeta/i.test(r.text), 'a regra do comeco sobreviveu ao resumo')
  long.push({ role: 'assistant', content: r.text }, user('Repita o nome.'))
  events.length = 0
  r = await send(long)
  check(!events.some(e => e.startsWith('Resumindo')) && !r.error, `turno seguinte sem refazer o resumo (${speed(r)})`)

  say('\n4) Resultado de ferramenta gigante')
  r = await send([system, user('Leia o log.txt e diga a palavra que esta na primeira linha. Responda so a palavra.'), used('g', 'log.txt'), result('g', 'GIRASSOL\n' + 'linha de log sem importancia 123\n'.repeat(ctx / 5))])
  check(!r.error && /girassol/i.test(r.text), `cortou o meio e respondeu (${speed(r)})${r.error ? ' - ' + r.error : ''}`)

  say('\n5) Imagem')
  const png = 'iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAAb0lEQVR4nO3PAQkAAAyEwO9feoshgnABdLep8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3I8QUNyPEFDcjxBQ3IPanc8OLDQitxAAAAAElFTkSuQmCC'
  r = await send([system, user([{ type: 'text', text: 'Qual e a cor desta imagem? Responda so a cor.' }, { type: 'image_url', image_url: { url: 'data:image/png;base64,' + png } }])])
  if (props.modalities?.vision) check(!r.error && /vermelh|red/i.test(r.text), 'o modelo leu a imagem' + (r.error ? ' - ' + r.error : ''))
  else check(/nao le imagens/.test(r.error ?? ''), 'modelo sem visao: recusou com explicacao')

  say('\n6) Cancelamento no meio da resposta')
  const abort = new AbortController()
  await send([system, user('Conte de 1 a 300, um numero por linha.')], { signal: abort.signal, onText: () => abort.abort() }).catch(() => {})
  r = await send([system, user('Responda so: pronto')])
  check(!r.error && r.seconds < 120, `o servidor ficou livre depois de cancelar (${speed(r)})`)
} catch (e) { check(false, 'o teste parou: ' + e.message) }

say('\n7) Encerramento')
server.closeAllConnections()
server.close()
await cloud.close()
await start.stop()
await new Promise(r => setTimeout(r, 2000))
const on = await alive()
check(on === wasOn, wasOn ? 'o servidor que ja estava ligado continua ligado' : 'o servidor ligado pelo teste foi desligado')
say(failed ? `\nResultado: ${failed} falha(s).` : '\nResultado: tudo certo.')
mkdirSync(join(root, 'logs'), { recursive: true })
writeFileSync(join(root, 'logs', pick > 0 ? `teste-troca-${model}.txt` : 'teste-troca-local.txt'), lines.join('\r\n') + '\r\n')
process.exit(failed ? 1 : 0)
