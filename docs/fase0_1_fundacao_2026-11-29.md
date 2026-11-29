# Fase 0 + Fase 1 — Fundação de abstrações + memória de pesquisa (win-quant-lab)

Data: 2026-11-29
Base: `docs/roadmap_autonomia_2026-11-29.md` (seção 6, "Primeira fase de
implementação recomendada") e `docs/correcao_fase1b_circuitbreaker_2026-11-29.md`
(estado numérico de referência, que esta fase não pode alterar).

**Natureza desta entrega: refatoração estrutural pura + 1 componente aditivo
de memória.** Nenhum parâmetro de estratégia foi tocado, nenhuma lógica de
agentes/risco/comitê foi alterada, nenhum resultado numérico mudou. **Nenhum
commit foi feito** — tudo está no working tree, aguardando revisão do
Rodrigo.

---

## 1. Arquivos criados

- `engine/data_source.py` — `MarketDataInterface` (Protocol) + `YFinanceSource`.
- `engine/execution.py` — `simular_fechamento`, função pura de P&L.
- `engine/research_memory.py` — `registrar_experimento`/`consultar_experimentos`.
- `tests/test_data_source.py` — 7 testes novos.
- `tests/test_execution.py` — 4 testes novos.
- `tests/test_research_memory.py` — 4 testes novos.
- `data/processed/research_memory.json` — gerado em runtime pela própria
  interface (não escrito manualmente), contém o 1º registro migrado.

## 2. Arquivos modificados

- `engine/data_loader.py` — virou wrapper fino sobre `YFinanceSource`
  (mantém `TICKERS`, `PERIODO_PADRAO`, `load_ticker`, `load_all` com
  comportamento idêntico).
- `engine/backtest.py` — substitui o cálculo inline de P&L (~linhas 127-133
  antes da refatoração) por 1 chamada a `simular_fechamento`.
- `engine/simulate.py` — mesma substituição (~linhas 101-104 antes da
  refatoração).

Arquivos **não tocados** (conforme restrição): qualquer coisa em `agents/`,
`engine/metrics.py`, `engine/montecarlo.py`, `dashboard/app.py`,
`data/raw/*.parquet`, e nenhum parâmetro de estratégia (N=20, volume 1.2x,
risco 1%, perda diária 3%, 3 perdas consecutivas, cooldown 1 dia, custo
5 pontos, slippage 2 pontos).

---

## 3. Design de cada item

### 3.1 — `MarketDataInterface` / `YFinanceSource` (`engine/data_source.py`)

Protocolo (`typing.Protocol`, `runtime_checkable`) escolhido em vez de ABC
porque o projeto já usa dataclasses puras sem framework externo (ver
`agents/base.py`) — `Protocol` é o padrão idiomático em Python 3.10+ para
"contrato estrutural sem herança obrigatória", consistente com esse estilo.
Python do projeto: 3.14.3 (`Protocol` suportado desde 3.8).

```python
@runtime_checkable
class MarketDataInterface(Protocol):
    def load(self, nome: str, periodo: str = PERIODO_PADRAO) -> pd.DataFrame: ...


class YFinanceSource:
    def load(self, nome, periodo=PERIODO_PADRAO, ticker=None, refresh=False) -> pd.DataFrame:
        # mesma logica de cache parquet + yf.download(..., interval="1d", ...)
        # que antes vivia em engine/data_loader.py::load_ticker, movida 1:1
        ...
```

`engine/data_loader.py::load_ticker`/`load_all` passaram a delegar para uma
instância module-level de `YFinanceSource`, preservando as assinaturas e
comportamento originais — nenhum import existente em `agents/`,
`engine/backtest.py`, `engine/simulate.py` ou `tests/` precisou mudar.

### 3.2 — Isolamento de P&L (`engine/execution.py`)

```python
def simular_fechamento(
    preco_entrada: float, preco_saida: float, direcao: int,
    custo_pontos: float, slippage_pontos: float,
    capital: float, tamanho_fracao: float,
) -> dict:
    delta_pontos = (preco_saida - preco_entrada) * direcao
    delta_pontos_liquido = delta_pontos - custo_pontos - slippage_pontos
    resultado_capital = capital * tamanho_fracao * (delta_pontos_liquido / preco_entrada)
    capital_apos = capital + resultado_capital
    return {
        "delta_pontos": float(delta_pontos),
        "delta_pontos_liquido": float(delta_pontos_liquido),
        "resultado_capital": float(resultado_capital),
        "capital_apos": float(capital_apos),
    }
```

Decisão de assinatura: `direcao` é um `int` (+1/-1), resolvido pelo
chamador exatamente como antes — `backtest.py` compara
`decisao.acao == "comprar"`, `simulate.py` compara
`direcao_anterior == "compra"` (convenções de string diferentes entre os
dois módulos, já existentes antes desta refatoração). Em vez de duplicar
essa diferença de convenção *dentro* da função isolada, a comparação de
string continua 1 linha no call site (igual ao código original) e só o
sinal resultante (+1/-1) é passado para `simular_fechamento`. Isso evita
introduzir lógica de interpretação de string nova dentro da camada de
P&L — que deveria ser puramente numérica.

`capital` é o capital **corrente** no momento da operação (não o capital
inicial) — exatamente como os dois chamadores já usavam. A fração relativa
ao capital inicial (`resultado_capital / capital_inicial`, usada só para
alimentar `EstadoRisco.registrar_resultado`) continua sendo calculada 1
linha fora da função, nos dois call sites, como já era antes.

`engine/backtest.py` (dentro do loop, ação comprar/vender):
```python
fechamento = simular_fechamento(
    preco_entrada=preco_entrada, preco_saida=preco_saida, direcao=sinal_direcao,
    custo_pontos=CUSTO_FIXO_PONTOS, slippage_pontos=SLIPPAGE_PONTOS,
    capital=capital, tamanho_fracao=risco.tamanho,
)
delta_pontos_liquido = fechamento["delta_pontos_liquido"]
resultado_capital = fechamento["resultado_capital"]
capital = fechamento["capital_apos"]
resultado_fracao_capital_total = resultado_capital / capital_inicial
```

`engine/simulate.py` (fechamento de posição aberta anterior): mesma
substituição, usando `capital_atual`/`tamanho_anterior` como argumentos.

### 3.3 — Memória de pesquisa (`engine/research_memory.py`)

Escolha: **JSON** (`data/processed/research_memory.json`, `{"registros": [...]}`)
em vez de SQLite. Nenhuma das duas opções adiciona dependência nova
(`sqlite3` é stdlib), mas JSON é mais simples de inspecionar manualmente
e suficiente para o volume desta fase (1 registro migrado, crescimento
lento e manual — nenhum Strategy Research Agent autônomo existe ainda,
isso é Fase 4). Migrar para SQLite depois, se o volume crescer, é uma
mudança isolada a este módulo (a interface não precisa mudar).

```python
def registrar_experimento(hipotese, familia, parametros, dataset_periodo,
                           versao_codigo, resultado_resumo, estado,
                           motivo_decisao) -> int:
    # grava registro com id autoincremental + data_registro (UTC, auto)
    ...

def consultar_experimentos(familia: str | None = None, estado: str | None = None) -> list[dict]:
    # le e filtra por igualdade exata
    ...
```

`estado` é, deliberadamente, só um campo de texto livre nesta fase (ex:
`"producao_nao_formalizada"`) — o ciclo formal
RESEARCH→BACKTEST→VALIDATION→PAPER TRADING→APPROVED/REJECTED/QUARANTINED
é da Fase 3 do roadmap, não implementado aqui.

### 3.4 — Migração do registro #1

Executado via script de uma execução (`registrar_experimento(...)` chamado
de fato, não escrito manualmente no JSON — ver seção 5). Conteúdo migrado
de `research/001-breakout-false-breakout/hypothesis.md` (pergunta, H1/H2/H3,
critério objetivo do código) + resultado final auditado de
`docs/correcao_fase1b_circuitbreaker_2026-11-29.md` (seções 5-7), sem
inventar nenhum número:

| Campo | Valor |
|---|---|
| `id` | 1 |
| `familia` | `breakout_false_breakout` |
| `versao_codigo` | `6730fc24297cde212535cf2f5dae3fbdc9252f78` (tag: fase1b) |
| `dataset_periodo` | 2016-11 a 2026-11 (~8,9 anos), diário, 6 ativos |
| `estado` | `producao_nao_formalizada` |
| `resultado_resumo.n_trades` | 120 |
| `resultado_resumo.win_rate` | 0,55 (55,00%) |
| `resultado_resumo.profit_factor` | 1,10 |
| `resultado_resumo.expectancy_capital` | 0,06 (R$ 0,06) |
| `resultado_resumo.max_drawdown` | -0,0019 (-0,19%) |
| `resultado_resumo.sharpe_ratio_anualizado` | 0,089 |
| `resultado_resumo.monte_carlo_5000_cenarios` | p5/p50/p95 retorno e drawdown, iguais à seção 7 de `correcao_fase1b_circuitbreaker_2026-11-29.md` |

`motivo_decisao` registra explicitamente a fragilidade estatística já
documentada (IC95% do win rate inclui 50%, Sharpe com IC incluindo zero) e
o achado do circuit breaker sem efeito prático nesta amostra (seção 5.1/11
daquele relatório) — nada foi omitido nem suavizado.

---

## 4. Testes criados e resultado

- `tests/test_data_source.py` (7 testes): `YFinanceSource` cumpre
  `MarketDataInterface`; carrega do cache parquet existente sem rede;
  `load_all` cobre os 6 tickers; `engine.data_loader` (wrapper) produz
  DataFrame **idêntico** (`pd.testing.assert_frame_equal`) ao chamar
  `YFinanceSource` diretamente; ticker desconhecido sem cache levanta
  `KeyError`; `PERIODO_PADRAO` inalterado.
- `tests/test_execution.py` (4 testes): 2 casos sintéticos calculados na
  mão (compra com lucro, venda com lucro líquido negativo por custos);
  reprodução exata do **trade #0 real** do backtest histórico (compra,
  2018-01-04, `preco_entrada=78647.0`, `preco_saida=79071.0`,
  `delta_pontos_liquido=417.0`, `resultado_capital=0.5302173000877337`,
  `capital_apos=10000.530217300087`); caso sem custos/slippage (delta
  bruto puro).
