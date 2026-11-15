# Cyberlab e Professor — laboratório sintético 0.10

Quatro aulas tratam escopo, SQL parametrizado, integridade e isolamento. Respostas
e tentativas persistem em C:\LLM\HX-state\learning\progress.json. Uma resposta
errada não desfaz conclusão; arquivo danificado é preservado.

As simulações do Professor usam SQLite descartável e hashes de bytes fixos no WSL.
Não recebem scripts ou amostras do usuário. Não executam malware.

## VM própria Hyper-V

Foi preparada uma VM Ubuntu 24.04 exclusiva para dados sintéticos: 2 GiB fixos,
duas CPUs com limite de uso, nenhum adaptador de rede, integrações Hyper-V
compartilhadas desabilitadas e nenhuma pasta do host. Secure Boot usa o template
Microsoft UEFI CA. A base Ubuntu tem hash verificado; work.vhdx é um disco diferencial.
A verificação testa SQL/integridade, interfaces somente lo e restauração de snapshot
pela ausência de um arquivo sintético criado depois da referência.

No painel, abra Laboratório VM e Atualizar. Selecione a instância própria. Marque a
autorização e clique Abrir console. O Windows pede UAC; essa é uma confirmação do
sistema operacional. O helper verifica novamente GUID, nome, notas, pasta, RAM e
zero adaptadores antes de abrir vmconnect. Nenhuma VM alheia é importada ou alterada.

Para entrar na VM pela console, use Consultar acesso do laboratório. A senha aparece
mascarada e pertence somente ao usuário hxlab da VM. Mostrar/ocultar é opcional.
O acesso fica na pasta privada de controles Windows e não integra backups de estado.
O inventário mostra a última verificação registrada, não monitoramento ao vivo.

Preparação/verificação usa scripts separados em cyberlab/ e scripts/prepare-cyberlab.mjs,
com raiz fixa C:\LLM. Não rodar para importar VMs arbitrárias. O administrador deve
confirmar o UAC quando necessário; o painel não contorna a confirmação.

Amostras desconhecidas, análise dinâmica de malware, egress de laboratório, regras
YARA/Sigma e Caldera/Atomic Red Team continuam fora desta entrega. O kernel/hipervisor
não é garantido por esta aplicação; não tratar a VM sintética como ambiente de detonação.

Na versão 0.12, a seção Auditoria web/API acrescenta validação HTTP/SQLi
sintética em namespace offline no WSL: falha reproduzida e parametrização
verificada. Não usa a VM nem executa amostras; nenhum projeto é montado.
