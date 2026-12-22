// Servidores de mentira para os testes: OpenRouter e llama-server. Dados sinteticos, sem internet e sem GPU.
import { createServer } from 'node:http'
import { once } from 'node:events'

async function listen(handler, port = 0) {
  const server = createServer(async (req, res) => {
    let text = ''
    for await (const part of req) text += part
    handler(req, res, text ? JSON.parse(text) : null)
  })
  server.listen(port, '127.0.0.1')
  await once(server, 'listening')
  return { port: server.address().port, close: () => { server.closeAllConnections(); return new Promise(r => server.close(r)) } }
}
const reply = (res, code, body, headers = {}) => { res.writeHead(code, { 'content-type': 'application/json', ...headers }); res.end(JSON.stringify(body)) }
const chunk = (model, delta, finish_reason = null, extra = {}) => 'data: ' + JSON.stringify({ id: 'x', object: 'chat.completion.chunk', created: 1, model, choices: [{ index: 0, delta, finish_reason }], ...extra }) + '\n\n'
export function stream(res, model, { text = '', reasoning = '', call, cut, usage = { prompt_tokens: 10, completion_tokens: 5, total_tokens: 15 } }) {
  res.writeHead(200, { 'content-type': 'text/event-stream' })
  res.write(chunk(model, { role: 'assistant', content: '' }))
  if (reasoning) res.write(chunk(model, { reasoning_content: reasoning }))
  if (text) res.write(chunk(model, { content: text }))
  if (cut) return setTimeout(() => res.destroy(), 50)
  if (call) res.write(chunk(model, { tool_calls: [{ index: 0, id: call.id, type: 'function', function: { name: call.name, arguments: JSON.stringify(call.arguments) } }] }))
  res.write(chunk(model, {}, call ? 'tool_calls' : 'stop'))
  res.end(chunk(model, {}, null, { choices: [], usage }) + 'data: [DONE]\n\n')
}

// state.next(body, res, n) decide a resposta; state.remaining e a cota do dia.
export async function fakeCloud(state) {
  state.calls = []
  const s = await listen((req, res, body) => {
    if (req.url === '/models') return state.models ? reply(res, 200, { data: state.models.map(id => ({ id })) }) : reply(res, 500, {})
    if (req.headers.authorization !== 'Bearer chave-falsa') return reply(res, 401, { error: { message: 'sem chave' } })
    if (req.url === '/key') return reply(res, 200, { data: { free_model_daily_requests: { used: 50 - state.remaining, limit: 50, remaining: state.remaining } } })
    state.calls.push(body)
    state.next(body, res, state.calls.length)
  })
  return { ...s, url: 'http://127.0.0.1:' + s.port }
}
export const daily = res => reply(res, 429, { error: { code: 429, message: 'Rate limit exceeded: free-models-per-day' } })
export const temporary = res => reply(res, 429, { error: { code: 429, message: 'Provider returned error' } }, { 'retry-after': '1' })

// Imita o llama-server: conta tokens (caracteres x ratio), recusa o que passa da janela e o JSON cortado.
export async function fakeLlama(state, port) {
  Object.assign(state, { calls: [], summaries: [], ctx: 65536, ratio: 0.3, ...state })
  const s = await listen((req, res, body) => {
    if (req.headers.authorization) return reply(res, 500, { error: { message: 'a chave vazou para o servidor local' } })
    if (req.url === '/v1/models') return state.loading ? reply(res, 503, { error: { message: 'Loading model' } }) : reply(res, 200, { data: [{ id: state.name ?? 'qwen-falso' }] })
    if (req.url === '/props') return reply(res, 200, { default_generation_settings: { n_ctx: state.ctx }, modalities: { vision: state.vision ?? true } })
    if (req.url === '/tokenize') return reply(res, 200, { tokens: Array(Math.ceil(body.content.length * state.ratio)).fill(1) })
    const tokens = Math.ceil(JSON.stringify([body.messages, body.tools]).length * state.ratio)
    if (tokens > state.ctx) {
      state.refused = (state.refused ?? 0) + 1
      return reply(res, 400, { error: { code: 400, type: 'exceed_context_size_error', n_prompt_tokens: tokens, n_ctx: state.ctx,
        message: `request (${tokens} tokens) exceeds the available context size (${state.ctx} tokens), try increasing it` } })
    }
    for (const m of body.messages) for (const c of m.tool_calls ?? []) {
      try { JSON.parse(c.function.arguments) } catch { return reply(res, 500, { error: { code: 500, message: 'Failed to parse tool call arguments as JSON' } }) }
    }
    // Molde do Qwen4: raciocinio desligado exige reasoning_effort "off".
    const k = body.chat_template_kwargs
    if (/qwen4/.test(state.name) && k?.enable_thinking === false && k.reasoning_effort !== 'off') return reply(res, 500, { error: { code: 500, message: 'Conflicting thinking' } })
    if (body.stream === false) {
      state.summaries.push(body)
      return reply(res, 200, { choices: [{ message: { content: 'RESUMO' + state.summaries.length }, finish_reason: 'stop' }] })
    }
    state.calls.push(body)
    state.next(body, res, state.calls.length, { prompt_tokens: tokens, completion_tokens: 5, total_tokens: tokens + 5 })
  }, port)
  return s
}
