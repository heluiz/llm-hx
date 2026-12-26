// Agente HX - OpenCode no modelo local: depois de um resumo automatico, o modelo recebe de novo o que o usuario
// escreveu antes dele, ao pe da letra. Sem isso, regra e decisao dependem do que o resumo lembrou de copiar, e cada
// resumo seguinte perde mais um pouco. As falas saem do historico completo da sessao, que o OpenCode nunca apaga.
import { falas, TITULO } from "./falas.mjs"

const doUsuario = (mensagens) => mensagens
  .filter((m) => m.info.role === "user")
  .map((m) => m.parts.filter((p) => p.type === "text" && !p.synthetic && !p.ignored).map((p) => p.text).join("\n"))

export const HxFalas = async ({ client }) => {
  const prontas = new Map()   // por resumo: o texto nao muda entre um pedido e outro, e o cache do servidor continua valendo
  return {
    // Resumo feito depois de uma resposta ja terminada: o OpenCode manda "continue" sozinho e o modelo, sem nada a
    // fazer, pensa ate o limite de saida. So continua quando a ultima resposta parou no meio (chamada de ferramenta).
    "experimental.compaction.autocontinue": async (input, output) => {
      try {
        const r = await client.session.messages({ path: { id: input.sessionID } })
        const ultima = r.data.findLast((m) => m.info.role === "assistant" && !m.info.summary)
        // mensagem mandada enquanto ele respondia ainda espera resposta: ai continua
        const esperando = ultima && doUsuario(r.data.filter((m) => m.info.time.created > ultima.info.time.created)).some((t) => t.trim())
        if (!input.overflow && ultima?.info.finish === "stop" && !esperando) output.enabled = false
      } catch { }   // na duvida, continua como o OpenCode faria
    },
    "experimental.chat.messages.transform": async (_, output) => {
      const resumo = output.messages.findLast((m) => m.info.role === "assistant" && m.info.summary === true)
      const parte = resumo?.parts.findLast((p) => p.type === "text")
      if (!parte) return
      // O raciocinio de como fazer o resumo ("preciso produzir um resumo...") voltava ao historico, e o modelo o imitava
      // em circulos ate acabar a resposta. Fica so o resumo.
      resumo.parts = resumo.parts.filter((p) => p.type !== "reasoning")
      if (!prontas.has(resumo.info.id)) {
        try {
          const r = await client.session.messages({ path: { id: resumo.info.sessionID } })
          const antes = r.data.filter((m) => m.info.time.created < resumo.info.time.created)
          prontas.set(resumo.info.id, falas(doUsuario(antes)))
        } catch {
          return   // sem as falas, vale o resumo sozinho
        }
      }
      parte.text += "\n\n" + TITULO + prontas.get(resumo.info.id)
    },
  }
}