- `tests/test_research_memory.py` (4 testes): round-trip completo
  (registra → consulta → compara campo a campo); filtro por `familia`
  e/ou `estado`; IDs incrementam corretamente entre chamadas; consulta
  sem registros devolve lista vazia. Todos usam `monkeypatch` para
  redirecionar o armazenamento para `tmp_path`, sem tocar no arquivo real.

```
pytest tests/ -v   (apos limpar __pycache__/.pytest_cache)
31 passed in 2.51s
```

Os 16 testes anteriores (7 `test_agents.py` + 1 `test_backtest.py` + 8
`test_risk_agent.py`) continuam passando **sem nenhuma alteração** nos
seus próprios arquivos — confirmando que a refatoração não quebrou
nenhum comportamento coberto por eles.

---

## 5. Verificação número-a-número (critério de aceite: ZERO mudança)

### 5.1 — Backtest completo

| Métrica | Fase 1b (antes desta refatoração) | Após Fase 0+1 (este trabalho) | Idêntico? |
|---|---|---|---|
| N trades | 120 | 120 | sim |
| Win rate | 55,00% (0.55) | 55,00% (0.55) | sim |
| Profit factor | 1,0985511650827589 | 1,0985511650827589 | sim |
| Expectancy | 0,06249617766477407 | 0,06249617766477407 | sim |
| Max drawdown | -0,0019385432770400064 | -0,0019385432770400064 | sim |
| Sharpe | 0,08860142927282917 | 0,08860142927282917 | sim |
| Maior sequência de perdas | 5 | 5 | sim |

