// node --test falas.test.mjs : o plugin hx-falas.js reapresenta as falas do usuario depois de um resumo.
import assert from "node:assert"
import test from "node:test"
import { HxFalas } from "../wsl/lib/hx-falas.js"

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
  const manda = async (finish, overflow = false) => {
    const data = [fala(1, "x"), { info: { role: "assistant", finish, time: { created: 2 } }, parts: [] }, resumo(3)]
    const h = await HxFalas({ client: { session: { messages: async () => ({ data }) } } })
    const saida = { enabled: true }
    await h["experimental.compaction.autocontinue"]({ sessionID: "s", overflow }, saida)
    return saida.enabled
  }
  assert.deepEqual([await manda("stop"), await manda("tool-calls"), await manda("stop", true)], [false, true, true])
})
