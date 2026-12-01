"""
Metricas de avaliacao do backtest a partir do DataFrame de trades produzido
por engine/backtest.py: win rate, profit factor, expectancy, max drawdown,
Sharpe ratio anualizado, distribuicao de ganhos/perdas, maior sequencia de
perdas consecutivas, e quebra de desempenho por regime de contexto
(risk-on vs risk-off vs neutro).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

DIAS_UTEIS_ANO = 252


def win_rate(trades: pd.DataFrame) -> float:
    if trades.empty:
        return 0.0
    return float((trades["resultado_capital"] > 0).mean())


def profit_factor(trades: pd.DataFrame) -> float:
    if trades.empty:
        return 0.0
    ganhos = trades.loc[trades["resultado_capital"] > 0, "resultado_capital"].sum()
    perdas = -trades.loc[trades["resultado_capital"] < 0, "resultado_capital"].sum()
    if perdas == 0:
        return float("inf") if ganhos > 0 else 0.0
    return float(ganhos / perdas)


def expectancy(trades: pd.DataFrame) -> float:
    if trades.empty:
        return 0.0
    return float(trades["resultado_capital"].mean())


_Z_IC95 = 1.959963984540054  # z para 95% (distribuicao normal padrao), mesma constante usada
# manualmente em todos os registros existentes de win_rate_ic95_wilson em
# data/processed/research_memory.json (ex: n=120 -> IC95% [46.08%, 63.61%]).


def win_rate_ic95_wilson(acertos: int, n_trades: int) -> tuple[float, float]:
    """Intervalo de confianca de 95% (Wilson score interval) para o win
    rate, dado o numero de trades ganhadores (`acertos`) sobre o total
    (`n_trades`) -- metodo padrao para IC de proporcao em amostra
    pequena (mais robusto que a aproximacao normal simples, que pode
    sair do intervalo [0,1] com poucas observacoes).

    Usado por `research/orquestrador.py` para preencher
    `CriteriosEstrategia.win_rate_ic95` (campo obrigatorio, nao-`None`)
    de forma deterministica a partir dos dados reais -- antes desta
    funcao existir, o IC95% de cada experimento registrado em
    `data/processed/research_memory.json` era calculado a mao, fora do
    repositorio.

    `n_trades=0` retorna `(0.0, 1.0)` (intervalo totalmente nao
    informativo -- correto, nao um valor inventado: sem nenhuma
    observacao, qualquer win rate e igualmente possivel)."""
    if n_trades <= 0:
        return (0.0, 1.0)

    z = _Z_IC95
    p_hat = acertos / n_trades
    denominador = 1 + (z**2) / n_trades
    centro = p_hat + (z**2) / (2 * n_trades)
    margem = z * ((p_hat * (1 - p_hat) / n_trades + (z**2) / (4 * n_trades**2)) ** 0.5)

    limite_inferior = (centro - margem) / denominador
    limite_superior = (centro + margem) / denominador
    return (max(0.0, float(limite_inferior)), min(1.0, float(limite_superior)))


def max_drawdown(equity_curve: pd.Series) -> float:
    """Retorna o drawdown maximo como fracao (negativo) do pico."""
    if equity_curve.empty:
        return 0.0
    pico = equity_curve.cummax()
    drawdown = (equity_curve - pico) / pico
    return float(drawdown.min())


def sharpe_ratio(
    trades: pd.DataFrame,
    capital_inicial: float,
    equity_curve: pd.Series | None = None,
) -> float | None:
    """Sharpe ratio anualizado, calculado sobre a serie de RETORNOS DIARIOS
    DA EQUITY SIMULADA -- nao sobre os retornos por-trade.

    Metodologia (correcao da auditoria 2026-11-29, secao 3.3): `equity_curve`
    deve trazer um valor de capital para CADA dia avaliado pelo backtest
    (nao so os dias em que houve trade). Nos dias sem posicao aberta o
    capital nao muda (retorno diario = 0); no dia em que o resultado de um
    trade e computado, o retorno diario reflete esse resultado sobre a
    equity do dia anterior. A partir dessa serie:
        retorno_diario[t] = (equity[t] - equity[t-1]) / equity[t-1]
        Sharpe = (media / desvio dos retornos diarios) * sqrt(252)
    Anualizar por sqrt(252) so e correto porque a serie usada aqui E de
    fato diaria (uma observacao por dia de pregao avaliado) -- a versao
    anterior anualizava retornos por-trade como se cada trade fosse 1 dia,
    o que inflava o Sharpe em ~14,7x (ver auditoria, secao 3.3) porque a
    frequencia real de trades e muito menor que 1/dia.

    Se `equity_curve` nao for fornecida ou nao tiver pontos suficientes
    (menos de 2 dias) para construir essa serie diaria, o Sharpe NAO pode
    ser calculado por essa metodologia -- retorna None (o chamador deve
    exibir isso como "indisponivel", nunca inventar uma anualizacao
    alternativa)."""
    if trades.empty:
        return 0.0
    if equity_curve is None or len(equity_curve) < 2:
        return None
    retornos_diarios = equity_curve.sort_index().pct_change().dropna()
    if retornos_diarios.empty:
        return None
    desvio = retornos_diarios.std()
    if desvio == 0 or np.isnan(desvio):
        return 0.0
    media = retornos_diarios.mean()
    return float((media / desvio) * np.sqrt(DIAS_UTEIS_ANO))


def sortino_ratio(
    trades: pd.DataFrame,
    capital_inicial: float,
    equity_curve: pd.Series | None = None,
) -> float | None:
    """Sortino ratio anualizado -- mesma metodologia/serie do `sharpe_ratio`
    (retornos DIARIOS da equity simulada, nao por-trade), mas o denominador
    usa so o DESVIO-PADRAO DOS RETORNOS NEGATIVOS (downside deviation) em
    vez do desvio padrao de toda a serie -- penaliza so a volatilidade que
    importa pra quem esta perdendo dinheiro, nao a volatilidade de dias
    positivos (Fase 3, `docs/fase3_sistema_estados_2026-11-29.md`).

    Mesmas condicoes de indisponibilidade do Sharpe: sem `equity_curve`
    diaria suficiente, retorna `None` (nunca inventa anualizacao
    alternativa). Se nao houver NENHUM retorno diario negativo na serie,
    a downside deviation e 0 -- retorna `None` tambem (divisao por zero
    nao e "Sortino infinito util", e um sinal de amostra insuficiente)."""
    if trades.empty:
        return 0.0
    if equity_curve is None or len(equity_curve) < 2:
        return None
    retornos_diarios = equity_curve.sort_index().pct_change().dropna()
    if retornos_diarios.empty:
        return None
    retornos_negativos = retornos_diarios[retornos_diarios < 0]
    if retornos_negativos.empty:
        return None
    downside_deviation = float(np.sqrt((retornos_negativos**2).mean()))
    if downside_deviation == 0 or np.isnan(downside_deviation):
        return None
    media = retornos_diarios.mean()
    return float((media / downside_deviation) * np.sqrt(DIAS_UTEIS_ANO))


def maior_sequencia_perdas(trades: pd.DataFrame) -> int:
    if trades.empty:
        return 0
    maior = atual = 0
    for resultado in trades["resultado_capital"]:
        if resultado < 0:
            atual += 1
            maior = max(maior, atual)
        else:
            atual = 0
    return maior


def distribuicao_ganhos_perdas(trades: pd.DataFrame) -> dict:
    if trades.empty:
        return {}
    resultados = trades["resultado_capital"]
    ganhos = resultados[resultados > 0]
    perdas = resultados[resultados < 0]
    return {
        "n_ganhos": int(len(ganhos)),
        "n_perdas": int(len(perdas)),
        "ganho_medio": float(ganhos.mean()) if len(ganhos) else 0.0,
        "perda_media": float(perdas.mean()) if len(perdas) else 0.0,
        "ganho_maximo": float(ganhos.max()) if len(ganhos) else 0.0,
        "perda_maxima": float(perdas.min()) if len(perdas) else 0.0,
        "desvio_padrao": float(resultados.std()) if len(resultados) > 1 else 0.0,
    }


def desempenho_por_regime(trades: pd.DataFrame) -> dict:
    """Quebra win rate / expectancy / n_trades por regime de contexto
    (risk-on vs risk-off vs neutro), usando a coluna contexto_risk_appetite
    gravada no momento de cada trade."""
    if trades.empty or "contexto_risk_appetite" not in trades.columns:
        return {}
    resultado = {}
    for regime, grupo in trades.groupby("contexto_risk_appetite"):
        resultado[regime] = {
            "n_trades": int(len(grupo)),
            "win_rate": float((grupo["resultado_capital"] > 0).mean()),
            "expectancy": float(grupo["resultado_capital"].mean()),
            "profit_factor": profit_factor(grupo),
        }
    return resultado


def resumo_metricas(trades: pd.DataFrame, capital_inicial: float, equity_curve: pd.Series | None = None) -> str:
    if trades.empty:
        return "Nenhum trade executado no periodo -- sem metricas a reportar."

    # equity_curve_diaria so e confiavel para o Sharpe se o CHAMADOR passou
    # explicitamente a serie diaria completa do backtest (engine/backtest.py).
    # O fallback abaixo (soma cumulativa dos resultados por trade, indexada
    # por ordem de trade, nao por data) serve so para o max_drawdown exibido
    # aqui -- NAO e uma serie diaria e NAO deve alimentar o Sharpe.
    equity_curve_diaria = equity_curve
    if equity_curve is None:
        equity_curve = capital_inicial + trades["resultado_capital"].cumsum()

    sharpe = sharpe_ratio(trades, capital_inicial, equity_curve_diaria)
    sharpe_texto = f"{sharpe:.2f}" if sharpe is not None else "indisponivel (sem serie diaria completa da equity)"

    linhas = [
        "=== Resumo de metricas do backtest ===",
        f"N trades: {len(trades)}",
        f"Win rate: {win_rate(trades):.2%}",
        f"Profit factor: {profit_factor(trades):.2f}",
        f"Expectancy por trade: R$ {expectancy(trades):.2f}",
        f"Max drawdown (equity): {max_drawdown(equity_curve):.2%}",
        f"Sharpe ratio (anualizado por serie diaria completa): {sharpe_texto}",
        f"Maior sequencia de perdas consecutivas: {maior_sequencia_perdas(trades)}",
    ]

    dist = distribuicao_ganhos_perdas(trades)
    if dist:
        linhas.append(
            f"Distribuicao: {dist['n_ganhos']} ganhos (media R$ {dist['ganho_medio']:.2f}) / "
            f"{dist['n_perdas']} perdas (media R$ {dist['perda_media']:.2f}); "
            f"desvio padrao R$ {dist['desvio_padrao']:.2f}"
        )

    regimes = desempenho_por_regime(trades)
    if regimes:
        linhas.append("Desempenho por regime de contexto:")
        for regime, m in regimes.items():
            linhas.append(
                f"  - {regime}: n={m['n_trades']}, win_rate={m['win_rate']:.2%}, "
                f"expectancy=R$ {m['expectancy']:.2f}, profit_factor={m['profit_factor']:.2f}"
            )

    return "\n".join(linhas)
