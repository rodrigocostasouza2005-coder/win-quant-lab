"""
Sanity check de preco para candles OHLC (missao 2026-11-30 -- gap real
encontrado em auditoria do feed intraday do WIN: nenhuma validacao
impedia um candle com preco <= 0 ou um salto implausivel de chegar ate
o motor de decisao/execucao do paper trading).

Duas validacoes, cada uma documentada separadamente porque sao
HEURISTICAS calibradas contra o dado real do laboratorio -- nao uma
verdade absoluta de mercado, podem precisar recalibracao:

1. Preco (Open/High/Low/Close) <= 0: usado SO para o WIN (nunca para os
   outros mercados de contexto do ContextAgent). Confirmado empiricamente
   que o Ibovespa (`^BVSP`, usado como proxy do WIN) nunca foi <= 0 em
   toda sua historia real cacheada neste projeto -- entao, para o WIN,
   preco <= 0 e sempre um sinal de dado corrompido, nunca um evento real
   de mercado. Isso NAO vale para todo instrumento: `CL=F` (petroleo,
   1 dos 5 mercados de contexto) foi a -37.63 em 2020-04-20, um evento
   REAL de mercado (contrato futuro expirando com oferta>demanda
   extrema) -- por isso esta validacao NUNCA deve ser aplicada aos
   outros mercados de contexto, so ao WIN.

2. Salto percentual |Close_t / Close_(t-1) - 1| acima de `limiar_salto_pct`:
   heuristico, calibrado por chamador (ver constantes em
   `engine/intraday_data_source.py` e `engine/data_source.py`) -- o
   limiar certo depende da granularidade (5min vs. diario) e da
   volatilidade historica real do instrumento. Pode precisar
   recalibracao se o comportamento real do mercado mudar.
"""

from __future__ import annotations

import pandas as pd


def validar_candles_ohlc(df: pd.DataFrame, *, limiar_salto_pct: float, contexto: str) -> None:
    """Levanta `RuntimeError` se `df` tiver qualquer candle com preco
    <= 0 ou salto de `Close` acima de `limiar_salto_pct` entre barras
    consecutivas. Nao modifica `df`; `contexto` e so para a mensagem de
    erro (ex: "intraday win (^BVSP)")."""
    if df.empty:
        return

    colunas_preco = [c for c in ("Open", "High", "Low", "Close") if c in df.columns]
    if colunas_preco:
        nao_positivos = (df[colunas_preco] <= 0).any(axis=1)
        if nao_positivos.any():
            idx_exemplo = df.index[nao_positivos][0]
            raise RuntimeError(
                f"{contexto}: candle com preco <= 0 detectado em {idx_exemplo} -- "
                "dado rejeitado (sanity check de preco, ver engine/price_sanity.py)."
            )

    if "Close" in df.columns and len(df) > 1:
        saltos = df["Close"].pct_change().abs()
        saltos_invalidos = saltos[saltos > limiar_salto_pct]
        if not saltos_invalidos.empty:
            idx_exemplo = saltos_invalidos.index[0]
            pct_exemplo = saltos_invalidos.iloc[0]
            raise RuntimeError(
                f"{contexto}: salto implausivel de preco ({pct_exemplo:.1%}) detectado em "
                f"{idx_exemplo} (limiar={limiar_salto_pct:.0%}) -- dado rejeitado "
                "(sanity check de preco, heuristico -- ver engine/price_sanity.py)."
            )
