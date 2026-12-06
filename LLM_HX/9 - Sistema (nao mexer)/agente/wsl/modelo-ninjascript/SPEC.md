# Especificação — (nome do projeto NinjaScript)

> Este é o arquivo mais importante. O agente não pode te perguntar nada no meio do caminho,
> então tudo o que ele precisa saber tem que estar aqui. Seja específico.

## Objetivo
Em 2 ou 3 frases: o que o indicador/estratégia faz, em que gráfico e para quê.

## O que precisa ter
- Regra 1 (ex.: plotar a média de 20 períodos do fechamento, em laranja)
- Regra 2 (ex.: pintar a barra de verde quando fechar acima da média)
- Parâmetros visíveis na janela do NinjaTrader (nome, padrão, mínimo)

## O que NÃO fazer
- (ex.: não mandar ordens; só desenhar no gráfico)
- (ex.: não mexer nos arquivos que já existem no NinjaTrader)

## Onde fica cada arquivo
- (ex.: `Indicators/HX/MeuIndicadorHX.cs`, classe `MeuIndicadorHX` no namespace `NinjaTrader.NinjaScript.Indicators`)

## Como saber que está pronto
- `bash verificar.sh` (nt8-compilar) termina sem erro.
- (o que você vai conferir no gráfico)