Valores extraídos de `data/processed/backtest_summary.json` **antes** de
qualquer alteração de código (capturado como baseline no início desta
tarefa) e **depois** de toda a refatoração — byte a byte idênticos em
todos os campos numéricos de ponta flutuante (sem arredondamento, 16
dígitos significativos coincidindo).

### 5.2 — Monte Carlo (5.000 cenários, seed=42 fixo em `engine/montecarlo.py`)

| Métrica | Antes | Depois | Idêntico? |
|---|---|---|---|
| Retorno p5 | -0,0040820553867853045 | -0,0040820553867853045 | sim |
| Retorno p50 | 0,0007216818217672881 | 0,0007216818217672881 | sim |
| Retorno p95 | 0,005444174219155312 | 0,005444174219155312 | sim |
| Drawdown p5 | -0,005368511146074533 | -0,005368511146074533 | sim |
| Drawdown p50 | -0,00242413579189483 | -0,00242413579189483 | sim |
| Drawdown p95 | -0,0010167790641925714 | -0,0010167790641925714 | sim |

Idêntico porque o seed é fixo e o conjunto de 120 trades (entrada do
bootstrap) não mudou em nenhum valor.

### 5.3 — Dashboard

`streamlit run dashboard/app.py --server.headless true` (porta 8765):
subiu sem erro; `curl -s -o /dev/null -w "%{http_code}"` retornou
**HTTP 200**; processo Streamlit confirmado finalizado depois (nenhum
processo `python`/`streamlit` remanescente).

