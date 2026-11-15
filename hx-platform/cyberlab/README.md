# Cyberlab e Modo Professor — introdução local

Quatro aulas curtas cobrem escopo, SQL parametrizado, integridade de evidências e
isolamento para análise de amostras. Responda os exercícios na tela Professor;
acertos e tentativas são gravados em `C:\LLM\HX-state\learning\progress.json`.
Uma resposta errada posterior não apaga uma conclusão. Arquivo danificado é
preservado e gera erro, em vez de reiniciar silenciosamente o progresso.

Duas simulações fixas iniciam AgenteHX quando solicitadas:

- SQL: SQLite descartável em memória, dois usuários sintéticos, consulta concatenada
  e parametrizada. Nenhum banco do usuário é acessado.
- Integridade: SHA256 de duas sequências sintéticas em memória, sem alterar arquivos.

As simulações não aceitam código, destinos ou amostras do usuário. A execução do
laboratório não marca uma aula concluída; é preciso responder ao exercício.

Esta entrega não provisiona VMs, snapshots, análise dinâmica, amostras de malware,
Caldera/Atomic Red Team ou regras YARA/Sigma. AgenteHX não é um laboratório de
detonação. Esses recursos exigem uma fase própria de isolamento e validação.
