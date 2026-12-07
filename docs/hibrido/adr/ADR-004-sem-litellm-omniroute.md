# ADR-004: Sem LiteLLM e sem OmniRoute

Status: aceito (dez/2026)

**Decisão.** Não usar gateways de terceiros entre a plataforma e os provedores.

**Por quê.** O LiteLLM teve versões publicadas no PyPI com ladrão de credenciais duas vezes em 2026
(1.82.7/1.82.8 em março; 1.107.0 em outubro). O OmniRoute oferece “TLS fingerprint stealth” para fugir da
detecção dos provedores e compartilhamento de assinatura, o que contraria a regra de não contornar limites
dos provedores. Os modelos locais já falam a API OpenAI diretamente e os orquestradores da nuvem entram
pelos CLIs oficiais — não há o que rotear.