### 5.4 — `engine/simulate.py`

Executado **2 vezes consecutivas**: ambas sem erro, mesma data de
referência (2026-11-27), mesma decisão do comitê ("nenhuma"), mesmo
capital fictício (R$ 10000.00) — consistente com o comportamento já
documentado (idempotente quando chamado 2x no mesmo dia de pregão mais
recente).

### 5.5 — Memória de pesquisa

```python
from engine.research_memory import consultar_experimentos
consultar_experimentos()  # -> 1 registro, id=1
```

Confirmado: `data/processed/research_memory.json` criado com 1 registro
(`id=1`, `familia="breakout_false_breakout"`, `estado="producao_nao_formalizada"`),
com todos os campos do schema preenchidos e os números idênticos aos
publicados em `docs/correcao_fase1b_circuitbreaker_2026-11-29.md`.

---

## 6. Achado que exige decisão do Rodrigo (não resolvido unilateralmente)

`data/processed/research_memory.json` cai sob a regra existente em
`.gitignore` (`data/processed/*.json`), escrita originalmente para
`backtest_summary.json`/`sim_state.json` — arquivos **regeneráveis**
(produto de rodar `engine.backtest`/`engine.simulate` de novo). A memória
de pesquisa é conceitualmente diferente: **não é regenerável** — se
perdida, o histórico de hipóteses testadas (o próprio propósito desta
Fase 1) se perde com ela. Não alterei `.gitignore` unilateralmente porque
isso não foi pedido explicitamente nesta tarefa e é uma decisão de
política de versionamento, não uma mudança estrutural de código. Fica
para o Rodrigo decidir se `data/processed/research_memory.json` deve
ganhar uma exceção no `.gitignore` (ex: `!data/processed/research_memory.json`)
para ser versionado, diferente dos outros 2 arquivos JSON daquele
diretório.

---

## 7. Resumo

Fase 0 (abstrações) + Fase 1 (memória) implementadas conforme
`docs/roadmap_autonomia_2026-11-29.md` seção 6, sem nenhuma mudança de
comportamento/número em agentes, backtest, métricas ou Monte Carlo — 31
testes passam (16 antigos inalterados + 15 novos), backtest e Monte Carlo
reproduzem os números da Fase 1b byte a byte, dashboard sobe com HTTP 200,
`simulate.py` roda 2x sem erro, e o primeiro registro real da memória de
pesquisa foi migrado através da própria interface nova
(`registrar_experimento`), não escrito manualmente. Nenhum commit foi
feito.
