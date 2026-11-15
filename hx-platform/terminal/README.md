# Terminal do projeto — 0.9

Abra `ABRIR-CONTROLES-WINDOWS.bat`, escolha **Terminal do projeto**, carregue os
projetos, selecione um deles, revise o comando e marque a autorização. Exemplo:
`python3 -m pytest -q`. A saída aparece progressivamente; **Interromper comando**
encerra a execução. Cada comando exige nova autorização. Não carrega modelo.

É um console de comandos Linux, sem PTY ou entrada interativa. Usa o AgenteHX
existente, como usuário `agente`, sem sudo. Requer Bubblewrap e namespaces de
usuário habilitados; qualquer falha impede a execução, sem recorrer a shell livre.
Nesta máquina foi instalado somente `bubblewrap 0.9.0-1ubuntu0.3` dos repositórios
Ubuntu. O instalador completo do kit inclui o pacote para instalações futuras.

## Escopo e registros

- Projeto selecionado montado em `/work`, somente leitura. Não monta outros
  projetos, home real, discos Windows, sockets de aplicativos ou GPU.
- Namespaces próprios de usuário, PID, rede, IPC e UTS; sem capacidades Linux,
  novos namespaces ou rede. `/usr`, bibliotecas e o runtime Node existente são
  somente leitura. O diretório original é fixado por descritor e esse descritor
  é fechado antes do Bash, impedindo escrita por `openat` fora do bind protegido.
- `/tmp` descartável de 64 MiB e home vazia. Raiz, `/dev` e `/proc` somente leitura.
  Ambiente mínimo; não herda tokens, configurações pessoais ou proxies. Os padrões
  pytest desativam plugins automáticos e cache; bytecode Python não é gravado.
- Um comando ativo por painel, 5–120 s, saída bruta até 64 KiB. Limites por processo:
  60 s de CPU, 8 GiB de espaço virtual, 32 processos do usuário, 256 descritores,
  arquivo de até 8 MiB e core dump desativado. Não há cota agregada de RAM/CPU por
  cgroup: **execute somente código confiável**. Não é VM para malware ou amostras.
- As travas nativas do projeto são mantidas durante o comando. O Developer e o
  chat legado não podem usar o mesmo projeto ao mesmo tempo. Os metadados de
  controle novos ficam em `.agente/terminal/<id>`; os arquivos do projeto não são
  editados pelo comando. Testes que precisem gravar no próprio código falharão;
  use `/tmp` para arquivos temporários. Dependências ausentes não são instaladas.
- Comando, aprovação, hash do runner, saída, código e estado são registrados no
  subdiretório `terminal` da pasta privada de controles do perfil Windows
  (`%LOCALAPPDATA%\LLM-HX\controls\<hash>`), herdando sua ACL. Podem conter
  informações do projeto; não cole segredos nos comandos. Não são expostos pelo
  endpoint de estado ou por arquivos estáticos. A interface exibe texto sem
  interpretar HTML ou sequências ANSI.

API `/api/terminal/jobs`: sessão, chave privada Windows e, para POST, origem local
e JSON. O agente MCP não recebe essa chave nem acesso ao terminal. O watchdog WSL
usa uma credencial efêmera separada, ausente do ambiente do comando e do histórico;
perda do painel ou cancelamento interrompe o supervisor da sandbox. A parada
confere PID, início, grupo e marcador do comando. Processos em segundo plano são
removidos com o namespace. No reinício, checkpoints anteriores são preservados,
execuções interrompidas são marcadas e nenhum comando é repetido automaticamente.

## Validação

`node --test` cobre validação, API, checkpoints, credenciais, cancelamento antes
do registro do PID, recuperação e rejeição de links de histórico. Não inicia WSL.
`node scripts/verify-terminal.mjs` usa somente uma pasta temporária própria no
WSL: Python/pytest/Node, fechamento de descritores, leitura sem escrita, rede
inacessível, temporários, limites, timeout, identidade da parada, limpeza de
descendentes e perda do controlador. Não carrega modelo ou executa amostras.

Referência do mecanismo: [Bubblewrap](https://github.com/containers/bubblewrap) e
[manual Ubuntu](https://manpages.ubuntu.com/manpages/noble/man1/bwrap.1.html).
