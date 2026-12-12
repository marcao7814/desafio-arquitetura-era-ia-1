# 0005. Leitura da métrica de acoplamento na main e exceções declaradas

- Status: aceita
- Data: 2026-10-02
- Nível: software

## Contexto

A régua fixa do requisito 3 (ver [documentacao/specs.md](../../documentacao/specs.md#r3--métrica-de-acoplamento-régua-fixa)) classifica um componente na "zona de dor" quando `A<0,5 ∧ I<0,5 ∧ D≥0,5` — concreto (`A` baixo) e muito dependido (`I` baixo porque `Ca` domina). Componentes de valor/configuração puros tendem a cair nessa zona mecanicamente, sem que isso seja um problema real de design. A régua permite declará-los exceção, **exceto** o componente que chama o gateway e os componentes de feature.

Na medição da `v2-decoupled` ([metrics/results/v2-decoupled.csv](../../metrics/results/v2-decoupled.csv)), `adapters.gateway` estava na zona de dor (`Ca=1, Ce=0, I=0,00, A=0,00, D=1,00`) — e, por ser o componente que chama o gateway, não podia virar exceção.

## Opções consideradas

Para `adapters.gateway`:
1. Declará-lo exceção mesmo assim — descartado, a régua proíbe explicitamente.
2. Adicionar uma classe abstrata artificial dentro do próprio módulo só para inflar `A` — descartado, é o anti-padrão que [documentacao/plan.md](../../documentacao/plan.md#riscos-e-fricções-a-vigiar-não-re-resolver-às-cegas) alerta ("não desenhe o código em função da fórmula").
3. Fazer `adapters.gateway` depender de `config` para sua própria configuração (URL/chave do gateway, `max_tokens`), em vez de recebê-la via parâmetros do composition root — eleva `Ce` de 0 para 1 organicamente, como já é o padrão em `classification.py`, `suggestion.py`, `extraction.py` e `report.py`.

Para `config.py` e `schemas.py`:
1. Refatorar para reduzir `Ca` artificialmente (quebrar em módulos menores só para a métrica) — descartado, mesmo anti-padrão.
2. Declarar exceção, com justificativa — permitido pela régua para componentes que não são feature nem o chamador do gateway.

## Decisão

- **`adapters.gateway`:** opção 3. `LiteLLMGateway.__init__()` agora lê `config.GATEWAY_BASE_URL`, `config.GATEWAY_API_KEY` e `config.MAX_OUTPUT_TOKENS` diretamente, em vez de recebê-los como argumentos de `main.py`. Isso tira o componente da zona de dor sem alterar seu comportamento externo (mesma suíte de caracterização, sem edição, continua passando).

### Leitura crítica: por que isso não é desenhar o código para a fórmula

O enunciado alerta contra "um import só para tirar um módulo da zona", e esta mudança se parece com isso à primeira vista. Por isso a avaliação fica registrada aqui.

- **O que a métrica apontou.** Na `v2-decoupled`, o `main.py` (composition root) importava `config` só para repassar três valores primitivos ao adapter. São detalhes de *como falar com o gateway* (URL, credencial, teto de tokens por chamada) que o composition root não usa para nada. Ele só precisa decidir *qual* implementação de `CompletionGateway` injetar. A credencial do gateway passava por um componente que não tinha motivo para conhecê-la.
- **Por que a estrutura ficou melhor.** Agora o conhecimento sobre o gateway fica num lugar só: `config` declara e `adapters.gateway` consome. É o mesmo critério que as features já seguem, cada uma lendo o nome da própria capacidade em `config`. Trocar a credencial, a URL ou o teto de tokens mexe em `config` e no adapter, nunca no composition root. Depois da mudança, o `main` deixou de importar `config` (`Ce` de 7 para 6).
- **O custo, assumido.** O adapter fica preso ao `config` do módulo, o que dificulta instanciá-lo com outra configuração num teste. Isso não afeta a testabilidade das features, que dependem de `ports.CompletionGateway` e podem receber um fake. O adapter em si não tem teste unitário, só a suíte de caracterização ponta a ponta.
- **O que a métrica *não* mostra.** `I=0,50` é a fronteira exata da zona (`I<0,5`). O componente saiu dela pelo critério, mas continua concreto (`A=0`) e muito estável. Para um adapter-folha, isso é o esperado: ele é o detalhe volátil que a inversão de dependência isolou atrás de `ports`. O número que importa para o desenho é outro: `Ca=1`, só o composition root o importa, e nenhuma feature depende dele.
- **Por que não esperamos o adapter crescer.** A [primeira revisão do plano](../refactoring-plan.md#revisão-do-plano) previa que a resiliência da Fase 5 decomporia o adapter em colaboradores internos. Não aconteceu, e de propósito. Retry, backoff e fallback ficaram no gateway ([ADR 0002](0002-resiliencia-e-fallback.md)), porque retry na app *também* multiplicaria as tentativas (fricção registrada no enunciado). Criar colaboradores internos só para subir `Ce` seria o anti-padrão de verdade. Ver a [segunda revisão do plano](../refactoring-plan.md#segunda-revisão-depois-da-fase-5).
- **`config.py` e `schemas.py`:** declarados exceção. São módulos de tipos de valor (modelos Pydantic) e configuração (constantes, nomes de capacidade), sem lógica de negócio, que não mudam quando a arquitetura muda por baixo deles — exatamente o exemplo que specs.md usa para justificar a exceção ("tipos de valor do domínio").

## Consequências

Na `main`, nenhum componente de feature nem o componente que chama o gateway está na zona de dor. As duas únicas exceções (`config`, `schemas`) são módulos sem comportamento — a métrica não está escondendo um problema real de acoplamento atrás delas.

## Evidência

```bash
python metrics/measure.py app/helpdesk --out metrics/results/main.csv
cat metrics/results/main.csv
```

| Componente | Ca | Ce | I | A | D | Zona de dor? |
|---|---|---|---|---|---|---|
| `main` | 0 | 6 | 1,00 | 0,00 | 0,00 | não |
| `report` | 1 | 4 | 0,80 | 0,00 | 0,20 | não |
| `classification` / `extraction` / `suggestion` | 1 | 3 | 0,75 | 0,00 | 0,25 | não |
| `tickets` | 1 | 1 | 0,50 | 0,00 | 0,50 | não |
| `adapters.gateway` | 1 | 1 | 0,50 | 0,00 | 0,50 | não |
| `ports` | 4 | 0 | 0,00 | 1,00 | 0,00 | não |
| `config` | 6 | 0 | 0,00 | 0,00 | 1,00 | **sim — exceção declarada** |
| `schemas` | 5 | 0 | 0,00 | 0,00 | 1,00 | **sim — exceção declarada** |
