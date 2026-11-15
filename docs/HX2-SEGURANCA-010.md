# Revisão e correções de segurança — 0.10

A auditoria d03ce90e-2658-4711-ad6f-558b4b177584 examinou 222 arquivos da
árvore de trabalho sobre 496824c6. Seu relatório selado descreve o código
anterior às correções; não é uma atestação de ausência de falhas na versão final.
A cobertura foi registrada como parcial por uma questão de redirecionamentos
que ainda dependia da validação da biblioteca em execução.

Três achados foram corrigidos depois da auditoria:

- CWE-732, médio: o instalador usava staging gravável pelo usuário Linux antes
  de consumo como root. O transporte agora usa stdin, SHA256 e pasta root:700.
  A fixture real confirmou conteúdo, modo e recusa de escrita pelo agente.
- CWE-532, médio: o diagnóstico Voicebox podia registrar valores de variáveis
  com tokens. Agora informa apenas presença de uma lista fixa; tokens sintéticos
  foram usados para verificar que seus valores não aparecem na saída.
- CWE-367, baixo: revogar a política podia perder uma admissão concorrente de
  Developer/terminal. Admissão e atualização da política agora usam a mesma fila;
  o teste de concorrência cobre revogação durante a criação do trabalho.

A validação posterior confirmou outra falha: o interceptador Playwright anterior
não bloqueava o destino de um redirecionamento antes de acessá-lo. O guard CDP
agora valida cada salto antes do envio. Uma fixture HTTP local comprovou destino
não aprovado sem requisição e destino aprovado acessível. A leitura real da
documentação oficial também funcionou com o proxy que fixa os IPv4 validados.

Limites mantidos: o HX Developer usa um usuário Linux compartilhado entre
projetos e aceita apenas código confiável. O terminal somente leitura e a
avaliação de código têm sandboxes próprios, sem equivaler a uma VM para malware.
Programas da mesma conta Windows e administradores estão fora da barreira da
chave privada. Não foram executadas amostras nem testes em redes de terceiros.
