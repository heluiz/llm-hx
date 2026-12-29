// node --test falas.test.mjs : as falas do usuario voltam depois de um resumo (OpenCode: hx-falas.js; Qwen Code: qwen-falas.mjs).
import assert from "node:assert"
import { execFileSync } from "node:child_process"
import { mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import test, { after } from "node:test"
import { fileURLToPath } from "node:url"
import { HxFalas } from "../wsl/lib/hx-falas.js"

const TMP = mkdtempSync(join(tmpdir(), "hx-falas-"))
after(() => rmSync(TMP, { recursive: true }))
const fala = (t, text, extra = {}) => ({ info: { role: "user", time: { created: t } }, parts: [{ type: "text", text, ...extra }] })
const resumo = (t) => ({ info: { id: "r" + t, sessionID: "s", role: "assistant", summary: true, time: { created: t } }, parts: [{ type: "reasoning", text: "preciso resumir" }, { type: "text", text: "RESUMO" }] })
const roda = async (historico, visiveis, falha) => {
  let buscas = 0
  const client = { session: { messages: async () => { buscas++; if (falha) throw new Error("x"); return { data: historico } } } }
  const h = (await HxFalas({ client }))["experimental.chat.messages.transform"]
  const textos = []
  for (let i = 0; i < 2; i++) {
    const messages = structuredClone(visiveis)
    await h({}, { messages })
    assert.ok(!messages[0].parts.some((p) => p.type === "reasoning"), "o raciocinio do resumo nao volta ao modelo")
    textos.push(messages[0].parts[0].text)
  }
  assert.equal(textos[0], textos[1], "o texto precisa ser igual entre pedidos (cache do servidor)")
  return { texto: textos[0], buscas }
}

test("falas de antes do ultimo resumo voltam ao pe da letra, na ordem, mesmo depois de dois resumos", async () => {
  const r = await roda([fala(1, "contrato HXZ-4871\nuse 37 itens"), resumo(2), fala(3, "agora 41 itens"), fala(4, "Continue", { synthetic: true }), resumo(5), fala(6, "depois")], [resumo(5), fala(6, "depois")])
  assert.match(r.texto, /^RESUMO[\s\S]*HXZ-4871\n  use 37 itens\n- agora 41 itens$/)
  assert.equal(r.buscas, 1)
})
test("material colado entra cortado e o total tem teto; o primeiro pedido e as falas novas ficam", async () => {
  const h = [fala(0, "PEDIDO")]
  for (let i = 1; i < 60; i++) h.push(fala(i, `lote${i} ` + "9".repeat(18000)))
  h.push(fala(60, "prazo 14 de marco"))
  const { texto } = await roda([...h, resumo(99)], [resumo(99)])
  assert.ok(texto.length < 9000 && /- PEDIDO/.test(texto) && /14 de marco$/.test(texto) && /lote59 /.test(texto) && !/lote1 /.test(texto))
})
test("sem resumo, ou se o historico falhar, nada muda", async () => {
  assert.equal((await roda([], [fala(1, "oi")])).texto, "oi")
  assert.equal((await roda([], [resumo(1)], true)).texto, "RESUMO")
})
test("resumo depois de resposta terminada nao manda continuar; no meio do trabalho, sim", async () => {
  const manda = async (finish, overflow = false, ...depois) => {
    const data = [fala(1, "x"), { info: { role: "assistant", finish, time: { created: 2 } }, parts: [] }, ...depois, resumo(4)]
    const h = await HxFalas({ client: { session: { messages: async () => ({ data }) } } })
    const saida = { enabled: true }
    await h["experimental.compaction.autocontinue"]({ sessionID: "s", overflow }, saida)
    return saida.enabled
  }
  assert.deepEqual([await manda("stop"), await manda("tool-calls"), await manda("stop", true)], [false, true, true])
  assert.equal(await manda("stop", false, fala(3, "e mais isto")), true, "mensagem na fila ainda espera resposta")
  assert.equal(await manda("stop", false, fala(3, "Continue", { synthetic: true })), false)
})

const gancho = (entrada, linhas = [], env = {}) => {
  const pasta = mkdtempSync(join(TMP, "c"))
  writeFileSync(join(pasta, "c.jsonl"), linhas.map((l) => JSON.stringify(l)).join("\n"))
  return execFileSync("node", [fileURLToPath(new URL("../wsl/lib/qwen-falas.mjs", import.meta.url))],
    { input: JSON.stringify({ transcript_path: join(pasta, "c.jsonl"), ...entrada }), env: { ...process.env, ...env }, encoding: "utf8" })
}
const dito = (text) => ({ type: "user", message: { role: "user", parts: [{ text }] } })
const compactou = (text) => ({ type: "system", subtype: "chat_compression", systemPayload: { compressedHistory: [{ role: "user", parts: [{ text }] }] } })
const depois = { hook_event_name: "SessionStart", source: "compact" }

test("Qwen Code: se o modelo respondeu em vez de resumir, voltam as falas e o ultimo resumo que prestou", () => {
  const s = gancho(depois, [dito("contrato HXZ-4871"), compactou("<state_snapshot>criei paginas.py</state_snapshot>"), dito("agora 41 itens"), compactou("Servico mapa caiu.")])
  assert.match(s, /contrato HXZ-4871\n- agora 41 itens/)
  assert.match(s, /criei paginas\.py/)
})
test("Qwen Code: resumo bom nao e repetido; retomar conversa nunca resumida nao acrescenta nada", () => {
  const s = gancho(depois, [dito("contrato"), compactou("<state_snapshot>x</state_snapshot>")])
  assert.ok(s.includes("- contrato") && !s.includes("state_snapshot"))
  assert.equal(gancho({ ...depois, source: "resume" }, [dito("oi")]), "")
  const antes = [dito("contrato"), dito("pergunta aberta")]
  assert.equal(gancho({ ...depois, source: "resume" }, [...antes, compactou("<state_snapshot>x"), dito("nova")]), gancho(depois, antes))
})
test("Qwen Code sozinho: nao encerra sem confirmar a tarefa; na conversa e depois de confirmada, encerra", () => {
  const para = { hook_event_name: "Stop" }, AGENTE_HX_PEDIDO = join(TMP, "prompt.md")
  assert.equal(JSON.parse(gancho(para, [], { AGENTE_HX_PEDIDO })).decision, "block")
  assert.equal(gancho(para, [], { AGENTE_HX_PEDIDO: "" }), "")
  writeFileSync(join(TMP, "CONCLUIDA"), "T01")
  assert.equal(gancho(para, [], { AGENTE_HX_PEDIDO }), "")
})
test("Qwen Code: antes do resumo manda so resumir; no modo sozinho volta o pedido da rodada", () => {
  assert.match(gancho({ hook_event_name: "PreCompact" }), /NAO responda[\s\S]*state_snapshot/)
  const arq = join(TMP, "rodada.md")
  writeFileSync(arq, "faca a T01")
  assert.match(gancho({ ...depois, transcript_path: "" }, [], { AGENTE_HX_PEDIDO: arq }), /- faca a T01/)
  writeFileSync(arq, "regras ".repeat(800) + "\nfaca a T02")   // com notas e log de falha o pedido passa de 4 mil caracteres
  assert.match(gancho({ ...depois, transcript_path: "" }, [], { AGENTE_HX_PEDIDO: arq, AGENTE_HX_RODADA: "1-1" }), /faca a T02/)
})
