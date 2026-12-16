"""Perfis de geração por família de modelo: como ligar o raciocínio no molde de conversa,
amostragem recomendada, quanto espaço dar para a resposta e se o raciocínio volta ao modelo.

Por que existe: cada família tem um molde (chat template) diferente.
  - Qwen4: o molde VALIDA as variáveis. reasoning_effort só aceita xhigh|high|low|off, e
    enable_thinking=false com um esforço diferente de "off" (ou true com "off") é "conflito".
    Os dois casos viram erro 500 no llama-server. E o llama.cpp sempre manda enable_thinking
    ao molde (true por padrão), então o Qwen4 precisa receber os dois valores coerentes.
    Com preserve_thinking (padrão do Qwen4) o raciocínio de cada passo fica na conversa: ele
    precisa voltar junto das chamadas de ferramenta (campo reasoning_content).
  - Qwen 3.x: enable_thinking; o raciocínio do passo atual também é reaproveitado pelo molde.
  - GPT-OSS: reasoning_effort low|medium|high.
Fontes: cartão do Qwen/Qwen4-35B-A3B (amostragem e controles de raciocínio) e o molde do modelo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_QWEN4 = re.compile(r"qwen[-_.]?4(?!\d)", re.I)
_QWEN3 = re.compile(r"qwen[-_.]?3", re.I)
_GPTOSS = re.compile(r"gpt[-_.]?oss", re.I)
_MODIFIED = re.compile(r"heretic|abliterat|uncensored|destravad", re.I)

QWEN4_EFFORTS = ("xhigh", "high", "low", "off")


@dataclass(frozen=True)
class ModelProfile:
    family: str = "outro"           # qwen4 | qwen3 | gptoss | outro
    modified: bool = False          # versão destravada (Heretic/abliterated)
    reasoning_roundtrip: bool = False  # devolve o reasoning_content nas mensagens do assistente
    think_tokens: int = 8192        # espaço de resposta com raciocínio
    plain_tokens: int = 4096        # espaço de resposta sem raciocínio

    @property
    def is_qwen4(self) -> bool:
        return self.family == "qwen4"

    @property
    def label(self) -> str:
        names = {"qwen4": "Qwen4", "qwen3": "Qwen 3.x", "gptoss": "GPT-OSS"}
        base = names.get(self.family, "modelo local")
        return base + (" (sem censura)" if self.modified and self.family != "outro" else "")

    # ------------------------------------------------------------------ raciocínio
    def thinking_kwargs(self, thinking: bool, effort: str = "high") -> dict[str, Any]:
        """Variáveis do molde (chat_template_kwargs) para ligar/desligar o raciocínio."""
        if self.is_qwen4:
            eff = effort if thinking else "off"
            if eff not in QWEN4_EFFORTS or (thinking and eff == "off"):
                eff = "high"
            return {"enable_thinking": bool(thinking), "reasoning_effort": eff}
        # Qwen 3.x lê enable_thinking; GPT-OSS lê reasoning_effort (o outro é ignorado por cada molde)
        return {"enable_thinking": bool(thinking), "reasoning_effort": "medium" if thinking else "low"}

    # ------------------------------------------------------------------ amostragem
    def sampling(self, thinking: bool, purpose: str = "codigo") -> dict[str, Any]:
        """temperature/top_p/top_k/min_p do pedido. Vazio = padrão da plataforma (temperature 0.2).

        O Qwen4 não deve usar temperatura baixa com raciocínio (a própria Qwen avisa que leva a
        repetições sem fim). Para código com raciocínio a Qwen indica 0.6 (mais exato que o 1.0
        do uso geral). presence_penalty fica 0: em código ela pune repetir nomes de variáveis."""
        if not self.is_qwen4:
            return {}
        if self.modified:  # recomendação do autor do Heretic (synthetic0x), com o adaptador V2
            return {"temperature": 0.7, "top_p": 0.85, "top_k": 20, "min_p": 0.05}
        if thinking:
            return {"temperature": 0.6 if purpose == "codigo" else 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0.0}
        return {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0}

    def max_tokens(self, thinking: bool, context: int) -> int:
        """Espaço da resposta: com raciocínio precisa de mais (senão corta antes de chamar a ferramenta),
        mas cabe no que sobra do contexto depois da compactação (que segura a conversa em ~70%)."""
        want = self.think_tokens if thinking else self.plain_tokens
        cap = max(2048, int((context or 16384) * 0.25))
        return max(1024, min(want, cap))


def model_profile(model_id: str) -> ModelProfile:
    mid = model_id or ""
    modified = bool(_MODIFIED.search(mid))
    if _QWEN4.search(mid):
        return ModelProfile("qwen4", modified, reasoning_roundtrip=True, think_tokens=16384, plain_tokens=4096)
    if _QWEN3.search(mid):
        return ModelProfile("qwen3", modified, reasoning_roundtrip=True)
    if _GPTOSS.search(mid):
        return ModelProfile("gptoss", modified)
    return ModelProfile("outro", modified)


def qwen4_effort(mode: str, complexity: int, needs_reasoning: bool, attempt: int) -> tuple[bool, str]:
    """Raciocínio do Qwen4 numa tarefa: (pensar?, esforço).

    nunca -> desligado; sempre -> high; auto -> high para tarefa complexa, que pede raciocínio ou
    que já falhou, e low (pensa pouco) nas simples: o Qwen4 chama ferramentas melhor pensando um
    pouco, e o cartão avisa que esforço menor nem sempre economiza tempo em tarefas de agente."""
    if mode == "nunca":
        return False, "off"
    if mode == "sempre" or complexity >= 3 or needs_reasoning or attempt > 1:
        return True, "high"
    return True, "low"
