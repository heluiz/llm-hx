// Agente HX - OpenCode no modelo local: depois de um resumo automatico, o modelo recebe de novo o que o usuario
// escreveu antes dele, ao pe da letra. Sem isso, regra e decisao dependem do que o resumo lembrou de copiar, e cada
// resumo seguinte perde mais um pouco. As falas saem do historico completo da sessao, que o OpenCode nunca apaga.
const TOTAL = 8000   // caracteres somados (~2 mil tokens de texto comum)
const FALA = 1500    // fala maior que isto costuma ser material colado: fica so o comeco

// sem export: o OpenCode trata toda funcao exportada como plugin
function falas(mensagens) {
  const todas = mensagens
    .filter((m) => m.info.role === "user")
    .map((m) => m.parts.filter((p) => p.type === "text" && !p.synthetic && !p.ignored).map((p) => p.text).join("\n").trim())
    .filter(Boolean)
    .map((t, i) => (t.length <= (i === 0 ? 4000 : FALA) ? t : t.slice(0, 300) + " [...]"))
  // cabe a primeira (o pedido) e, da mais nova para a mais antiga, o que couber; se mudou de ideia, a nova esta la
  let resta = TOTAL - (todas[0]?.length ?? 0)
  const novas = []
  for (const t of todas.slice(1).reverse()) {
    if (t.length > resta) continue
    resta -= t.length
    novas.unshift(t)
  }
  return [...todas.slice(0, 1), ...novas].map((t) => "- " + t.replaceAll("\n", "\n  ")).join("\n")
}

export const HxFalas = async ({ client }) => {
  const prontas = new Map()   // por resumo: o texto nao muda entre um pedido e outro, e o cache do servidor continua valendo
  return {
    // Resumo feito depois de uma resposta ja terminada: o OpenCode manda "continue" sozinho e o modelo, sem nada a
    // fazer, pensa ate o limite de saida. So continua quando a ultima resposta parou no meio (chamada de ferramenta).
    "experimental.compaction.autocontinue": async (input, output) => {
      try {
        const r = await client.session.messages({ path: { id: input.sessionID } })
        const ultima = r.data.findLast((m) => m.info.role === "assistant" && !m.info.summary)
        if (!input.overflow && ultima?.info.finish === "stop") output.enabled = false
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
          prontas.set(resumo.info.id, falas(antes))
        } catch {
          return   // sem as falas, vale o resumo sozinho
        }
      }
      parte.text += "\n\n## O que o usuario escreveu antes deste resumo, ao pe da letra, em ordem (se houver conflito, vale o mais novo)\n" + prontas.get(resumo.info.id)
    },
  }
}
