# HX Security — versão 0.19

O painel separa triagem estática, inventário, auditoria web/API, CVEs candidatas e
validação sintética. Cada operação usa sessão, chave Windows e política do projeto.
A autorização identifica responsável, janela e ativos; IP privado não prova propriedade.

## Código Python

AST sem executar o projeto: seis regras, até 300 arquivos de 128 KiB, 2 MiB totais
e 200 indícios. Reteste compara arquivo/linha/regra/CWE; mudar linha ou cobertura
pode ocultar um indício. Relatórios e hashes mantidos em C:\LLM\HX-state\security.

## Rede e serviços

Modo simples: até oito IPv4 públicos, privados ou loopback exatos e dezesseis portas TCP,
connect sem DNS, CIDR, UDP, identificação de SO ou exploração, até 20 s por host.
Modo serviços: aprovação adicional, um IP e quatro portas, -sV --version-light,
até 45 s por host. Envia mensagens de protocolo; reserve uma janela apropriada.
Usa base script.db vazia própria via --datadir, desativando inclusive scripts NSE
de versão normalmente selecionados por -sV. O Nmap real confirmou zero scripts.
Não aceita flags arbitrárias. A taxa do levantamento TCP não limita com exatidão
todas as sondagens internas de versão. XML limitado, sem DTD/entidades/resolvedores;
resultados devem pertencer ao escopo. Produto, versão, CPE e SHA256 preservados.
Interromper cancela o scanner próprio; queda forçada pode deixá-lo até seu timeout.

## CVEs candidatas

Selecione CPE efetivamente detectado e autorize seu envio ao NVD. Somente CPE sai
da máquina; não envia IP, projeto ou credenciais. Exige produto e versão exatos
em formato suportado, sem adivinhar. NVD API 2.0 com cpeName/isVulnerable: até vinte
resultados, três CPEs por inventário, 6,5 s entre consultas novas, cache de 24 h.
Registra total, truncamento, fonte, data, hash e CVSS disponível. Falhas de API,
internet e cache são explícitas. Copia o inventário anterior antes de acrescentar
resultados. Reabrir o mesmo CPE preserva a consulta histórica; um inventário novo
permite nova consulta, respeitando o cache. Backports, banners falsos e condições de configuração exigem revisão;
associação CPE/CVE não confirma exploração nem ausência de outras vulnerabilidades.

## Auditoria web/API

Na área Verificar uma API ou site, escolha Cabeçalhos e configuração HTTP,
carregue os projetos, escolha um e informe até duas
URLs públicas ou privadas da mesma origem e a autorização. Até seis GETs, incluindo duas
origens .invalid para verificar reflexão CORS com credenciais. Sem cookies ou
Authorization por padrão; Bearer opcional exige o cofre e autorização própria.
Sem formulários, parâmetros, descoberta de caminhos ou redirects.
Aceita domínio DNS ou IPv4, público ou privado, escolhido pelo operador. Recusa
o próprio painel em loopback. A mesma porta em um destino remoto é permitida. Resolve DNS para IPv4 uma vez por auditoria e fixa
o endereço durante os GETs, preservando Host e nome/certificado HTTPS. Destinos
resolvidos ficam no relatório/HTML/PDF. Sem pesquisa automática de outros alvos.
TLS sempre validado. Limites:
256 KiB por resposta, 16 KiB de cabeçalhos, três segundos por GET e 35 s por operação.
GET pode causar efeitos em aplicações mal implementadas: confirme o escopo.
Verifica CSP/enquadramento em HTML, nosniff, HSTS em HTTPS, atributos de cookies e
CORS. Não guarda corpos nem nomes/valores de cookies: apenas hashes, status e
cabeçalhos selecionados. Ausência de cabeçalho é observação, não prova de exploração.
Em modo autenticado, omite também valores de cabeçalhos para impedir vazamento
por respostas que ecoem o token. CORS com Bearer enviado manualmente não prova
roubo de credencial por um navegador externo.
Reteste exige mesmo projeto/URLs/IDs de credenciais; conta repetidos, novos e não observados sem
certificar correção completa.

## Bearer e matriz de acesso declarada

Em Credenciais de auditoria, selecione projeto, rótulo e prefixo de destino antes
de guardar o token sem o texto `Bearer `. DPAPI CurrentUser cifra o segredo no
perfil Windows; a entropia associa ID, projeto e prefixo. A API retorna somente
metadados, sem rota para abrir o token. Outros processos do mesmo usuário Windows
não são isolados por DPAPI: não constitui cofre contra comprometimento da conta.
Não enviar tokens em prompts, autorizações, URLs, rótulos ou logs.

Domínio ou IPv4 público/privado exato, origem e caminho delimitados. Sem query/fragmentos,
usuário/senha ou escapes de caminho. HTTPS validado é obrigatório fora de 127/8;
HTTP loopback atende laboratório próprio. Sem cookies, login, renovação ou refresh.
A política `authenticated-audit` e a aprovação da ação são adicionais a `web-audit`.

Na modalidade de cabeçalhos, escolha a credencial A e aprove seu uso. Em
Acesso entre duas contas, informe duas
URLs JSON distintas, duas credenciais diferentes, chave do identificador na raiz
e dois identificadores de objetos próprios. A declaração é: A acessa apenas A;
B acessa apenas B. Até quatro GETs: controles A/A e B/B, depois A/B e B/A. Controles
precisam responder 2xx, identificadores esperados e hashes distintos. Sem controle
válido, para após duas requisições como inconclusivo. Corpo cruzado com marcador
e hash iguais aos do titular demonstra acesso contrário à matriz, mesmo sob 403.
401/403/404 sem marcador indicam recusa; outras respostas são inconclusivas.
Não descobre objetos, contas ou papéis. Respostas variáveis podem exigir revisão.

