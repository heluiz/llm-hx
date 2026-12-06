# ADR-005: Plataforma e agente em usuários diferentes; a plataforma nunca toca na pasta do projeto

Status: aceito (dez/2026)

**Decisão.** A plataforma roda como `hx` (dados em `/var/lib/hx`, 0700). Tudo o que acontece num projeto
— comandos, leitura e escrita de arquivos (`fsops.py`), git — roda como `agente`, via a única regra de
sudo (`hx-run`).

**Por quê.** Se a plataforma abrisse arquivos ou rodasse git na pasta do agente, um hook em `.git/hooks`,
um `core.fsmonitor` ou um link simbólico trocado no meio de uma leitura fariam a plataforma executar
código ou ler segredos com os privilégios dela. Rodando como o agente, a barreira é a permissão do
sistema operacional. Hooks e fsmonitor ficam desligados nas operações da plataforma.

**Consequências.** ~40 ms a mais por operação de arquivo (medido); cancelamento e emergência precisam
derrubar processos pelo `hx-run` (marca por execução), porque o SIGKILL no sudo não chega aos filhos.
