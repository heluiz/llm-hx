/** @jsxImportSource @opentui/solid */
// OpenCode (interface): mostra ao lado do pedido o modelo que respondeu de verdade, a cota do OpenRouter,
// a troca para o modelo local, o motivo de uma espera e o uso de resumo. So le o estado da ponte do LLM-HX.
// Na conversa so local (AGENTE_HX_LOCAL), le o proprio llama-server: contexto, velocidade e se ele esta no ar.
import { Show, createSignal } from "solid-js"

const url = process.env.AGENTE_HX_ROTA
const token = process.env.OPENROUTER_API_KEY
const local = process.env.AGENTE_HX_LOCAL
const short = (text: string, size: number) => (text.length > size ? text.slice(0, size - 3) + "..." : text)

const thousands = (n: number) => (n / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " mil"

const tuiLocal = (api: any) => {
  const [state, setState] = createSignal<any>({ text: "conectando ao modelo..." })
  let before: any
  let speed = 0
  const read = async () => {
    try {
      const response = await fetch(local + "/slots", { signal: AbortSignal.timeout(3000) })
      const slot: any = (await response.json())[0]
      const made = slot.next_token?.[0]?.n_decoded ?? 0
      const now = Date.now()
      if (before && before.task === slot.id_task && made > before.made) speed = ((made - before.made) * 1000) / (now - before.now)
      before = { task: slot.id_task, made, now }
      const used = (slot.n_prompt_tokens ?? 0) + made
      setState({
        on: true,
        used: `${thousands(used)} de ${thousands(slot.n_ctx)} (${Math.round((used * 100) / slot.n_ctx)}%)`,
        doing: !slot.is_processing ? "pronto" : made === 0 ? "lendo o contexto" : `escrevendo${speed ? ` a ${Math.round(speed)} tok/s` : ""}`,
      })
    } catch {
      if (state().on !== false) api.ui.toast({ variant: "warning", title: "LLM-HX", duration: 8000,
        message: "O modelo local saiu do ar (pausa do pregao, pausado ou desligado). A conversa esta salva: espere ele voltar e mande de novo." })
      setState({ on: false, text: "modelo fora do ar" })
    }
  }
  const timer = setInterval(read, 2000)
  api.lifecycle.onDispose(() => clearInterval(timer))
  read()
  const color = () => (state().on === false ? api.theme.current.warning : api.theme.current.textMuted)
  const line = () => (state().on ? `${state().used} | ${state().doing}` : state().text)
  const summaries = (id: string) => api.state.session.messages(id).filter((m: any) => m.role === "assistant" && m.summary).length
  api.slots.register({
    order: 50,
    slots: {
      session_prompt_right: () => <text fg={color()}>{line()}</text>,
      home_prompt_right: () => <text fg={color()}>{state().on ? "modelo local pronto" : state().text}</text>,
      sidebar_content: (_: any, props: any) => (
        <box>
          <text fg={api.theme.current.text}><b>LLM-HX (so local)</b></text>
          <text fg={color()}>{state().on ? state().used : state().text}</text>
          <Show when={state().on}><text fg={api.theme.current.textMuted}>{state().doing}</text></Show>
          <text fg={api.theme.current.textMuted}>{`Resumos feitos: ${summaries(props.session_id)}`}</text>
        </box>
      ),
    },
  })
}

const tui = async (api: any) => {
  if (local) return tuiLocal(api)
  if (!url || !token) return
  const [state, setState] = createSignal<any>()
  let last = -1
  let mode = "nuvem"
  let cost = false
  let low = false
  const read = async () => {
    try {
      const response = await fetch(url + "/hx/status", {
        headers: { authorization: "Bearer " + token },
        signal: AbortSignal.timeout(3000),
      })
      const next: any = await response.json()
      if (next.seq === last) return
      last = next.seq
      setState(next)
      const toast = (variant: string, message: string) => api.ui.toast({ variant, title: "LLM-HX", message, duration: 8000 })
      if (next.modo !== mode) {
        if (next.modo === "aguardando") toast("warning", next.texto + ". Esc cancela o pedido.")
        if (next.modo === "local") toast("info", next.texto + ". A conversa fica local ate fechar a janela.")
        if (next.modo === "resumindo") toast("info", next.texto)
        mode = next.modo
      }
      if (next.texto.startsWith("ATENCAO") && !cost) toast("error", next.texto)
      cost = next.texto.startsWith("ATENCAO")
      if (next.modo === "nuvem" && next.cota && next.cota.restam > 0 && next.cota.restam <= 5 && !low) {
        low = true
        toast("warning", `Restam ${next.cota.restam} pedidos gratuitos hoje. Depois a conversa segue no modelo local.`)
      }
    } catch {}
  }
  const timer = setInterval(read, 1500)
  api.lifecycle.onDispose(() => clearInterval(timer))
  read()

  const color = () => {
    const theme = api.theme.current
    const now = state()?.modo
    return now === "local" ? theme.success : now === "nuvem" ? theme.textMuted : theme.warning
  }
  const line = () => {
    const now = state()
    if (now.modo === "nuvem") return short(now.texto.replace(" (OpenRouter gratuito)", ""), 34) + (now.cota ? ` | cota ${now.cota.restam}/${now.cota.limite}` : "")
    if (now.modo === "local") return "LOCAL " + short(now.modelo || "em espera", 28) + (now.resumo ? " | resumo" : "")
    return short(now.texto, 46)
  }
  api.slots.register({
    order: 50,
    slots: {
      session_prompt_right: () => <Show when={state()}><text fg={color()}>{line()}</text></Show>,
      home_prompt_right: () => <Show when={state()}><text fg={color()}>{line()}</text></Show>,
      sidebar_content: () => (
        <Show when={state()}>
          <box>
            <text fg={api.theme.current.text}><b>LLM-HX</b></text>
            <text fg={color()}>{state().texto}</text>
            <Show when={state().cota}>
              <text fg={api.theme.current.textMuted}>{`Cota do dia: restam ${state().cota.restam} de ${state().cota.limite} (renova as 21:00)`}</text>
            </Show>
          </box>
        </Show>
      ),
    },
  })
}

export default { id: "llm-hx-status", tui }
