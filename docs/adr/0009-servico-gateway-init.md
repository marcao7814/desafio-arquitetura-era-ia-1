# 0009. Serviço `gateway-init` para criar a virtual key da aplicação

- Status: aceita
- Data: 2026-12-12
- Nível: software

## Contexto

O requisito 5 pede que a aplicação use "uma chave do próprio gateway (virtual key ou equivalente)", e não as chaves dos providers. O [ADR 0003](0003-governanca-chaves.md) decide que essa chave é uma virtual key restrita às capacidades lógicas, e não a master key, que administra o gateway. O enunciado também avisa que as chaves "precisam ser criadas sem passo manual".

O LiteLLM não declara virtual keys no `config.yaml`. Elas só existem depois de um `POST /key/generate` contra o gateway já no ar, com o banco migrado ([ADR 0001](0001-banco-de-dados-do-gateway.md)). Alguém precisa fazer essa chamada entre "gateway saudável" e "app subindo". A restrição do desafio exige um ADR para todo serviço do compose além de `app` e `gateway`. Este é esse ADR.

## Opções consideradas

1. **Continuar usando a master key na app.** Não exige peça nova, mas dá ao serviço `app` poder de administrar o gateway: apagar chaves, zerar orçamentos. Descartada.
2. **Criar a chave dentro do container do gateway.** Seria um processo em segundo plano no entrypoint, com o healthcheck só passando depois de a chave existir. Não adiciona serviço, mas troca o entrypoint da imagem do LiteLLM e mistura duas responsabilidades num processo que roda a cada `docker compose restart gateway`. Isso também acontece na troca de modelo. Uma falha do bootstrap ficaria escondida atrás de "gateway unhealthy".
3. **Serviço de execução única `gateway-init`.** Roda [gateway/bootstrap_app_key.py](../../gateway/bootstrap_app_key.py) depois de o `gateway` ficar saudável e termina. O `app` depende dele com `service_completed_successfully`.

## Decisão

Opção 3. O `gateway-init` reusa a imagem do gateway (`ghcr.io/berriai/litellm:v1.102.1`, que já tem Python), então não há imagem nova para baixar. O serviço recebe só a master key e o valor da chave da app, e não as chaves dos providers. O script é idempotente: se a chave já existe (`GET /key/info`), não faz nada. Isso cobre o caso em que o volume do Postgres sobrevive entre subidas.

## Consequências

- `docker compose up -d --build --wait` continua sendo o único comando. O `gateway-init` aparece como `Exited (0)` em `docker compose ps -a`, o que é esperado.
- Se a chave não puder ser criada, o `app` não sobe e o erro fica em `docker compose logs gateway-init`. A falha aparece logo, em vez de virar um `401` em produção.
- Trocar o modelo de uma capacidade continua exigindo só `docker compose restart gateway`. A chave já está no banco, e nem o `gateway-init` nem o `app` são reexecutados.
- Uma peça a mais para operar, com escopo mínimo: um script de ~70 linhas, sem estado próprio.

## Evidência

```bash
cp .env.example .env && docker compose up -d --build --wait
docker compose ps -a --format '{{.Service}} {{.Status}}'   # gateway-init Exited (0)
docker compose logs gateway-init                            # virtual key do app criada (helpdesk-app)
docker compose exec app env | grep GATEWAY                  # GATEWAY_API_KEY=sk-helpdesk-app-0001
```

Testado em 2026-12-12. A suíte `pytest tests/characterization` passou (10/10) com a app usando a virtual key. O fallback técnico e o fallback fraco continuaram funcionando, e a chave da app recebeu `401` ao tentar `POST /key/generate`.
