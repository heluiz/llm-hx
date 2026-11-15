# Pesquisa com Playwright — incremento 0.8

Na tela Pesquisa, escolha um projeto e uma URL pública HTTPS e autorize a leitura.
Abra o painel pelo `ABRIR-CONTROLES-WINDOWS.bat`: a pesquisa no Windows exige a
mesma chave privada dos controles, além da sessão local e aprovação da operação.
Interromper leitura cancela o pedido e solicita encerramento dos recursos próprios.

O painel reutiliza o Microsoft Edge instalado, com `playwright-core` 1.65.1. Não
baixa navegadores nem usa seu perfil, contas, extensões ou senhas. Cada leitura
cria um navegador/contexto descartável, headless, com sandbox Chromium habilitado
e GPU desabilitada. JavaScript da página, service workers, downloads, permissões,
subframes e recursos adicionais ficam bloqueados. Só a navegação GET do documento
principal é permitida. Sites dependentes de scripts, login, CAPTCHA ou recursos
externos podem não funcionar; não há contorno dessas restrições.

## Escopo e rede

A autorização contém URLs exatas, sem parâmetros, credenciais, portas alternativas
ou IPs literais. Fragmentos e barra final são normalizados. Redirecionamentos só
podem levar a outra página da lista aprovada. Seguir links encontrados exige nova
autorização; o agente não amplia a lista sozinho.

O DNS deve devolver somente IPv4 públicos. Endereços privados, loopback, link-local,
faixas especiais e destinos sem IPv4 público são recusados. O navegador usa um
proxy CONNECT local autenticado, limitado aos hosts aprovados na porta 443. O proxy
conecta aos IPv4 já verificados, sem resolver o nome novamente. TLS continua sendo
validado pelo navegador; não se ignora erro de certificado. Não há fallback direto.

Limites: uma leitura ativa, 25 s por operação, 12 conexões e 6 MiB de tráfego de
túnel. O limite de tráfego não é limite de memória descomprimida. A captura contém
até 12.000 caracteres de texto e dez referências. É leitura de documentação em
perfil separado, **não uma VM nem um sandbox para malware**. Políticas de empresa
do Edge e programas locais do mesmo usuário permanecem fora desse controle.

## Evidência e recuperação

`C:\LLM\HX-state\research\<id>.json` registra projeto, aprovação, URL, título,
trecho, SHA256 do texto capturado, navegador e contadores de rede. O hash não é do
HTML completo nem prova autenticidade ou segurança. Trechos limitados são indicados.
A tela mostra até vinte registros do projeto, inclusive erros e interrupções.

No reinício, uma leitura cujo controlador comprovadamente terminou é marcada
interrompida, preservando o registro anterior. Não há releitura automática. O
cancelamento normal fecha apenas o contexto/navegador e o proxy criados pelo painel.
Queda abrupta do sistema não fornece garantia de limpeza instantânea de todos os
processos/arquivos temporários do navegador; processos sem identidade não são mortos.

`node scripts/verify-browser.mjs` faz uma leitura real da documentação oficial do
Playwright e registra evidência no projeto demonstrativo indicado. Os testes Node
normais usam fixtures e não abrem navegador nem acessam sites externos.

Referências de implementação: [contextos separados](https://playwright.dev/docs/browser-contexts),
[Chrome/Edge existentes](https://playwright.dev/docs/browsers#google-chrome--microsoft-edge)
e [comportamento de proxy do Chromium](https://chromium.googlesource.com/chromium/src/+/HEAD/net/docs/proxy.md).

Na versão 0.10, CDP Fetch intercepta cada salto de redirecionamento antes do
envio. A fixture real `npm run verify-browser-redirects` confirma que um destino
fora da lista não recebe a requisição e que um destino aprovado funciona.