Reteste conserva projeto, URLs ordenadas, credenciais, chave e objetos esperados.
Relatório privado guarda IDs, contexto de autenticação, status e hashes, sem
corpos ou tokens. Não atesta a autorização de outros objetos ou usuários.
Revogar interrompe a auditoria ativa e bloqueia novo uso no painel, mantendo o
registro cifrado e o horário. Para invalidar o token fora do HX, revogue também
no emissor. Backup de estado exclui o cofre e a chave Windows.

## Validação controlada pronta para uso

Selecione Demonstração SQLi em laboratório, escolha projeto, marque a aprovação
e clique Validar falha e correção
no laboratório. HTTP/SQLite descartáveis no Bubblewrap existente, em namespace
offline e pasta temporária própria; nenhum projeto é montado. Quatro requisições
verificam login inválido recusado, válido aceito, desvio SQL na versão vulnerável
e rejeição após parametrização. Não aceita alvo externo. Encerramento limitado a
12 s; não é ambiente para malware ou código desconhecido.

## Cobertura e reteste com controles

Relatórios novos de AST, HTTP, matriz, inventário e laboratório registram fontes
por ID, horário disponível e SHA256, além do vínculo de cada achado às fontes.
O HTTP conserva os hashes/status das três respostas por URL (controle e duas
origens CORS); não grava os corpos nem novos valores de cabeçalhos. A matriz
conserva contas/objetos por ID e quatro respostas. AST associa arquivos e estado
de parsing às seis regras. Inventário distingue portas solicitadas sem resposta
registrada e referências XML; consultas NVD continuam somente candidatas.

A cobertura distingue observado, não observado, não aplicável e inconclusivo.
Execuções incompletas, arquivos omitidos/não interpretados, limites atingidos ou
fontes ausentes produzem lacunas. Classes e superfícies não listadas não foram
testadas. O painel e o HTML/PDF exibem cobertura, fontes, vínculos e limitações.

Reteste guarda ID/revisão/hash do relatório anterior e um veredito por achado:
reproduzido, corrigido no escopo ou inconclusivo. Na matriz, correção exige controles
dos titulares e recusa cruzada. Para configuração HTTP, exige controle 2xx com
mesmo status/hash do conteúdo e sondagens completas. Conteúdo variável, bloqueio
ou origem histórica sem manifesto deixa a conclusão inconclusiva. AST nunca
confirma correção/exploração por desaparecimento de um indício. Esses vereditos
tratam observações delimitadas; não certificam o sistema inteiro.

O SHA256 cobre o JSON normalizado por chaves, incluindo metadados de revisão.
Leitura/exportação verifica o hash quando há manifesto. Ele detecta alterações
acidentais; não é assinatura digital e não impede quem pode regravar o arquivo e
recalcular seu hash. Relatórios antigos permanecem legíveis, sem manifesto
inventado. Acrescentar NVD preserva a cópia anterior e cria revisão com seu hash.
Reteste cria outro relatório; não altera o anterior. O limite de leitura de
relatório AST passa a 4 MiB para os novos metadados; fontes continuam com os mesmos
limites de arquivos/bytes. Backup conserva os campos novos e as cópias das revisões anteriores às consultas
NVD; o cofre e o cache remoto auxiliar continuam excluídos.

## Evidências e limites

JSON web, inventário e CVEs ficam na pasta privada de controles. HTML/PDF contêm
escopo, resumo, evidências, reteste e limites. PDF usa Edge com scripts/rede bloqueados.
Backup inclui novos relatórios e exclui cache NVD auxiliar. Quedas não repetem trabalhos.
Política revogada interrompe a auditoria ativa. Preservar JSON e hashes originais.

`npm test` cobre limites, HTTP, cache, autorização e reteste.
`node scripts/verify-security-web.mjs` requer o projeto demonstrativo hx-local-mcp-9562db:
cria fixture localhost própria com banner Apache simulado, consulta CPE no NVD,
aplica correção de cabeçalhos e executa o laboratório. Não explora Apache real.

`npm run verify-authenticated-security` usa contas Bearer sintéticas em servidor
loopback próprio: dois acessos indevidos antes, duas recusas depois e tokens
ausentes dos relatórios. Cria registros DPAPI e revoga seu uso ao terminar.

Faltam autenticação por cookies/formulários, exploração genérica, força bruta, elevação, cadeias
de ataque, ZAP/Nuclei/OpenVAS, SO e malware. Não equivale a pentest profissional completo.

Fontes: [Nmap versão/NSE](https://nmap.org/book/nse-vscan.html),
[sondagens leves](https://nmap.org/book/vscan-technique.html),
[NVD API](https://nvd.nist.gov/developers/vulnerabilities),
[OWASP CORS](https://owasp.org/www-project-web-security-testing-guide/stable/4-Web_Application_Security_Testing/11-Client-side_Testing/07-Testing_Cross_Origin_Resource_Sharing).


## Escolha dos destinos — 0.19

Não há bloqueio por um IPv4 ser público. O operador escolhe os endereços e declara
o escopo em cada execução. Web aceita domínios DNS e IPv4; inventário Nmap continua
com IPv4 literais, sem CIDR ou expansão por DNS. IPv6 ainda não está implementado.
Os limites de requisições, tamanho, duração e autenticação são os da ferramenta,
sem novos bloqueios por categoria de empresa ou por existir programa de recompensa.
A alteração foi validada com DNS controlado e servidores próprios locais; nenhum
alvo de terceiros foi escolhido para varredura.
