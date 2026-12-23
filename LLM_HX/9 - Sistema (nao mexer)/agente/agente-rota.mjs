// Processo por janela do 4-CONVERSAR. A chave real nunca vai para o WSL ou o llama.cpp.
// OpenRouter gratuito -> (cota diaria esgotada) -> llama-server local, na mesma sessao do OpenCode.
import { createServer, request as httpRequest } from 'node:http'
import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { appendFileSync, existsSync, readFileSync, renameSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { once } from 'node:events'
import { setTimeout as delay } from 'node:timers/promises'
import { Memory, clean, fail, fit, isQwen4, overflow } from './agente-contexto.mjs'

const root = import.meta.dirname
const config = name => JSON.parse(readFileSync(join(root, name), 'utf8').replace(/^\uFEFF/, ''))
const catalog = config('wsl/lib/openrouter-free.json').filter(m => m.id.endsWith(':free'))
const free = new Set(catalog.map(m => m.id))
const label = id => catalog.find(m => m.id === id || m.id === id + ':free')?.name ?? id
const json = { 'content-type': 'application/json' }

// Registro so com metadados (horario, modelo, codigo, tokens). Nunca chaves nem conteudo da conversa.
function logger(file) {
  return text => {
    try {
      if (existsSync(file) && statSync(file).size > 262144) renameSync(file, file.replace(/\.log$/, '.anterior.log'))
      appendFileSync(file, new Date().toLocaleString('sv-SE') + ' [' + process.pid + '] ' + text + '\n')
    } catch { }
  }
}

// Mesmas regras do Get-AgPauseReason, lidas aqui para nao abrir um PowerShell a cada consulta no pregao.
export function pauseReason(cfg, flag, now = new Date()) {
  if (flag) return 'pausado por voce (use 6-PAUSAR-OU-CONTINUAR)'
  const p = cfg.pausaPregao
  if (!p?.ativa) return ''
  const names = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sab']
  const days = String(p.dias).toLowerCase().normalize('NFD').replace(/\p{Mn}/gu, '').split(/[,; ]+/).map(d => names.indexOf(d.slice(0, 3)))
  const minutes = text => { const [h, m] = String(text).split(':').map(Number); return h * 60 + (m || 0) }
  const start = minutes(p.inicio), end = minutes(p.fim), at = now.getHours() * 60 + now.getMinutes(), day = now.getDay()
  const active = start <= end ? days.includes(day) && at >= start && at < end
    : (days.includes(day) && at >= start) || (days.includes((day + 6) % 7) && at < end)
  return active ? `pausa do pregao, volta as ${p.fim}` : ''
}
const currentPause = () => {
  try { return pauseReason(config('config.json'), existsSync(join(root, 'PAUSADO.flag'))) } catch { return '' }
}

// O supervisor existente controla pausa, GPU e encerramento. Nunca mate outro servidor.
export function supervisor(command = 'powershell.exe', args = ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
  '-File', join(root, 'agente-servidor.ps1'), '-DonoPid', String(process.pid)], retry = 15000) {
  let child, retryAt = 0, reason = null, loading = false, failures = 0
  function start() {
    if (child || reason?.fatal || Date.now() < retryAt) return reason
    const own = child = spawn(command, args, { windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'] })
    own.stdin.on('error', () => {})
    loading = true
    let tail = ''
    own.stdout.setEncoding('utf8')
    own.stdout.on('data', data => {
      const lines = (tail + data).split(/\r?\n/)
      tail = lines.pop()
      for (const line of lines) {
        if (line.startsWith('HX_READY')) { loading = false; reason = null; failures = 0 }
        if (line.startsWith('HX_WAIT')) { loading = true; reason = { text: line.slice(8).trim() || 'servidor em pausa', wait: true } }
      }
    })
    const ended = code => {
      if (child !== own) return
      loading = false
      child = null
      retryAt = Date.now() + retry
      if (code === 23) reason = { text: 'pausa ativa no LLM-HX', wait: true }
      else if (code === 24) reason = { text: 'servidor ou placa de video em uso (confira 1-LIGAR-SERVIDOR)', wait: true }
      else reason = { text: 'o modelo local nao iniciou; confira o modelo padrao e a placa de video', fatal: ++failures >= 3 }
    }
    own.once('error', () => ended(-1))
    own.once('close', ended)
    return reason = null
  }
  start.loading = () => loading
  start.reason = () => reason
  start.reset = () => { failures = 0; reason = null }
  start.stop = async () => {
    if (!child) return
    const closed = once(child, 'close').catch(() => {})
    child.stdin.end('x')
    await Promise.race([closed, delay(15000, null, { ref: false })])
  }
  return start
}

// node:http no lugar do fetch: o fetch desiste apos 5 min sem resposta, pouco para um contexto grande.
function localCall(url, body, signal) {
  return new Promise((resolve, reject) => {
    const data = body && JSON.stringify(body)
    const req = httpRequest(url, { method: data ? 'POST' : 'GET', signal, agent: false,
      headers: data ? { ...json, 'content-length': Buffer.byteLength(data) } : {} }, res => {
      resolve({ status: res.statusCode, type: res.headers['content-type'] ?? '', body: res, json: async () => {
        const chunks = []
        for await (const c of res) chunks.push(c)
        try { return JSON.parse(Buffer.concat(chunks).toString('utf8')) } catch { return null }
      } })
    })
    req.on('error', reject)
    req.end(data)
  })
}
const quick = (url, signal) => localCall(url, null, AbortSignal.any([signal, AbortSignal.timeout(5000)]))

export function makeRoute({ key, port, start = supervisor(), pause = currentPause, log = () => {}, notify = () => {},
  cloud = 'https://openrouter.ai/api/v1', poll = 1500, patience = 15 * 60000 }) {
  const base = 'http://127.0.0.1:' + port
  const auth = { ...json, authorization: 'Bearer ' + key }
  const memory = new Memory()
  let local = false, asked = 0, listing
  // Modelos gratuitos saem do ar. Um nome que nao existe mais derruba o pedido inteiro, ate como reserva.
  // A lista e publica (nao gasta cota) e lida uma vez por janela; sem ela, vale o catalogo como esta.
  const offered = () => listing ??= fetch(cloud + '/models', { signal: AbortSignal.timeout(10000), redirect: 'error' })
    .then(async r => {
      const ids = new Set((await r.json()).data.map(m => m.id).filter(id => free.has(id)))
      const gone = [...free].filter(id => !ids.has(id))
      if (r.ok && ids.size && gone.length) log('fora do OpenRouter gratuito: ' + gone.join(', '))
      return r.ok && ids.size ? ids : free
    }).catch(() => free)
  const state = { seq: 0, modo: 'nuvem', modelo: '', texto: 'OpenRouter gratuito', resumo: false, cota: null }
  function status(change) {
    if (Object.keys(change).every(k => JSON.stringify(state[k]) === JSON.stringify(change[k]))) return
    if (change.texto && change.texto !== state.texto) log(change.texto)
    Object.assign(state, change, { seq: state.seq + 1 })
    notify(state)
  }
  // Consultar /key nao gasta a cota de modelos. A cota diaria renova a meia-noite UTC.
  async function quota(force) {
    if (!force && Date.now() - asked < 60000) return state.cota
    asked = Date.now()
    try {
      const r = await fetch(cloud + '/key', { headers: auth, signal: AbortSignal.timeout(6000), redirect: 'error' })
      const q = r.ok && (await r.json()).data?.free_model_daily_requests
      if (q && Number.isFinite(q.remaining)) status({ cota: { restam: q.remaining, limite: q.limit } })
      return r.ok ? q : null
    } catch { return null }
  }

  async function waitLocal(signal) {
    let end = Date.now() + patience
    for (;;) {
      signal.throwIfAborted()
      let why = start.reason?.()
      // O primeiro carregamento pode exigir reinicio para ajustar o molde: espere o supervisor avisar.
      if (!start.loading?.()) {
        try {
          const r = await quick(base + '/v1/models', signal)
          const list = await r.json()
          if (r.status === 200) {
            const name = list?.data?.[0]?.id
            const props = await (await quick(base + '/props', signal)).json()
            const ctx = Number(props?.default_generation_settings?.n_ctx)
            if (name && ctx > 4096) return { name, ctx, vision: props.modalities?.vision }
            throw fail(400, 'Servidor local sem identificacao do modelo ou da janela de contexto.')
          }
          if (r.status !== 503) throw fail(400, 'A porta do agente nao respondeu como llama-server.')
          why = null
        } catch (e) {
          if (e.status) throw e
          signal.throwIfAborted()
          const paused = pause()
          why = paused ? { text: paused, wait: true } : start()
        }
      }
      if (why?.fatal) { start.reset?.(); throw fail(400, 'Cota diaria esgotada e ' + why.text + '.') }
      // Pausa nao e erro: o pedido espera aberto e segue sozinho quando ela acabar. Esc cancela.
      if (why?.wait) end = Date.now() + patience
      else if (Date.now() > end) throw fail(400, 'O modelo local nao respondeu a tempo. Confira o 1-LIGAR-SERVIDOR e envie de novo.')
      status({ modo: 'aguardando', modelo: '', texto: why ? 'Esperando o modelo local: ' + why.text : 'Carregando o modelo local' })
      await delay(why?.wait ? poll * 3 : poll, null, { signal })
    }
  }

  async function callLocal(body, signal) {
    for (let attempt = 1; ; attempt++) {
      const { name, ctx, vision } = await waitLocal(signal)
      const most = isQwen4(name) ? 16384 : 8192   // o Qwen4 pensa antes de responder
      const output = Math.min(body.max_tokens || most, most, Math.floor(ctx / 4))
      let notice = ''
      const { tools, tool_choice, stream, temperature, top_p, stop, response_format } = body
      const request = { model: name, messages: clean(body.messages, vision, text => { notice = text }),
        tools, tool_choice, stream, temperature, top_p, stop, response_format, max_tokens: output,
        stream_options: stream ? { include_usage: true } : undefined }
      const send = data => localCall(base + '/v1/chat/completions', data, signal)
      try {
        if (!memory.measured) {
          const sample = request.messages.map(m => typeof m.content === 'string' ? m.content : '').join('\n').slice(-200000)
          const r = await localCall(base + '/tokenize', { content: sample }, signal)
          memory.learn(sample.length, (await r.json())?.tokens?.length)
        }
        let result, ready
        for (let round = 0; ; round++) {
          ready = await fit(request, output, memory, { ctx, model: name,
            status: texto => status({ modo: 'resumindo', modelo: name, texto }),
            ask: async data => { const r = await send(data); return { status: r.status, json: await r.json() } } })
          status({ modo: 'local', modelo: name, resumo: ready.summarized,
            texto: 'Modelo local ' + name + (ready.summarized ? ', com resumo do historico antigo' : '') + (notice && '. ' + notice) })
          result = await send(ready.request)
          if (result.status === 200) break
          const error = await result.json()
          if (!overflow(result.status, error) || round === 3) {
            log('modelo local respondeu ' + result.status)
            return { status: result.status, type: json['content-type'], text: JSON.stringify(error ?? { error: { code: result.status, message: 'Falha no modelo local.' } }) }
          }
          const real = Number(error.error.n_prompt_tokens)
          if (real > 0) memory.learn(memory.size(ready.request), real)
          else memory.ratio *= 1.25
          log('contexto excedido' + (real ? ` (${real} de ${ctx} tokens)` : '') + '; ajustando')
        }
        // Antes do primeiro byte ainda da para repetir sem risco. Depois dele, nunca.
        const reader = result.body[Symbol.asyncIterator]()
        const first = await reader.next()
        if (first.done) throw Error('resposta vazia')
        const size = memory.size(ready.request), images = ready.request.messages.some(m => Array.isArray(m.content))
        return { status: 200, type: result.type, local: name, usage: u => { if (!images) memory.learn(size, u.prompt_tokens) },
          body: async function* () { yield first.value; yield* { [Symbol.asyncIterator]: () => reader } }() }
      } catch (e) {
        if (e.status || signal.aborted || attempt === 3) throw e.status ? e : signal.aborted ? e : fail(400, 'O modelo local caiu tres vezes seguidas neste pedido. O historico continua no OpenCode.')
        log('conexao com o modelo local perdida antes da resposta; tentando de novo')
        await delay(poll, null, { signal })
      }
    }
  }

  // O OpenCode pede um titulo a cada conversa nova. Responder aqui poupa um pedido da cota diaria.
  function title(body) {
    const text = m => typeof m?.content === 'string' ? m.content : (m?.content ?? []).map(p => p.text ?? '').join(' ')
    if (body.tools?.length || !/^You are a title generator\b/.test(text(body.messages[0]).trim())) return null
    const asked = text(body.messages.findLast(m => m.role === 'user')).replace(/^\s*Generate a title for this conversation:/, '')
    const clean = asked.replace(/["`*#\s]+/g, ' ').trim()
    const words = clean.length > 48 ? clean.slice(0, 48).replace(/\s\S*$/, '') + '...' : clean
    const part = (delta, finish_reason = null) => 'data: ' + JSON.stringify({ id: 'llm-hx', object: 'chat.completion.chunk',
      created: Math.floor(Date.now() / 1000), model: body.model, choices: [{ index: 0, delta, finish_reason }] }) + '\n\n'
    return { status: 200, type: 'text/event-stream',
      body: [Buffer.from(part({ role: 'assistant', content: words || 'Conversa' }) + part({}, 'stop') + 'data: [DONE]\n\n')] }
  }

  async function route(body, signal, hold = () => {}) {
    if (!free.has(body.model) || !Array.isArray(body.messages) ||
        (body.models && (!Array.isArray(body.models) || !body.models.every(id => free.has(id)))))
      throw fail(400, 'O modo gratuito aceita apenas os modelos do catalogo.')
    const named = body.stream && title(body)
    if (named) return named
    if (!local) {
      let r
      const live = await offered()
      const order = [body.model, ...(body.models ?? [])].filter(id => live.has(id))
      if (!order.length) throw fail(400, 'Este modelo e as reservas dele sairam do OpenRouter gratuito. Escolha outro com /models.')
      const sent = { ...body, model: order[0], models: order.length > 1 ? order.slice(1) : undefined }
      try {
        r = await fetch(cloud + '/chat/completions', { method: 'POST', headers: auth, body: JSON.stringify(sent), redirect: 'error', signal })
      } catch (e) {
        if (signal.aborted) throw e
        status({ modo: 'nuvem', modelo: '', texto: 'OpenRouter sem resposta; tentando de novo' })
        throw fail(503, 'OpenRouter sem resposta (connection lost). Confira a internet.')
      }
      if (r.ok) return { status: r.status, type: r.headers.get('content-type') ?? '', body: r.body, cloud: true }
      const text = await r.text()
      let message = ''
      try { message = JSON.parse(text).error?.message ?? '' } catch { }
      const daily = [429, 402, 403].includes(r.status) &&
        (/free[-_ ]models?[-_ ]per[-_ ]day|daily free[- ]model (?:request |usage )?(?:quota|limit) (?:exceeded|reached)/i.test(message)
          || (await quota(true))?.remaining <= 0)
      if (!daily) {
        status({ modo: 'nuvem', modelo: '', texto: r.status === 429 ? 'Limite temporario no OpenRouter; tentando de novo' : 'OpenRouter respondeu erro ' + r.status })
        return { status: r.status, type: r.headers.get('content-type') ?? json['content-type'], text, retryAfter: r.headers.get('retry-after') }
      }
      // Nao reenviar a continuacao local para a nuvem quando a cota renovar.
      local = true
      status({ modo: 'aguardando', modelo: '', texto: 'Cota diaria esgotada; passando para o modelo local', cota: { ...state.cota, restam: 0 } })
    }
    hold()
    try { return await callLocal(body, signal) } catch (e) {
      // Cancelado ou com erro: a tela nao pode continuar dizendo que esta esperando.
      if (state.modo !== 'local') status({ modo: 'local', modelo: state.modelo, texto: signal.aborted ? 'Pedido cancelado. A conversa continua local' : 'O ultimo pedido local falhou' })
      throw e
    }
  }
  route.state = state
  route.quota = quota
  route.offered = offered
  route.status = status
  route.log = log
  return route
}

const event = (code, message) => 'data: ' + JSON.stringify({ id: 'llm-hx', object: 'chat.completion.chunk', created: Math.floor(Date.now() / 1000),
  model: 'llm-hx', choices: [{ index: 0, delta: { content: '' }, finish_reason: 'error' }], error: { code, message } }) + '\n\ndata: [DONE]\n\n'

export function bridge(token, route, beat = 15000) {
  return createServer(async (req, res) => {
    const abort = new AbortController()
    let timer, started = false
    res.on('close', () => { clearInterval(timer); abort.abort() })
    const open = () => {
      if (!res.headersSent) res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' })
    }
    try {
      if (req.headers.authorization !== 'Bearer ' + token) throw fail(403, 'Acesso local recusado.')
      if (req.method === 'GET' && req.url === '/v1/hx/status') {
        res.writeHead(200, json)
        return res.end(JSON.stringify(route.state))
      }
      if (req.method !== 'POST' || req.url !== '/v1/chat/completions') throw fail(403, 'Acesso local recusado.')
      const parts = []
      let bytes = 0
      for await (const part of req) {
        bytes += part.length
        if (bytes > 128 * 1024 * 1024) throw fail(400, 'Requisicao muito grande para a ponte local.')
        parts.push(part)
      }
      let body
      try { body = JSON.parse(Buffer.concat(parts).toString('utf8')) } catch { throw fail(400, 'Pedido invalido.') }
      // O OpenCode desiste apos 5 min de silencio e so repete 5 vezes: durante pausa, carga, resumo e
      // leitura do contexto, comentarios SSE mantem o mesmo pedido vivo.
      const upstream = await route(body, abort.signal, () => {
        if (body.stream) timer = setInterval(() => { open(); res.write(': llm-hx\n\n') }, beat)
      })
      clearInterval(timer)
      if (upstream.text !== undefined) {
        if (res.headersSent) {
          let message
          try { message = JSON.parse(upstream.text).error.message } catch { }
          return res.end(event(upstream.status, 'Modelo local: ' + (message || 'falha ' + upstream.status)))
        }
        const headers = { 'content-type': upstream.type }
        if (upstream.retryAfter) headers['retry-after'] = upstream.retryAfter
        res.writeHead(upstream.status, headers)
        return res.end(upstream.text)
      }
      const write = async data => { if (!res.write(data)) await once(res, 'drain', { signal: abort.signal }) }
      if (!/event-stream/.test(upstream.type)) {
        res.writeHead(upstream.status, { 'content-type': upstream.type || json['content-type'] })
        for await (const chunk of upstream.body) await write(chunk)
        return res.end()
      }
      open()
      const decoder = new TextDecoder()
      let tail = '', finished = false
      const line = text => {
        if (!text.startsWith('data:')) return text
        if (text.slice(5).trim() === '[DONE]') { finished = true; return text }
        let data
        try { data = JSON.parse(text.slice(5)) } catch { return text }
        const choice = data.choices?.[0]
        if (choice?.finish_reason || data.error) finished = true
        if (choice?.delta && Object.values(choice.delta).some(v => v && v !== 'assistant')) started = true
        if (upstream.cloud && data.model) route.status({ modo: 'nuvem', modelo: data.model, texto: label(data.model) + ' (OpenRouter gratuito)' })
        if (upstream.cloud && data.usage?.cost > 0) route.status({ texto: 'ATENCAO: o OpenRouter informou custo nesta resposta. Confira sua conta.' })
        if (upstream.local && data.usage) upstream.usage(data.usage)
        if (data.usage) route.log(`resposta ${upstream.local ?? data.model}: ${data.usage.prompt_tokens} tokens lidos, ${data.usage.completion_tokens} gerados`)
        // O OpenCode mostra o raciocinio no campo "reasoning"; o llama.cpp usa "reasoning_content".
        if (upstream.local && choice?.delta?.reasoning_content) {
          choice.delta.reasoning = choice.delta.reasoning_content
          delete choice.delta.reasoning_content
          return 'data: ' + JSON.stringify(data)
        }
        return text
      }
      for await (const chunk of upstream.body) {
        const lines = (tail + decoder.decode(chunk, { stream: true })).split('\n')
        tail = lines.pop()
        if (lines.length) await write(lines.map(line).join('\n') + '\n')
      }
      if (tail) await write(line(tail) + '\n')
      if (!finished) throw Error('resposta cortada')
      res.end()
      if (upstream.cloud) route.quota()
    } catch (e) {
      clearInterval(timer)
      if (res.destroyed) return
      if (!res.headersSent) {
        const code = e.status || 502
        res.writeHead(code, json)
        return res.end(JSON.stringify({ error: { code, message: e.status ? e.message : 'Falha na conexao com o provedor do LLM-HX.' } }))
      }
      // Depois de um pedaco da resposta, a mensagem nao pode parecer temporaria: o OpenCode repetiria o
      // turno e as ferramentas. Sem nenhum pedaco entregue, repetir e seguro.
      route.log?.('resposta interrompida' + (started ? ' no meio' : ' antes do inicio'))
      res.end(event(400, e.status ? e.message : started
        ? 'A resposta foi interrompida no meio. Nada foi repetido. Escreva "continue" para seguir.' : 'connection lost'))
    }
  })
}

if (import.meta.main) {
  const key = process.env.OPENROUTER_API_KEY
  delete process.env.OPENROUTER_API_KEY
  if (!key) throw Error('Chave do OpenRouter indisponivel.')
  const token = randomBytes(32).toString('hex')
  const port = Number(config('config.json').porta)
  const start = supervisor()
  const route = makeRoute({ key, port, start, log: logger(join(root, 'logs', 'conversa-rota.log')),
    notify: state => { process.title = 'LLM-HX - ' + state.texto } })
  const server = bridge(token, route)
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  route.quota(true)
  route.offered()
  const names = (process.env.WSLENV || '').split(':').filter(n => n && !/^(OPENROUTER_API_KEY|AGENTE_HX_ROTA)(\/|$)/i.test(n))
  const env = { ...process.env, OPENROUTER_API_KEY: token, AGENTE_HX_ROTA: 'http://127.0.0.1:' + server.address().port + '/v1',
    WSLENV: [...names, 'OPENROUTER_API_KEY/u', 'AGENTE_HX_ROTA/u'].join(':') }
  process.on('SIGINT', () => {}) // OpenCode trata Ctrl+C no terminal.
  const child = spawn('wsl.exe', process.argv.slice(2), { env, stdio: 'inherit' })
  const code = await once(child, 'exit').then(([c]) => c, () => 1)
  server.close()
  server.closeAllConnections()
  await start.stop()
  process.exit(code ?? 1)
}
