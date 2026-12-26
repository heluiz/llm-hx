// Agente HX - gancho do Qwen Code (PreCompact, SessionStart e, no modo sozinho, Stop), configurado em lib/agentes.sh.
// Stop: o modelo local as vezes diz "vou implementar agora" sem chamar ferramenta, e o programa encerra a rodada.
// O resumo automatico troca o historico inteiro pelo que o modelo escrever. Medido em 26/12/2026: com a pergunta ainda
// aberta, o modelo local respondeu a ela em vez de resumir, e a conversa toda virou aquela frase. Aqui: antes do resumo,
// a ordem de so resumir; depois dele (e ao retomar), as falas do usuario e, se o resumo saiu errado, o ultimo que prestou.
import { existsSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { falas, TITULO } from "./falas.mjs"

const texto = (m) => (m?.parts ?? []).map((p) => p.text ?? "").join("\n")
try {
  const e = JSON.parse(readFileSync(0, "utf8"))
  if (e.hook_event_name === "PreCompact") {
    console.log("NAO responda ao usuario e NAO continue a tarefa agora: a sua saida substitui a conversa inteira. Escreva somente o " +
      "<state_snapshot> completo, em portugues, com TODAS as mensagens do usuario. Copie ao pe da letra regras, decisoes e o motivo " +
      "delas, nomes, numeros, prazos, arquivos criados e pendencias. Se algo mudou, vale o mais novo.")
  } else if (e.hook_event_name === "Stop") {
    const pedido = process.env.AGENTE_HX_PEDIDO
    if (pedido && !existsSync(join(dirname(pedido), "CONCLUIDA"))) console.log(JSON.stringify({ decision: "block", reason:
      "A tarefa ainda nao foi confirmada. Se falta trabalho, continue AGORA chamando a ferramenta, sem anunciar. Se esta pronta e " +
      "`bash verificar.sh` passou, crie .agente/CONCLUIDA. Se nao da para terminar, escreva o motivo em PROGRESS.md e encerre." }))
  } else {
    let linhas = []
    try { linhas = readFileSync(e.transcript_path, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l)) } catch { }
    const resumos = linhas.filter((l) => l.subtype === "chat_compression")
      .map((l) => texto(l.systemPayload?.compressedHistory?.[0]))
    if (e.source !== "compact" && !resumos.length) process.exit(0)   // retomou uma conversa que nunca foi resumida
    // ao retomar, so ate o ultimo resumo: o resto esta no historico, e o texto igual ao de antes aproveita o cache do servidor
    if (e.source !== "compact") linhas = linhas.slice(0, linhas.findLastIndex((l) => l.subtype === "chat_compression"))
    const ditas = linhas.filter((l) => l.type === "user" && !l.subtype).map((l) => texto(l.message))
    // modo sozinho: nao grava a conversa; o pedido da rodada esta num arquivo
    if (!ditas.length && process.env.AGENTE_HX_PEDIDO) ditas.push(readFileSync(process.env.AGENTE_HX_PEDIDO, "utf8"))
    if (ditas.length) console.log(TITULO + falas(ditas))
    const bom = resumos.findLast((r) => r.includes("<state_snapshot>"))
    if (bom && !resumos.at(-1).includes("<state_snapshot>")) console.log("\n## Resumo anterior (o ultimo saiu incompleto)\n" + bom.slice(0, 8000))
  }
} catch (erro) { console.error(String(erro)) }   // sem o gancho, vale o resumo sozinho
