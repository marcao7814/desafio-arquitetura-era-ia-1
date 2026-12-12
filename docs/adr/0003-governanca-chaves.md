# 0003. Governança de chaves, orçamento e limite de requisições

- Status: aceita
- Data: 2026-10-02
- Nível: software

## Contexto

O requisito 5 exige, no mínimo, uma chave com orçamento (budget) e uma com limite de requisições, com recusa acontecendo **antes** de chegar ao provider (ver [documentacao/specs.md](../../documentacao/specs.md#r5--ai-gateway)). Isso depende de persistência (ver [0001-banco-de-dados-do-gateway.md](0001-banco-de-dados-do-gateway.md)) e de preço real configurado por modelo — sem isso, o LiteLLM calcula custo zero e o orçamento nunca estoura.

## Opções consideradas

1. Uma única virtual key para toda a app, com budget e rate limit combinados na mesma chave.
2. Chaves separadas: a app usa uma chave "de produção" sem limites apertados; chaves de demonstração dedicadas (`demo-budget`, `demo-ratelimit`) existem só para o roteiro de governança do README.
3. Aplicar limites no nível da aplicação (fora do gateway).

## Decisão

Opção 2. A app usa uma virtual key própria (`helpdesk-app`, valor em `GATEWAY_API_KEY`), sem budget nem rate limit apertado, para não arriscar quebrar a operação normal por causa de uma demonstração. **A app não usa a master key.** A master key administra o gateway: cria e apaga chaves, muda orçamentos e limites. Se ela vazasse do serviço `app`, quem a tivesse poderia desligar a própria governança. A virtual key da app:

- é criada na subida, sem passo manual, pelo serviço de execução única `gateway-init` ([gateway/bootstrap_app_key.py](../../gateway/bootstrap_app_key.py)), de forma idempotente (`GET /key/info` antes de `POST /key/generate`). A justificativa do serviço está em [0009-servico-gateway-init.md](0009-servico-gateway-init.md);
- tem valor fixo no `.env` (`sk-helpdesk-app-0001`), então a app a conhece pelo ambiente sem depender da saída de um script. O bootstrap recusa a subida se esse valor for igual ao da master key;
- é restrita aos `model_name` do gateway: as 4 capacidades lógicas e seus destinos de fallback técnico e fraco. Os destinos de fallback precisam estar na lista para o fallback funcionar com a chave restrita.

Duas virtual keys de demonstração são criadas por script (`gateway/setup_governance_demo_keys.sh`, chamando `POST /key/generate` — sem passo manual em painel):

- `demo-budget`: `max_budget=0.0001` USD, restrita a `helpdesk-classify`. Com o preço real declarado em `gateway/config.yaml` (`input_cost_per_token`/`output_cost_per_token`, convertidos da tabela do `provider-fake/README.md`), uma chamada de classificação custa ~US$ 0,000135 — a 2ª chamada já estoura o orçamento.
- `demo-ratelimit`: `rpm_limit=1`, restrita a `helpdesk-classify`. A 2ª chamada no mesmo minuto é recusada.

Opção 3 foi descartada pelas mesmas razões do ADR-001: moveria governança de volta para a aplicação.

## Consequências

O roteiro de governança do README depende de rodar o script de setup primeiro (ele imprime o valor de cada chave, que muda a cada execução — não é fixo no README). As chaves demo são isoladas por `models: ["helpdesk-classify"]`, então não afetam as outras 3 capacidades.

## Evidência

Chave da app (testado em 2026-12-12):

```bash
docker compose logs gateway-init        # "virtual key do app criada (helpdesk-app)"
docker compose exec app env | grep GATEWAY_API_KEY   # sk-helpdesk-app-0001 (não a master key)
curl -s -o /dev/null -w "%{http_code}\n" -X POST localhost:4000/key/generate \
  -H "Authorization: Bearer sk-helpdesk-app-0001" -H "Content-Type: application/json" -d '{}'   # 401
```

Com a chave da app, o fallback técnico (`gpt-fake-large` 500 ×2 → `claude-fake-large` 200) e o fallback fraco (os dois `large` 500 → `gpt-fake-mini` 200) continuam funcionando. Um modelo fora da lista é recusado com `403`.

Chaves de demonstração:

```bash
GATEWAY_MASTER_KEY=sk-gateway-master-0001 ./gateway/setup_governance_demo_keys.sh
# usar o "key" de demo-budget:
curl -s -X POST localhost:4000/chat/completions -H "Authorization: Bearer <demo-budget-key>" \
  -H "Content-Type: application/json" \
  -d '{"model": "helpdesk-classify", "messages": [{"role": "user", "content": "TASK: classify\nteste"}]}'
# repetir — a 2a chamada responde 429 "Budget has been exceeded"
```

Testado nesta sessão: 1ª chamada `200`, 2ª chamada `429` com `"type":"budget_exceeded"` (chave de orçamento) e `429` com `"type":"throttling_error"` (chave de rate limit); em ambos os casos, `GET localhost:8090/admin/calls` não ganhou um novo registro na chamada recusada — confirma que a recusa acontece no gateway, antes do provider.
