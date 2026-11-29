# win-quant-lab

Laboratorio multiagente de pesquisa quantitativa para day trade sistematico
no WIN (mini-indice futuro da B3). Projeto separado do "Pregao" (nao toque
em `~/Projects/pregao*`).

**Esta e a V1**: so codigo, backtest historico e simulacao com dinheiro
ficticio. **NENHUMA conexao a corretora ou MT5 nesta fase.** Nenhuma ordem
real e enviada em lugar nenhum deste repositorio.

## Arquitetura: 9 agentes

```
[sp500] [nasdaq] [bitcoin] [ouro] [petroleo]   <- 5 agentes de mercados
   |        |         |        |        |         globais, INDEPENDENTES
   +--------+----+----+--------+--------+
                     |
              [Contexto/Correlacao]        <- consolida as 5 leituras em
                     |                        um cenario risk-on/off
                     v
                 [WIN]  <-------------------- analisa a estrutura propria
                     |                        do WIN; recebe o contexto
                     |                        como FILTRO, nao gatilho
                     v
                [Risco]  <------------------- aprova/veta/ajusta tamanho
                     |
                     v
               [Comite]  <------------------- decisao final consolidada,
                                               com justificativa completa
                                               e rastreavel (nunca caixa
                                               preta)
```

**Regra de ouro:** informacao externa de um agente e filtro/contexto para
outro, nunca gatilho automatico e cego. O agente WIN pode confirmar ou
divergir do contexto global -- divergir so reduz confianca, nunca bloqueia
por si so. Quem pode bloquear uma operacao e sempre o agente de Risco.

Cada agente e uma classe/funcao Python pura (dataclasses em
`agents/base.py`), sem nenhum framework externo de agentes. Isso mantem
todo o pipeline auditavel: dada uma `CommitteeDecision`, e possivel
reconstruir exatamente por que ela foi tomada (ver `justificativa`).

## Limitacoes conhecidas da V1 (leia antes de usar)

1. **WIN e um PROXY temporario.** O contrato futuro WIN (mini-indice B3)
   nao tem fonte gratuita de historico diario via yfinance. Usamos
   `^BVSP` (Ibovespa a vista) no lugar dele em TODO o pipeline (dados,
   agente WIN, backtest, simulacao, dashboard). Isso esta documentado em
   `engine/data_loader.py` e `agents/win_agent.py`. Quando houver conexao
   MT5 (fase futura, fora de escopo desta entrega), o ticker/fonte deve
   ser substituido pelo contrato real.
2. **Barras diarias, nao intraday.** Fontes gratuitas (yfinance) so tem
   intraday rico para ~60 dias; diario tem anos de historico, necessario
   para Monte Carlo e testes de robustez estatistica. Day trade real
   eventualmente vai precisar de dados intraday -- fora de escopo da V1.
3. **Sem corretora/MT5.** `engine/simulate.py` so reaplica o pipeline
   sobre o dado mais recente disponivel via yfinance e grava o resultado
   em `data/processed/sim_state.json`. Nao ha envio de ordens.
4. **Setup unico: Breakout/False Breakout.** Unica linha de pesquisa
   implementada nesta V1 (ver `research/001-breakout-false-breakout/`).
   Trend Following, Mean Reversion e WDO ficam para entregas futuras.
5. **Hipoteses simples, nao definitivas.** Toda logica de agente aqui e um
   ponto de partida documentado (ver `docs/research_log.md`), nao uma
   conclusao de pesquisa validada.
6. **Saida de trade simplificada.** Backtest e simulacao usam holding de 1
   barra (sem stop/alvo dinamico) -- ver `engine/backtest.py`.

## Estrutura de pastas

```
win-quant-lab/
  data/raw/            cache parquet por ticker (gerado por engine/data_loader.py)
  data/processed/       sim_state.json, backtest_summary.json
  agents/                9 agentes (dataclasses em base.py)
  engine/                data_loader, backtest, metrics, montecarlo, simulate
  research/              hipoteses de pesquisa documentadas
  dashboard/             Streamlit
  docs/                  diario de pesquisa
  tests/                 pytest
```

## Como rodar

### 1. Instalar dependencias

```
pip install -r requirements.txt
```

### 2. Rodar os testes

```
pytest tests/ -v
```

### 3. Baixar/atualizar dados (6 tickers, ~10 anos, diario)

```
python -m engine.data_loader
```

Mapa de tickers:

| nome      | ticker   |
|-----------|----------|
| sp500     | ^GSPC    |
| nasdaq    | ^IXIC    |
| bitcoin   | BTC-USD  |
| ouro      | GC=F     |
| petroleo  | CL=F     |
| win       | ^BVSP (PROXY -- ver limitacoes acima) |

### 4. Rodar o backtest historico (9 agentes, dia a dia)

```
python -m engine.backtest
```

Imprime um resumo de metricas (win rate, profit factor, expectancy, max
drawdown, Sharpe, distribuicao de ganhos/perdas, maior sequencia de
perdas, desempenho por regime de contexto) e grava
`data/processed/backtest_summary.json` (inclui Monte Carlo) para o
dashboard.

### 5. Rodar Monte Carlo isoladamente (opcional)

```
python -m engine.montecarlo
```

Bootstrap de 5.000 cenarios sobre os trades do ultimo backtest; imprime
percentis de retorno final e drawdown maximo.

### 6. Rodar a simulacao ("modo sombra", dinheiro ficticio)

```
python -m engine.simulate
```

Roda o pipeline completo sobre o dado mais recente e grava/atualiza
`data/processed/sim_state.json`. Pode ser chamado repetidamente (ex: uma
vez por dia) sem duplicar estado.

### 7. Rodar o dashboard

```
streamlit run dashboard/app.py
```

Mostra a leitura dos 6 agentes de mercado, o cenario do agente de
Contexto, a ultima decisao do Comite com justificativa completa, a equity
curve ficticia e as metricas do backtest/Monte Carlo. A interface deixa
explicito que e simulacao, sem dinheiro real e sem conexao a corretora.

## Linha de pesquisa 001: Breakout / False Breakout

Ver `research/001-breakout-false-breakout/hypothesis.md` para a pergunta
de pesquisa, hipoteses (H1 volume, H2 regime de contexto, H3 reteste),
variaveis e o criterio objetivo de "confirmado" vs "falso" usado no
codigo (`agents/win_agent.py`).
