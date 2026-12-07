# Regras do projeto (o agente lê isto em toda rodada)

## Sobre o projeto
- NinjaScript (C#) para o NinjaTrader 8: indicadores, estratégias, add-ons.
- Os arquivos seguem a MESMA estrutura da pasta Custom do NinjaTrader: `Indicators/`, `Strategies/`, `AddOns/`...
  Um arquivo com o mesmo caminho (ou o mesmo nome) de um que já existe no NinjaTrader substitui aquele na compilação.
- Referência (só leitura): a cópia da pasta Custom deste PC fica em `/opt/agente-hx-extras/nt8/custom`.
  Os arquivos que começam com `@` são do próprio NinjaTrader (ex.: `Indicators/@SMA.cs`): bons exemplos da API.

## Como saber se está certo
- `bash verificar.sh` roda o `nt8-compilar`: compila este projeto junto com a cópia do NinjaTrader
  (C# 12, .NET Framework 4.8), como o NinjaTrader faz. Precisa terminar sem erro. É assim que o loop decide se a tarefa passou.
- Erro apontado em `NinjaTrader/...` quase sempre é efeito do seu código (nome repetido, namespace novo, membro removido).
- Não há testes automáticos de NinjaScript: descreva em `PROGRESS.md` como conferir no gráfico.

## Jeito de trabalhar
- Namespace igual ao do NinjaTrader: `NinjaTrader.NinjaScript.Indicators` (ou `.Strategies`, `.AddOns`...).
  Não crie namespaces novos dentro deles (ex.: `...Indicators.HX`): isso quebra outros arquivos.
- Antes de escolher o nome de uma classe, confira que não existe:
  `grep -rl "class NomeDaClasse" /opt/agente-hx-extras/nt8/custom`.
- Indicador que outro script vai chamar precisa da região `#region NinjaScript generated code` no fim do arquivo
  (copie a de `@SMA.cs` trocando o nome e os parâmetros). O NinjaTrader refaz essa região quando compila.
- Só o que o NinjaTrader já tem: nada de pacotes NuGet ou DLLs novas.
- Mudanças pequenas e só na tarefa da rodada. Não apague nem renomeie arquivos que não fazem parte da tarefa.
- Comentários curtos, em português.
