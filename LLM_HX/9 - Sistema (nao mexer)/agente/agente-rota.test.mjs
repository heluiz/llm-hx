// node --test agente-rota.test.mjs      (tudo simulado: nao usa internet, cota nem placa de video)
import test from 'node:test'
import assert from 'node:assert/strict'
import { once } from 'node:events'
import { setTimeout as delay } from 'node:timers/promises'
import { bridge, makeRoute, pauseReason, supervisor } from './agente-rota.mjs'
import { daily, fakeCloud, fakeLlama, stream, temporary } from './agente-falsos.mjs'

const model = 'z-ai/glm-5.3:free'
const user = content => ({ role: 'user', content })
const said = content => ({ role: 'assistant', content })
const call = (id, args = '{"filePath":"a.txt"}') => ({ role: 'assistant', content: '', tool_calls: [{ id, type: 'function', function: { name: 'read', arguments: args } }] })
const result = (id, content) => ({ role: 'tool', tool_call_id: id, content })

async function setup(t, { cloud = {}, llama = {}, noLlama, options = {} } = {}) {
  const c = { remaining: 0, next: (b, res) => daily(res), ...cloud }
  const l = { next: (b, res, n, usage) => stream(res, 'qwen-falso', { text: 'local' + n, usage }), ...llama }
  const cs = await fakeCloud(c)
  let ls = await fakeLlama(l)
  if (noLlama) await ls.close()
  const logs = []
  const route = makeRoute({ key: 'chave-falsa', port: ls.port, cloud: cs.url, poll: 20, pause: () => '', log: x => logs.push(x),
    start: () => { throw Error('nao devia ligar o servidor') }, ...options })
  const server = bridge('token', route, 40)
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  t.after(async () => { server.closeAllConnections(); server.close(); await cs.close(); await ls.close().catch(() => {}) })
  const url = 'http://127.0.0.1:' + server.address().port + '/v1'
  const send = async (messages, extra = {}, signal) => {
    const r = await fetch(url + '/chat/completions', { method: 'POST', signal, headers: { authorization: 'Bearer token' }, body: JSON.stringify({ model, stream: true, messages, ...extra }) })
    const text = await r.text()
    const events = [...text.matchAll(/^data: (\{.*)$/gm)].map(m => JSON.parse(m[1]))
    return { status: r.status, headers: r.headers, text, events, content: events.map(e => e.choices?.[0]?.delta?.content ?? '').join(''), error: events.find(e => e.error)?.error }
  }
  return { c, l, port: ls.port, relight: async () => { ls = await fakeLlama(l, ls.port) }, route, url, send, logs, dark: () => ls.close() }
}

test('nuvem: mostra o modelo que respondeu de verdade e a cota', async t => {
  const s = await setup(t, { cloud: { remaining: 38, next: (b, res) => stream(res, 'nvidia/nemotron-3-ultra-550b-a55b:free', { text: 'oi' }) } })
  assert.equal((await s.send([user('oi')])).content, 'oi')
  await delay(50)
  assert.equal((await fetch(s.url + '/hx/status')).status, 403)
  const state = await (await fetch(s.url + '/hx/status', { headers: { authorization: 'Bearer token' } })).json()
  assert.match(state.texto, /Nemotron 3 Ultra/)
  assert.deepEqual(state.cota, { restam: 38, limite: 50 })
  assert.equal(s.l.calls.length, 0)
})

test('titulo da conversa nao gasta cota nem ocupa o modelo local', async t => {
  const s = await setup(t)
  const r = await s.send([{ role: 'system', content: 'You are a title generator. You output ONLY a thread title.' },
    user('Generate a title for this conversation:\n'), user('"organize as fotos da viagem por data e crie uma lista com os arquivos repetidos"')])
  assert.equal(r.content, 'organize as fotos da viagem por data e crie uma...')
  assert.equal(s.c.calls.length + s.l.calls.length, 0)
})

test('modelo que saiu do gratuito: usa a reserva e nao envia o nome morto', async t => {
  const alive = ['nvidia/nemotron-3-ultra-550b-a55b:free', 'openai/pago']
  const s = await setup(t, { cloud: { remaining: 9, models: alive, next: (b, res) => stream(res, b.model, { text: 'oi' }) } })
  const r = await s.send([user('oi')], { models: ['nvidia/nemotron-3-ultra-550b-a55b:free', 'particle-ai/particle-1:free'] })
  assert.equal(r.content, 'oi')
  assert.equal(s.c.calls[0].model, 'nvidia/nemotron-3-ultra-550b-a55b:free')
  assert(!('models' in s.c.calls[0]))
  assert.match((await s.send([user('oi')])).text, /sairam do OpenRouter gratuito/)
  assert.equal(s.c.calls.length, 1)
})

test('limite temporario continua na nuvem; so a cota diaria troca, e nao volta', async t => {
  const s = await setup(t, { cloud: { remaining: 5, next: (b, res) => temporary(res) } })
  const r = await s.send([user('oi')])
  assert.equal(r.status, 429)
  assert.equal(r.headers.get('retry-after'), '1')
  assert.equal(s.l.calls.length, 0)
  s.c.remaining = 0
  assert.equal((await s.send([user('oi')])).content, 'local1')
  s.c.remaining = 50
  assert.equal((await s.send([user('oi')])).content, 'local2')
  assert.equal(s.c.calls.length, 2)
})

test('recusa modelos pagos e pedidos sem a senha da ponte', async t => {
  const s = await setup(t)
  assert.equal((await s.send([user('x')], { models: ['openai/pago'] })).status, 400)
  assert.equal((await s.send([user('x')], { model: 'openai/pago' })).status, 400)
  assert.equal((await fetch(s.url + '/chat/completions', { method: 'POST', body: '{}' })).status, 403)
  assert.equal(s.c.calls.length, 0)
})

test('troca com ferramenta pendente: mesmos identificadores, ferramentas e resultado', async t => {
  const s = await setup(t)
  const tools = [{ type: 'function', function: { name: 'read', parameters: { type: 'object' } } }]
  const messages = [{ role: 'system', content: 'regra' }, user('leia'), call('id-1'), result('id-1', 'codigo AZUL-42')]
  await s.send(messages, { tools })
  assert.deepEqual(s.l.calls[0].messages, messages)
  assert.deepEqual(s.l.calls[0].tools, tools)
  assert.equal(s.l.calls[0].model, 'qwen-falso')
})

test('chamada antiga com JSON cortado nao trava o modelo local', async t => {
  const s = await setup(t)
  const r = await s.send([user('a'), call('id-1', '{"filePath":"a.t'), result('id-1', 'erro'), user('b')])
  assert.equal(r.content, 'local1')
})

test('raciocinio: aparece no OpenCode e o da nuvem antigo nao ocupa contexto', async t => {
  const s = await setup(t, { llama: { next: (b, res) => stream(res, 'qwen-falso', { reasoning: 'pensando', text: 'ok' }) } })
  const r = await s.send([user('a'), { ...said('b'), reasoning: 'velho', reasoning_details: [{ data: 'x' }] }, user('c')])
  assert.equal(r.events.find(e => e.choices[0]?.delta?.reasoning).choices[0].delta.reasoning, 'pensando')
  assert(!JSON.stringify(s.l.calls[0]).includes('velho'))
})

test('historico longo: resumo incremental, prefixo estavel e pares preservados', async t => {
  const s = await setup(t)
  const messages = [{ role: 'system', content: 'regra' }]
  for (let i = 0; i < 60; i++) messages.push(user('pedido ' + i + ' ' + 'texto '.repeat(150)), call('c' + i), result('c' + i, 'linha '.repeat(900)), said('feito ' + i))
  messages.push(user('ultimo pedido'))
  const original = structuredClone(messages)
  assert.equal((await s.send(messages)).content, 'local1')
  const first = s.l.summaries.length, sent = s.l.calls[0].messages
  assert(first >= 1)
  assert.equal(sent[0].content, 'regra')
  assert.match(sent[1].content, /RESUMO/)
  assert.match(sent[1].content, /palavras originais:\n- pedido 0 /)
  assert.equal(sent.at(-1).content, 'ultimo pedido')
  const ids = sent.flatMap(m => m.tool_calls ?? []).map(c => c.id)
  assert.deepEqual(sent.filter(m => m.role === 'tool').map(m => m.tool_call_id), ids)
  assert.equal(s.route.state.resumo, true)
  // Turnos seguintes: nenhum resumo novo e o que o servidor ja leu continua identico.
  messages.push(said('local1'), user('mais um'))
  await s.send(messages)
  assert.equal(s.l.summaries.length, first)
  assert.deepEqual(s.l.calls[1].messages.slice(0, sent.length), sent)
  // O DCP encurta resultados antigos: o resumo continua valendo.
  messages[3].content = '[limpo]'
  messages[1].content += '\n<dcp-system-reminder>podar</dcp-system-reminder>'
  await s.send(messages)
  assert.equal(s.l.summaries.length, first)
  // Quando enche de novo, resume so o trecho novo a partir do resumo anterior.
  for (let i = 60; i < 85; i++) messages.push(call('c' + i), result('c' + i, 'linha '.repeat(900)), said('feito ' + i), user('segue ' + i))
  await s.send(messages)
  const again = s.l.summaries.slice(first)
  assert(again.length >= 1 && again.length <= 2, String(again.length))
  assert.match(again[0].messages[1].content, new RegExp('RESUMO' + first))
  assert(!again[0].messages[1].content.includes('pedido 3 '))
  assert.equal(original.length, 242)
})

test('Qwen4: resumo no formato do molde dele e mais espaco para pensar', async t => {
  const s = await setup(t, { llama: { name: 'qwen4-35b-a3b' } })
  const messages = []
  for (let i = 0; i < 60; i++) messages.push(user('p' + i + 'y'.repeat(5000)), said('r' + i))
  const r = await s.send([...messages, user('fim')], { max_tokens: 16384 })
  assert.equal(r.content, 'local1')
  assert(s.l.summaries.length >= 1)
  assert.equal(s.l.calls[0].max_tokens, 16384)
})

test('resultado de ferramenta gigante: corta o meio com aviso e mantem o pedido atual', async t => {
  const s = await setup(t)
  const messages = [user('PEDIDO-ORIGINAL'), call('a'), result('a', 'INICIO' + 'x'.repeat(600000) + 'FIM')]
  assert.equal((await s.send(messages)).content, 'local1')
  const text = JSON.stringify(s.l.calls[0].messages)
  for (const part of ['PEDIDO-ORIGINAL', 'INICIO', 'FIM', 'omitidos pelo LLM-HX']) assert(text.includes(part), part)
})

test('turno longo com muitas ferramentas: o pedido em andamento segue com as palavras originais', async t => {
  const s = await setup(t)
  const messages = [user('PEDIDO-ORIGINAL com a restricao Z')]
  for (let i = 0; i < 80; i++) messages.push(call('c' + i), result('c' + i, 'dado '.repeat(1200)))
  await s.send(messages)
  assert(s.l.calls[0].messages.some(m => m.content === 'PEDIDO-ORIGINAL com a restricao Z'))
})

test('recusa por contexto excedido (formato do llama.cpp) corrige a conta e o pedido segue', async t => {
  const s = await setup(t, { llama: { ratio: 0.3 } })
  await s.send([user('a'.repeat(5000))])
  s.l.ratio = 0.75       // texto denso: a estimativa fica otimista
  const messages = []
  for (let i = 0; i < 30; i++) messages.push(user('p' + i + 'z'.repeat(4000)), said('r' + i))
  messages.push(user('fim'))
  const r = await s.send(messages)
  assert.equal(r.content, 'local2')
  assert(s.l.refused >= 1)
})

test('imagens: antigas viram aviso, a atual e recusada com explicacao', async t => {
  const s = await setup(t, { llama: { vision: false } })
  const image = user([{ type: 'text', text: 'veja' }, { type: 'image_url', image_url: { url: 'data:image/png;base64,AAAA' } }])
  assert.match((await s.send([image])).text, /nao le imagens/)
  assert.equal((await s.send([image, said('ok'), user('segue')])).content, 'local1')
  assert(!JSON.stringify(s.l.calls[0]).includes('base64'))
  assert.match(s.route.state.texto, /imagens antigas/)
})

test('pausa do pregao: o pedido espera aberto e segue sozinho', async t => {
  let paused = 'pausa do pregao, volta as 13:30', starts = 0
  const s = await setup(t, { noLlama: true, options: { pause: () => paused, start: () => { starts++; return null } } })
  const pending = s.send([user('oi')])
  await delay(250)
  assert.equal(starts, 0)
  assert.match(s.route.state.texto, /pregao.*13:30/)
  paused = ''
  await s.relight()
  const r = await pending
  assert.match(r.text, /^: llm-hx/m)
  assert.equal(r.content, 'local1')
})

test('cancelar durante a espera solta o pedido', async t => {
  const s = await setup(t, { noLlama: true, options: { pause: () => 'pausado', start: () => null } })
  const abort = new AbortController()
  const pending = s.send([user('oi')], {}, abort.signal)
  await delay(100)
  abort.abort()
  await assert.rejects(pending)
  await delay(30)
  assert.match(s.route.state.texto, /cancelado/)
  await s.relight()
  await delay(150)
  assert.equal(s.l.calls.length, 0)
})

test('servidor local cai antes da resposta: repete; no meio: nao repete', async t => {
  const s = await setup(t, { llama: { next: (b, res, n, usage) => n === 1 ? res.destroy() : stream(res, 'qwen-falso', { text: 'parte' + n, cut: n === 3, usage }) } })
  assert.equal((await s.send([user('a')])).content, 'parte2')
  const r = await s.send([user('a')])
  assert.equal(r.content, 'parte3')
  assert.match(r.error.message, /interrompida no meio/)
  assert.equal(s.l.calls.length, 3)
})

test('duas conversas ao mesmo tempo nao misturam resumos', async t => {
  const s = await setup(t)
  const make = name => { const m = []; for (let i = 0; i < 60; i++) m.push(user(name + i + 'y'.repeat(5000)), said(name)); return [...m, user('fim ' + name)] }
  const [a, b] = await Promise.all([s.send(make('AAA')), s.send(make('BBB'))])
  assert(a.content && b.content)
  for (const { messages } of s.l.calls) {
    const text = JSON.stringify(messages)
    assert(text.includes('AAA') !== text.includes('BBB'))
  }
})

test('o registro nao guarda conteudo nem chave', async t => {
  const s = await setup(t)
  await s.send([user('SEGREDO-123')])
  assert(s.logs.length > 0)
  assert(!/SEGREDO|chave-falsa/.test(s.logs.join()))
})

test('horario da pausa igual ao do PowerShell', () => {
  const cfg = { pausaPregao: { ativa: true, dias: 'seg,ter,qua,qui,sex', inicio: '09:00', fim: '13:30' } }
  const at = (d, h, m) => pauseReason(cfg, false, new Date(2026, 11, d, h, m))   // 22/12/2026 = terca
  assert.equal(at(22, 8, 59), '')
  assert.match(at(22, 9, 0), /13:30/)
  assert.equal(at(22, 13, 30), '')
  assert.equal(at(26, 10, 0), '')
  const night = { pausaPregao: { ativa: true, dias: 'sáb', inicio: '22:00', fim: '02:00' } }
  assert.match(pauseReason(night, false, new Date(2026, 11, 27, 1, 0)), /02:00/)
  assert.match(pauseReason(cfg, true, new Date(2026, 11, 26)), /pausado/)
})

test('supervisor: espera com motivo, pronto, encerramento e desistencia', async () => {
  const script = "console.log('HX_WAIT pausa do pregao');setTimeout(()=>console.log('HX_READY'),150);process.stdin.once('data',()=>process.exit(0))"
  const start = supervisor(process.execPath, ['-e', script])
  start()
  for (let i = 0; i < 100 && !start.reason(); i++) await delay(20)
  assert.equal(start.reason().text, 'pausa do pregao')
  for (let i = 0; i < 100 && start.loading(); i++) await delay(20)
  assert.equal(start.loading(), false)
  await start.stop()
  const broken = supervisor(process.execPath, ['-e', 'process.exit(1)'], 0)
  let reason
  for (let i = 0; i < 200 && !reason?.fatal; i++) { reason = broken(); await delay(20) }
  assert(reason.fatal)
})
