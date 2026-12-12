# 0002. Resiliência técnica e fallback com modelo fraco decidido por feature

- Status: aceita
- Data: 2026-10-02
- Nível: solução

## Parte 1 — Resiliência técnica (timeout, retry, fallback entre providers)

Para as 4 capacidades, `gateway/config.yaml` declara: timeout explícito por capacidade (não um valor único — ver racional abaixo), `num_retries: 1` (2 tentativas por destino) e fallback técnico para o destino equivalente no outro provider, via `litellm_settings.fallbacks`.

**Por que o timeout não é um valor único para as 4 capacidades:** a latência real em modo normal, medida nesta sessão, varia muito entre tarefas — `classify`/`extract` (saída curta) ~1,1s; `topics` (lote de 150 tickets) ~9,8s; `suggest` (saída longa, sem streaming nesta fase) ~15,9s. Um timeout baixo único (ex. 15s, pensado para caber no orçamento de latência da borda) quebraria `suggest` e `topics` em operação **normal**, não só em falha. Por isso: `helpdesk-classify`/`helpdesk-extract` = 3s (cerca de 2,7× a latência normal, e as 2 tentativas no primário mais o fallback cabem no teto síncrono de 13s da app; com 4s, a F1 com o primário travado levava ~13,4s, quase no limite de 15s); `helpdesk-topics` = 15s; `helpdesk-suggest` = 20s (todas com folga sobre a latência normal observada).

**Backoff entre tentativas:** exponencial, aplicado pelo Router do LiteLLM. Como cada capacidade tem um único deployment por `model_name`, o Router não faz o retry imediato (que só acontece quando há outro deployment saudável no mesmo grupo) e espera `INITIAL_RETRY_DELAY × 2^n + jitter` antes de tentar de novo. Na imagem fixada (`ghcr.io/berriai/litellm:v1.102.1`), os padrões são 0,5 s de base, jitter de até 0,75 s e teto de 8 s. Se o provider mandar `Retry-After` (ex.: `error_429`), esse valor é respeitado. Com `num_retries: 1`, há uma única espera, de 0,5 s a 1,25 s. O backoff fica nos padrões do gateway, sem configuração própria, porque um valor maior consumiria o orçamento de 15 s da F1 com o primário travado (2 × 4 s de timeout + espera + fallback). Medido via `/admin/calls` com `gpt-fake-large` em `error_500`: 1,29 s entre a 1ª e a 2ª tentativa no primário, depois o sucesso em `claude-fake-large`.

**Número máximo de tentativas por destino: 2** (1 chamada + 1 retry, `num_retries: 1`). Confirmado via `/admin/calls`: com `openai/gpt-fake-large` em `error_500`, exatamente 2 chamadas malsucedidas no primário antes do sucesso no fallback técnico (`anthropic/claude-fake-large`) — sem retry configurado em mais de uma camada (SDK da app não faz retry; quem faz é só o gateway).

**Evidência (testada nesta sessão):**
- Fallback técnico: primário em `error_500` → 2 tentativas no primário, depois sucesso no destino equivalente do outro provider, resposta idêntica à esperada (`category: delivery, priority: high`).
- Timeout: com o primário em `timeout` (o provider trava por 300s), o gateway não espera por ele. Com `helpdesk-classify` em timeout=3s, a resposta via fallback chega em 10,0s pela borda (medido em 2026-12-12; com 4s eram ~13,4s), dentro do orçamento de 15s do requisito 6.
- Sem destino disponível: com os dois `large` em `error_500`, a F4 recebe `503` em 8,4s com `{"detail": "Capacidade helpdesk-extract indisponível: o gateway respondeu 500 depois de esgotar tentativas e fallbacks"}`, e `/admin/calls` mostra 2 tentativas em cada `large` e nenhuma no `mini`. Antes de 2026-12-12, a mesma falha virava `500 Internal Server Error` em texto puro, porque a exceção do SDK não era tratada.

## Parte 2 — Fallback com modelo fraco por feature, com evidência

## Contexto

Com os dois modelos `large` (um por provider) indisponíveis para uma capacidade, a aplicação precisa decidir: responder com um modelo `mini` (mais fraco) ou falhar explicitamente. É decisão de produto — depende do custo de um erro em cada feature — não só de infraestrutura. Ver [documentacao/adr.md (ADR-002)](../../documentacao/adr.md#adr-002-política-de-fallback-técnico-e-com-modelo-fraco) para o histórico completo da decisão.

## Opções consideradas

1. Nunca usar `mini` como fallback — toda feature falha explicitamente sem `large`.
2. Sempre usar `mini` como fallback — toda feature aceita a degradação.
3. Decidir por feature, com base em evidência real comparando saídas `large` vs `mini` nas 4 tarefas do `provider-fake`.

## Decisão

Opção 3. Script `scripts/compare_models.py` chamou `gpt-fake-large/mini` e `claude-fake-large/mini` direto no `provider-fake`, nas 4 tarefas, com os mesmos tickets:

| Tarefa (feature) | Amostras | Divergências | Achado |
|---|---|---|---|
| `classify` (F1) | 4 tickets | 0/4 | `category`/`priority` idênticos |
| `topics` (F3) | 137 tickets (1 dia) | 0 | mesmos 15 temas, mesmas contagens |
| `suggest` (F2) | 2 tickets | 2/2 | texto mais curto, conselho diferente, mas coerente |
| `extract` (F4) | 3 tickets | 2/3 | **`mini` trocou o número do pedido pelo número da nota fiscal** |

Decisão: `helpdesk-classify`, `helpdesk-suggest` e `helpdesk-topics` têm fallback para `mini` configurado em `gateway/config.yaml` (`litellm_settings.fallbacks`); `helpdesk-extract` **não tem** — com os dois `large` fora do ar, F4 responde com erro explícito.

## Consequências

F1/F2/F3 ganham disponibilidade extra (ainda respondem, com qualidade reduzida, quando os dois providers `large` caem). F4 prioriza correção: um pedido errado na extração vira uma troca errada, que custa frete, estoque e cliente de verdade — a evidência mostrou que esse risco é concreto (`mini` errou em 2 de 3 casos testados), não hipotético.

## Evidência

```bash
pip install openai anthropic
python scripts/compare_models.py
```

Para ver o fallback em produção: derrubar os dois `large` de uma capacidade (`POST /admin/failures` duas vezes) e chamar a capacidade pelo gateway — `helpdesk-classify`/`helpdesk-suggest`/`helpdesk-topics` respondem com sucesso via `mini` (`/admin/calls` mostra `model: gpt-fake-mini` ou `claude-fake-mini`); `helpdesk-extract` falha, e a F4 responde `503` explícito com o motivo em JSON. Comandos completos em [documentacao/runbook.md](../../documentacao/runbook.md#6-simular-falhas-do-provider-para-validar-resiliência-do-gateway-fase-56).
