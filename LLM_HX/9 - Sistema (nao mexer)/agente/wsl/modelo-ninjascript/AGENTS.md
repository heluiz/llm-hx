# Regras do projeto (o agente lê isto em toda rodada)

## Sobre o projeto
- NinjaScript (C#) para o NinjaTrader 8: indicadores, estratégias, add-ons.
- Os arquivos seguem a MESMA estrutura da pasta Custom do NinjaTrader: `Indicators/`, `Strategies/`, `AddOns/`...
  Um arquivo com o mesmo caminho (ou o mesmo nome) de um que já existe no NinjaTrader substitui aquele na compilação.
- Referência (só leitura): a cópia da pasta Custom deste PC fica em `/opt/agente-hx-extras/nt8/custom`.
  Os arquivos que começam com `@` são do próprio NinjaTrader (ex.: `Indicators/@SMA.cs`): bons exemplos da API.
  Leia lá mesmo; não copie esses arquivos para o projeto.

## Como saber se está certo
- `bash verificar.sh` roda o `nt8-compilar`: compila este projeto junto com a cópia do NinjaTrader
  (C# 12, .NET Framework 4.8), como o NinjaTrader faz. Precisa terminar sem erro. É assim que o loop decide se a tarefa passou.
- Erro apontado em `NinjaTrader/...` quase sempre é efeito do seu código (nome repetido, namespace novo, membro removido).
- Compilar NÃO prova que funciona, e não há testes automáticos de NinjaScript: descreva em `PROGRESS.md` como conferir no gráfico.

## O que compila e quebra no gráfico (confira um por um antes de encerrar)
- Antes de escrever, leia o `@*.cs` mais parecido e siga a estrutura dele: faixas = `Indicators/@Bollinger.cs`; cruzamento =
  `Strategies/@SampleMACrossOver.cs`; mais de uma série = `Strategies/@SampleMultiTimeFrame.cs`.
- Série de um plot é `public Series<double> Nome => Values[n];` (`[Browsable(false)]` e `[XmlIgnore]`), com n na ordem dos `AddPlot`.
  `{ get; set; }` fica nula e dá erro na primeira barra. `new Series<double>(this)` não aparece no gráfico.
- Parâmetro: `[Range(mínimo, máximo), NinjaScriptProperty]`, `[Display(...)]` e `{ get; set; }` simples. Nada de plot, cor ou barra no `set`.
- `State.SetDefaults`: só valores padrão e `AddPlot`. `State.Configure`: `AddDataSeries` (só se a SPEC pedir outra série) e
  `SetStopLoss`/`SetProfitTarget`. `State.DataLoaded`: criar os indicadores (`sma = SMA(Periodo);`).
- `SMA`, `StdDev` e parecidos NÃO ficam vazios no começo: devolvem conta parcial desde a primeira barra. Se a SPEC pede para esperar
  `Periodo` barras, comece o `OnBarUpdate` com `if (CurrentBar < Periodo - 1) return;`, no indicador e na estratégia que o usa.
- Estratégia: traduza cada frase da SPEC em uma condição. "Alcança a média" vindo de
  baixo é `Close[0] >= media[0]`, não `CrossBelow` nem `CrossAbove` (que não disparam se o preço só encosta ou já está acima).
  Em `CrossAbove`/`CrossBelow` passe a série inteira (`faixa.Inferior`), sem `[0]`: com `[0]` a barra anterior é comparada com o valor de hoje.
  O último número é quantas barras olhar para trás: use `1` (cruzou agora). Nunca `0`: não olha barra nenhuma.
  Não acrescente condição que a SPEC não pede: ela pode impedir toda entrada.
  Para saber se está comprado use `Position.MarketPosition`. Não guarde isso num `bool` seu: o stop fecha a posição sem avisar o `bool`.
- Stop e alvo: `SetStopLoss(CalculationMode.Ticks, StopTicks)` vale para toda entrada. Na forma com texto na frente, o texto é o nome do
  sinal de entrada: `SetStopLoss("Compra", ...)` só protege `EnterLong("Compra")`; com `EnterLong()` a posição fica SEM stop.

## Jeito de trabalhar
- Namespace igual ao do NinjaTrader: `NinjaTrader.NinjaScript.Indicators` (ou `.Strategies`, `.AddOns`...).
  Não crie namespaces novos dentro deles (ex.: `...Indicators.HX`): isso quebra outros arquivos.
- Antes de escolher o nome de uma classe, confira que não existe:
  `grep -rl "class NomeDaClasse" /opt/agente-hx-extras/nt8/custom`.
- Indicador que outro script vai chamar precisa da região `#region NinjaScript generated code` no fim do arquivo
  (copie a de `@SMA.cs` trocando o nome e os parâmetros). O NinjaTrader refaz essa região quando compila,
  com os parâmetros na ordem em que as propriedades aparecem no arquivo: use essa mesma ordem na região e em quem chama.
- Só o que o NinjaTrader já tem: nada de pacotes NuGet ou DLLs novas.
- Mudanças pequenas e só na tarefa da rodada. Não apague nem renomeie arquivos que não fazem parte da tarefa.
- Comentários curtos, em português.
