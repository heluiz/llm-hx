# Revisão da interface — 0.15

Revisão realizada em 15/11/2026, após concluir cobertura/evidências/reteste 0.14.
Objetivo: permitir escolher a ferramenta, seguir os passos e compreender limites
sem confundir planejamento, exemplo didático, histórico e validação real.

## Problemas encontrados e mudanças

| Problema | Resultado entregue |
|---|---|
| Muitas seções em uma página longa | Tela inicial por objetivo, menu agrupado e uma área visível por vez |
| Títulos genéricos | Nomes de tarefas: conversar, programar, analisar Python, mapear portas, verificar API |
| Orientação dispersa | Vinte áreas com uso, pré-requisito, limite, três passos e resultado esperado |
| Cabeçalhos, contas e SQLi misturados | Escolha inicial da modalidade e apenas seus campos/ações visíveis |
| Retestes de tipos diferentes no mesmo seletor | Oferece somente relatórios anteriores compatíveis com a modalidade |
| Dados salvos parecendo teste atual | Data e aviso explícito de histórico; portabilidade e disponibilidade atual não presumidas |
| Siglas e hashes como informação principal | Verificações com nomes legíveis; fontes, IDs e hashes preservados nos detalhes e exportações |
| Acesso privado pouco claro | Aviso verifica acesso real e orienta reabrir o atalho quando a chave expirou |
| Imagem/voz sugerindo operação dentro do painel | Ajuda indica aplicativos e pastas reais do kit; tela de serviços continua só observação |
| Capacidades futuras pouco diferenciadas | Página distingue disponível, atalhos externos e funções em desenvolvimento |

O modelo configurado como preferido do kit é identificado nos seletores, sem
mudar escolha, pesos ou tuning. O rótulo não afirma superioridade em toda tarefa.
A autorização de edição/testes/commits do Developer permanece; o botão agora diz
Executar tarefa autorizada, coerente com até três rodadas selecionadas.

## Verificação

Suíte de 116 testes aprovada; 137 arquivos instalados conferidos por SHA256.
Backup de 77 registros restaurado em nova pasta, preservando o estado ativo.

- Guia cobre as vinte áreas existentes; destinos de navegação e IDs de controles
  conferidos por teste. Nenhum controle sem rótulo encontrado no navegador.
- Apenas uma área principal visível; voltar no navegador conserva o formulário.
  Uma operação sintética continuou e concluiu ao mudar de área.
- Desktop e largura de 390 px conferidos. Menu recolhe na tela estreita e não
  houve rolagem horizontal na tela inicial/ajuda. Viewport padrão restaurado.
- Modalidades verificadas no navegador; mensagens específicas para URL ausente
  e segunda credencial ausente. Aprovações continuam explícitas e são limpas
  ao mudar a modalidade ou a credencial. Validação do servidor permanece.
- HTTP autenticado e matriz vulnerável/corrigida funcionaram em fixture própria.
  Dois acessos indevidos antes, duas recusas depois. Tokens sintéticos revogados,
  fixture encerrada e campos temporários limpos antes da entrega.
- Nenhuma biblioteca adicionada e nenhuma alteração de permissão ou política
  para tornar o uso mais simples. Inferência não é iniciada pela navegação.

A otimização foi de navegação/apresentação. O DOM e as execuções são preservados;
não foi realizado benchmark de velocidade ou consumo. Atualização periódica em
aba oculta continua pausada como antes. Não houve teste com usuários externos,
leitor de tela dedicado ou geração real de imagem/voz nesta revisão.
