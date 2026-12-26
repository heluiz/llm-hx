// Agente HX - as falas do usuario que voltam ao pe da letra depois de um resumo (OpenCode: hx-falas.js; Qwen Code: qwen-falas.mjs).
const TOTAL = 8000   // caracteres somados (~2 mil tokens de texto comum)
const FALA = 1500    // fala maior que isto costuma ser material colado: fica so o comeco
const PEDIDO = process.env.AGENTE_HX_RODADA ? 14000 : 4000   // a primeira fala e o pedido; no modo sozinho leva junto notas e log de falha
export const TITULO = "## O que o usuario escreveu antes deste resumo, ao pe da letra, em ordem (se houver conflito, vale o mais novo)\n"

export function falas(textos) {
  const todas = textos
    .map((t) => t.trim())
    .filter(Boolean)
    .map((t, i) => (t.length <= (i === 0 ? PEDIDO : FALA) ? t : t.slice(0, 300) + " [...]"))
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
