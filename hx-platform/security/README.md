# HX Security — triagem e inventário autorizado 0.10

A análise local usa AST Python sem importar/executar o projeto. Exige projeto e
aprovação. Seis regras sinalizam shell=True, eval/exec, pickle/marshal, SQL dinâmico,
constantes sensíveis e debug. São indícios sujeitos a revisão, não vulnerabilidades
comprovadas. Limites: 300 arquivos, 128 KiB por arquivo, 2 MiB totais e 200 indícios.
Cobertura, hashes e limites ficam no JSON em C:\LLM\HX-state\security.

É possível comparar com um relatório anterior do mesmo projeto. A comparação usa
arquivo/linha/regra/CWE: mudança de linha ou cobertura pode produzir “não observado”,
sem demonstrar correção. HTML escapa os dados; PDF usa Edge com scripts desligados
e rede bloqueada. Ambos incluem escopo, resumo executivo, evidências e limitações.
O JSON original permanece como referência local.

## Inventário Nmap

Informe projeto, referência da autorização, até oito IPv4 privados ou loopback
exatos e até dezesseis portas TCP. A ação faz conexões ativas; um endereço privado
não comprova propriedade. A API exige nonce, chave Windows, origem local, política
habilitada e aprovação explícita. Não aceita DNS, CIDR, destinos públicos ou flags.

Usa o Nmap já instalado com -sT, --unprivileged, -Pn, -n, uma repetição, até dez
pacotes por segundo e vinte segundos por host. Não executa NSE, exploração,
identificação de versão ou sistema operacional. O XML é limitado e processado com
DTD/entidades/resolvedores desabilitados; IPs e portas retornados devem corresponder
ao escopo. Relatórios privados registram autorização, portas, estado e hash do XML.

Interromper cancela o scanner próprio. Após encerramento forçado do controlador,
o Nmap pode continuar até seu limite por host; reiniciar nunca repete a varredura.
Porta aberta não demonstra CVE. Falha/timeout não demonstra ausência de serviço.

A validação real desta entrega usou somente um servidor HTTP sintético próprio em
127.0.0.1 e uma porta efêmera. Nenhuma rede de terceiros foi varrida. Correlação CVE,
ZAP/Nuclei/OpenVAS e validação de exploração continuam pendentes de implementação e
escopo específico. Não instalar ferramentas grandes sem adaptador e caso de uso.
