"""
Agente de mercado generico, reusado pelos 5 agentes de mercados globais
(S&P 500, Nasdaq, Bitcoin, Ouro, Petroleo) e tambem pela leitura propria do
agente WIN (que depois adiciona a logica de breakout em cima desta leitura
base -- ver agents/win_agent.py).

Cada instancia de MarketAgent e independente: nao ha estado compartilhado
entre mercados, nao ha hierarquia. O agente de Contexto e que consolida as
leituras depois (agents/context_agent.py).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from agents.base import MarketRead

# Limiares usados nesta V1 (hipoteses simples, documentadas -- ver
# research/001-breakout-false-breakout/hypothesis.md e docs/research_log.md).
SMA_RAPIDA = 20
SMA_LENTA = 50
ROC_JANELA = 10
VOL_JANELA_ATUAL = 20  # janela p/ medir a vol "atual" (desvio padrao de retornos)
VOL_JANELA_HISTORICA = 504  # ~2 anos de pregao, usada como referencia de percentil
ANOMALY_JANELA = 20
ANOMALY_ZSCORE_LIMIAR = 2.0
STRENGTH_JANELA = 20


def _trend(df: pd.DataFrame) -> str:
    sma_rapida = df["Close"].rolling(SMA_RAPIDA).mean()
    sma_lenta = df["Close"].rolling(SMA_LENTA).mean()
    if pd.isna(sma_rapida.iloc[-1]) or pd.isna(sma_lenta.iloc[-1]):
        return "neutro"
    diff = sma_rapida.iloc[-1] - sma_lenta.iloc[-1]
    # banda morta de 0.1% do preco para evitar "neutro" virar ruido puro
    banda = 0.001 * df["Close"].iloc[-1]
    if diff > banda:
        return "alta"
    if diff < -banda:
        return "baixa"
    return "neutro"


def _momentum(df: pd.DataFrame) -> tuple[float, str]:
    close = df["Close"]
    if len(close) <= ROC_JANELA or pd.isna(close.iloc[-1 - ROC_JANELA]):
        return 0.0, "neutro"
    roc = float((close.iloc[-1] / close.iloc[-1 - ROC_JANELA] - 1.0) * 100.0)
    if roc > 3.0:
        categoria = "forte_alta"
    elif roc > 0.5:
        categoria = "alta"
    elif roc < -3.0:
        categoria = "forte_baixa"
    elif roc < -0.5:
        categoria = "baixa"
    else:
        categoria = "neutro"
    return roc, categoria


def _vol_regime(df: pd.DataFrame) -> tuple[str, float]:
    """Percentil da volatilidade (desvio padrao dos retornos diarios na
    janela recente) frente a distribuicao historica das mesmas janelas.
    Divisao em tercis: baixa / normal / alta.
    """
    retornos = df["Close"].pct_change()
    vol_rolante = retornos.rolling(VOL_JANELA_ATUAL).std()
    vol_rolante = vol_rolante.dropna()
    if len(vol_rolante) < 30:
        return "normal", 0.5

    janela_hist = vol_rolante.iloc[-VOL_JANELA_HISTORICA:]
    vol_atual = vol_rolante.iloc[-1]
    percentil = float((janela_hist <= vol_atual).mean())

    if percentil <= 1 / 3:
        regime = "baixa"
    elif percentil >= 2 / 3:
        regime = "alta"
    else:
        regime = "normal"
    return regime, percentil


def _anomaly(df: pd.DataFrame) -> tuple[bool, float]:
    retornos = df["Close"].pct_change()
    janela = retornos.iloc[-(ANOMALY_JANELA + 1):-1]
    if len(janela) < 5 or janela.std() == 0 or pd.isna(janela.std()):
        return False, 0.0
    ultimo_retorno = retornos.iloc[-1]
    z = float((ultimo_retorno - janela.mean()) / janela.std())
    return bool(abs(z) > ANOMALY_ZSCORE_LIMIAR), z


def _strength(df: pd.DataFrame) -> float:
    """Retorno acumulado na janela recente comparado com a media historica
    dos retornos acumulados na mesma janela (forca relativa a propria
    historia do ativo, nao a outro ativo)."""
    close = df["Close"]
    ret_acumulado = close.pct_change(STRENGTH_JANELA)
    if len(ret_acumulado.dropna()) < 30:
        return 0.0
    atual = ret_acumulado.iloc[-1]
    media_historica = ret_acumulado.dropna().mean()
    if pd.isna(atual):
        return 0.0
    return float((atual - media_historica) * 100.0)


class MarketAgent:
    """Agente de leitura de UM mercado. Uso: `MarketAgent("^GSPC", "sp500").read(df)`."""

    def __init__(self, ticker: str, nome: str):
        self.ticker = ticker
        self.nome = nome

    def read(self, df: pd.DataFrame) -> MarketRead:
        if df is None or len(df) < SMA_LENTA + 1:
            raise ValueError(
                f"Historico insuficiente para {self.nome} ({self.ticker}): "
                f"{0 if df is None else len(df)} barras (minimo {SMA_LENTA + 1})"
            )

        trend = _trend(df)
        momentum_valor, momentum_categoria = _momentum(df)
        vol_regime, vol_percentil = _vol_regime(df)
        anomaly_flag, anomaly_zscore = _anomaly(df)
        strength = _strength(df)

        data_ref = df.index[-1]
        data_ref_str = (
            data_ref.strftime("%Y-%m-%d") if hasattr(data_ref, "strftime") else str(data_ref)
        )

        return MarketRead(
            nome=self.nome,
            ticker=self.ticker,
            data_referencia=data_ref_str,
            trend=trend,
            momentum_valor=momentum_valor,
            momentum_categoria=momentum_categoria,
            vol_regime=vol_regime,
            vol_percentil=vol_percentil,
            anomaly_flag=anomaly_flag,
            anomaly_zscore=anomaly_zscore,
            strength=strength,
        )
