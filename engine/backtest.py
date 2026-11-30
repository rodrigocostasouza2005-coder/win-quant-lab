"""
Motor de backtest: itera dia a dia sobre o historico comum dos 6 ativos,
roda os 9 agentes em sequencia para cada dia, grava toda CommitteeDecision
e simula um trade fictício no WIN (proxy ^BVSP) quando a acao e
"comprar"/"vender".

Custos aproximados (documentados, ajustaveis):
- custo_fixo_pontos: aproxima corretagem + emolumentos B3 por operacao,
  expresso em PONTOS do indice (nao em R$), porque nesta V1 o ativo
  operado e o proxy ^BVSP (pontos de indice), nao o contrato WIN real (que
  tem valor financeiro por ponto definido pela B3). Quando a fonte de
  dados for substituida pelo WIN real, estes custos devem ser recalculados
  em R$/contrato.
- slippage_pontos: alguns pontos de deslizamento assumidos na entrada e na
  saida.

Fase 2 do roadmap (`docs/roadmap_autonomia_2026-11-29.md`, secao 5): o
trade fictício agora e gerenciado por `engine.position_manager`
(`abrir_posicao`/`avaliar_saida`) -- stop por ATR(14) ou saida por tempo
maximo de `MAX_BARRAS_HOLDING` barras, em vez do holding fixo de 1 barra
da V1/Fase 0+1. Enquanto uma posicao esta aberta sendo gerenciada, o
motor NAO abre um novo trade (garantia de "nunca duas entradas
sobrepostas" preservada) -- mas os 9 agentes continuam sendo avaliados
normalmente todo dia (mesma convencao de `engine/simulate.py`), so a
ABERTURA de um novo trade e que fica condicionada a `posicao is None`.
Ver docs/fase2_position_manager_2026-11-29.md para o detalhamento.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from agents.base import CommitteeDecision
from agents.committee_agent import CommitteeAgent
from agents.context_agent import ContextAgent
from agents.market_agent import MarketAgent
from agents.risk_agent import EstadoRisco, RiskAgent
from agents.strategy import EstrategiaSinal
from agents.win_agent import WinAgent
from engine.data_loader import TICKERS, load_all
from engine.execution import simular_fechamento
from engine.position_manager import PosicaoAberta, abrir_posicao, avaliar_saida

MERCADOS_GLOBAIS = ["sp500", "nasdaq", "bitcoin", "ouro", "petroleo"]
WIN_NOME = "win"

CUSTO_FIXO_PONTOS = 5.0  # aproxima corretagem + emolumentos B3, em pontos de indice
SLIPPAGE_PONTOS = 2.0
CAPITAL_INICIAL_PADRAO = 10_000.0
JANELA_MINIMA_BARRAS = 260  # ~1 ano de aquecimento para SMA50/vol historica terem sentido


@dataclass
class ResultadoBacktest:
    trades: pd.DataFrame
    decisoes: list[CommitteeDecision] = field(default_factory=list)
    capital_inicial: float = CAPITAL_INICIAL_PADRAO
    equity_curve: pd.Series = field(default_factory=pd.Series)


def _alinhar_datas(dados: dict[str, pd.DataFrame]) -> pd.DatetimeIndex:
    datas = None
    for df in dados.values():
        idx = df.index
        datas = idx if datas is None else datas.intersection(idx)
    return datas.sort_values()


def run_backtest(
    dados: dict[str, pd.DataFrame] | None = None,
    capital_inicial: float = CAPITAL_INICIAL_PADRAO,
    n_lookback_win: int = 20,
    multiplicador_atr_stop: float | None = None,
    estrategia_win: EstrategiaSinal | None = None,
) -> ResultadoBacktest:
    """`multiplicador_atr_stop`:so para analise de sensibilidade de
    parametro (Fase 3, `docs/fase3_sistema_estados_2026-11-29.md`) -- `None`
    (padrao) preserva o comportamento de producao exato, usando o
    `MULTIPLICADOR_ATR_STOP` default de `engine.position_manager.abrir_posicao`.
    Nunca usado para "otimizar" o parametro de producao, so para medir
    robustez (o valor de producao continua sendo o default do modulo).

    `estrategia_win`: Fase 4 (`docs/fase4_segunda_familia_estrategia_2026-11-29.md`)
    -- permite rodar o backtest com uma familia de estrategia diferente do
    breakout (ex: `agents.strategy.EstrategiaMeanReversion`). `None`
    (padrao) usa o breakout de producao, via `WinAgent(n_lookback=...)`
    exatamente como antes desta fase -- nenhum comportamento de producao
    muda."""
    if dados is None:
        dados = load_all()

    faltando = set(TICKERS) - set(dados)
    if faltando:
        raise ValueError(f"faltam dados para: {faltando}")

    datas_comuns = _alinhar_datas(dados)
    if len(datas_comuns) <= JANELA_MINIMA_BARRAS + 2:
        raise ValueError("historico comum insuficiente para rodar o backtest")

    agentes_mercado = {nome: MarketAgent(TICKERS[nome], nome) for nome in MERCADOS_GLOBAIS}
    context_agent = ContextAgent()
    win_agent = WinAgent(TICKERS[WIN_NOME], WIN_NOME, n_lookback=n_lookback_win, estrategia=estrategia_win)
    risk_agent = RiskAgent()
    committee_agent = CommitteeAgent()

    estado_risco = EstadoRisco()
    capital = capital_inicial
    equity_pontos = []  # (data, capital)
    decisoes: list[CommitteeDecision] = []
    trades: list[dict] = []

    df_win = dados[WIN_NOME]
    dia_anterior: pd.Timestamp | None = None

    posicao: PosicaoAberta | None = None
    trade_em_andamento: dict | None = None

    for i in range(JANELA_MINIMA_BARRAS, len(datas_comuns)):
        data_atual = datas_comuns[i]

        if dia_anterior is not None and data_atual.normalize() != dia_anterior.normalize():
            estado_risco.novo_dia(data_atual)
        dia_anterior = data_atual

        leituras_globais = {}
        for nome, agente in agentes_mercado.items():
            janela = dados[nome].loc[:data_atual]
            if len(janela) < JANELA_MINIMA_BARRAS:
                continue
            leituras_globais[nome] = agente.read(janela)

        if len(leituras_globais) < len(MERCADOS_GLOBAIS):
            equity_pontos.append((data_atual, capital))
            continue  # ainda sem historico suficiente em algum mercado global

        contexto = context_agent.consolidate(leituras_globais)

        janela_win = df_win.loc[:data_atual]
        if len(janela_win) < JANELA_MINIMA_BARRAS:
            equity_pontos.append((data_atual, capital))
            continue
        sinal = win_agent.read(janela_win, contexto)
        risco = risk_agent.decide(sinal, estado_risco)
        decisao = committee_agent.decide(data_atual.date(), contexto, sinal, risco)
        decisoes.append(decisao)

        # Gerencia a posicao aberta (se houver) ANTES de considerar um novo
        # sinal -- enquanto ela estiver aberta, nenhum novo trade e aberto
        # (nunca duas entradas sobrepostas, igual a garantia da V1).
        equity_dia = capital
        if posicao is not None:
            barra_atual = df_win.loc[data_atual]
            resultado_saida = avaliar_saida(posicao, barra_atual)
            if resultado_saida is not None:
                preco_saida = resultado_saida["preco_saida"]
                fechamento = simular_fechamento(
                    preco_entrada=posicao.preco_entrada,
                    preco_saida=preco_saida,
                    direcao=posicao.direcao,
                    custo_pontos=CUSTO_FIXO_PONTOS,
                    slippage_pontos=SLIPPAGE_PONTOS,
                    capital=capital,
                    tamanho_fracao=trade_em_andamento["tamanho_fracao_capital"],
                )
                delta_pontos_liquido = fechamento["delta_pontos_liquido"]
                resultado_capital = fechamento["resultado_capital"]
                capital = fechamento["capital_apos"]
                # resultado em fracao do capital alocado nesta operacao (tamanho = fracao do capital total)
                resultado_fracao_capital_total = resultado_capital / capital_inicial

                estado_risco.registrar_resultado(resultado_fracao_capital_total, risk_agent.limite_perdas_consecutivas)

                trades.append(
                    {
                        **trade_em_andamento,
                        "data_saida": data_atual.date().isoformat(),
                        "preco_saida": float(preco_saida),
                        "delta_pontos_liquido": float(delta_pontos_liquido),
                        "resultado_capital": float(resultado_capital),
                        "capital_apos": float(capital),
                        "motivo_saida": resultado_saida["motivo"],
                    }
                )
                posicao = None
                trade_em_andamento = None
                equity_dia = capital
            else:
                # Posicao ainda aberta: marca a mercado pelo Close do dia
                # (sem custo/slippage -- isso so se aplica na realizacao),
                # reaproveitando simular_fechamento. Sem isso a equity_curve
                # ficaria artificialmente flat durante o holding (ate 5
                # barras), escondendo risco/drawdown real do Sharpe e do
                # max_drawdown -- nao altera `capital` (so realiza no fechamento
                # de fato), so o ponto de equity reportado para este dia.
                preco_atual = float(barra_atual["Close"])
                marcacao = simular_fechamento(
                    preco_entrada=posicao.preco_entrada,
                    preco_saida=preco_atual,
                    direcao=posicao.direcao,
                    custo_pontos=0.0,
                    slippage_pontos=0.0,
                    capital=capital,
                    tamanho_fracao=trade_em_andamento["tamanho_fracao_capital"],
                )
                equity_dia = marcacao["capital_apos"]

        elif decisao.acao in ("comprar", "vender"):
            preco_entrada = float(df_win["Close"].loc[data_atual])
            sinal_direcao = 1 if decisao.acao == "comprar" else -1
            historico_ate_entrada = df_win.loc[:data_atual]

            kwargs_abertura = {}
            if multiplicador_atr_stop is not None:
                kwargs_abertura["multiplicador_atr"] = multiplicador_atr_stop
            posicao = abrir_posicao(
                data_entrada=data_atual,
                preco_entrada=preco_entrada,
                direcao=sinal_direcao,
                df_atv_historico_ate_entrada=historico_ate_entrada,
                **kwargs_abertura,
            )
            trade_em_andamento = {
                "data_entrada": data_atual.date().isoformat(),
                "direcao": decisao.direcao,
                "preco_entrada": preco_entrada,
                "tamanho_fracao_capital": float(risco.tamanho),
                "contexto_risk_appetite": contexto.risk_appetite,
                "confianca_comite": decisao.confianca,
            }

        equity_pontos.append((data_atual, equity_dia))

    # Posicao eventualmente ainda aberta ao final dos dados disponiveis
    # (stop nunca disparou e os 5 dias de tempo maximo nao couberam antes
    # do fim do historico) NAO e fechada artificialmente -- fica de fora
    # de `trades` (nenhum trade fictício sem um motivo de saida real). Ver
    # docs/fase2_position_manager_2026-11-29.md secao de decisoes de design.

    trades_df = pd.DataFrame(
        trades,
        columns=[
            "data_entrada",
            "data_saida",
            "direcao",
            "preco_entrada",
            "preco_saida",
            "delta_pontos_liquido",
            "tamanho_fracao_capital",
            "resultado_capital",
            "capital_apos",
            "contexto_risk_appetite",
            "confianca_comite",
            "motivo_saida",
        ],
    )

    if equity_pontos:
        datas_eq, valores_eq = zip(*equity_pontos)
        equity_curve = pd.Series(valores_eq, index=pd.DatetimeIndex(datas_eq), name="equity")
    else:
        equity_curve = pd.Series(dtype=float, name="equity")

    return ResultadoBacktest(
        trades=trades_df,
        decisoes=decisoes,
        capital_inicial=capital_inicial,
        equity_curve=equity_curve,
    )


def _salvar_resumo_json(resultado: ResultadoBacktest, caminho) -> None:
    """Grava um resumo das metricas + equity curve (+ Monte Carlo, se
    disponivel) em JSON para o dashboard (dashboard/app.py) consumir sem
    precisar re-rodar o backtest."""
    import json

    from engine.metrics import (
        distribuicao_ganhos_perdas,
        expectancy,
        desempenho_por_regime,
        max_drawdown,
        maior_sequencia_perdas,
        profit_factor,
        sharpe_ratio,
        win_rate,
    )
    from engine.montecarlo import run_montecarlo

    trades = resultado.trades
    sharpe = sharpe_ratio(trades, resultado.capital_inicial, resultado.equity_curve)
    resumo = {
        "n_trades": int(len(trades)),
        "win_rate": win_rate(trades),
        "profit_factor": profit_factor(trades) if not trades.empty else 0.0,
        "expectancy": expectancy(trades),
        "max_drawdown": max_drawdown(resultado.equity_curve),
        # Sharpe anualizado sobre a serie de retornos DIARIOS da equity
        # simulada (nao por-trade) -- ver docstring de engine/metrics.sharpe_ratio.
        # None quando a serie diaria completa nao estiver disponivel; nesse
        # caso o dashboard deve exibir "indisponivel", nunca um numero
        # calculado com anualizacao alternativa.
        "sharpe_ratio": sharpe,
        "sharpe_indisponivel_motivo": (
            None
            if sharpe is not None
            else "serie diaria completa da equity nao disponivel para calcular o Sharpe"
        ),
        "maior_sequencia_perdas": maior_sequencia_perdas(trades),
        "distribuicao": distribuicao_ganhos_perdas(trades),
        "desempenho_por_regime": desempenho_por_regime(trades),
    }

    if len(resultado.equity_curve):
        resumo["equity_curve"] = {
            "datas": [d.date().isoformat() for d in resultado.equity_curve.index],
            "valores": [float(v) for v in resultado.equity_curve.values],
        }

    if not trades.empty:
        mc = run_montecarlo(trades, resultado.capital_inicial)
        ret_p = mc.percentis_retorno()
        dd_p = mc.percentis_drawdown()
        resumo["montecarlo"] = {
            "n_simulacoes": mc.n_simulacoes,
            "retorno_p5": ret_p[5],
            "retorno_p50": ret_p[50],
            "retorno_p95": ret_p[95],
            "drawdown_p5": dd_p[5],
            "drawdown_p50": dd_p[50],
            "drawdown_p95": dd_p[95],
        }

    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(resumo, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    from pathlib import Path

    from engine.metrics import resumo_metricas

    resultado = run_backtest()
    print(f"Decisoes avaliadas: {len(resultado.decisoes)}")
    print(f"Trades executados: {len(resultado.trades)}")
    if len(resultado.equity_curve):
        print(f"Capital inicial: {resultado.capital_inicial:.2f}")
        print(f"Capital final:   {resultado.equity_curve.iloc[-1]:.2f}")
    print()
    print(resumo_metricas(resultado.trades, resultado.capital_inicial, resultado.equity_curve))

    caminho_resumo = Path(__file__).resolve().parent.parent / "data" / "processed" / "backtest_summary.json"
    _salvar_resumo_json(resultado, caminho_resumo)
    print(f"\nResumo gravado em {caminho_resumo}")
