"""
Fonte de dados INTRADAY (Paper Trading, missao 2026-11-30 --
`docs/auditoria_paper_trading_intraday_2026-11-30.md`, secao 2.1).

Extensao do padrao `MarketDataInterface` (`engine/data_source.py`) --
MESMO espirito (Protocol, implementacao via yfinance), mas um contrato
SEPARADO (`IntradayDataInterface`) porque a granularidade (`interval`)
e um parametro de primeira classe aqui, nao um detalhe interno fixo
como em `YFinanceSource` (que sempre usa "1d").

## Decisao de interval/periodo (documentada, testada empiricamente)

Testado em 2026-11-30 contra `yfinance`:
  - interval="1m": ~7 dias de historico disponivel.
  - interval="5m": ~60 dias de historico disponivel.
  - interval="15m": ~60 dias de historico disponivel.

Padrao escolhido: `INTERVAL_PADRAO = "5m"`, `PERIODO_PADRAO = "60d"` --
60 dias de barras de 5 minutos dao aquecimento suficiente para
ATR(14)/SMA(50) em escala intraday sem o ruido excessivo de 1 minuto.
`1m` fica disponivel como opcao explicita, nao como padrao.

## Achado critico: Volume intraday do WIN (proxy ^BVSP) e SEMPRE ZERO

Confirmado empiricamente (nao e amostra ruim -- 2091 de 2091 barras
testadas com Volume=0). Documentado em detalhe na auditoria. Qualquer
estrategia que dependa de confirmacao de volume (ex:
`agents.strategy.EstrategiaBreakoutFalseBreakout`) precisa ser
instanciada com `exigir_volume=False` para operar em modo intraday --
ver `agents/strategy.py`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

import pandas as pd
import yfinance as yf

from engine.price_sanity import normalizar_ordem_e_duplicatas, validar_candles_ohlc

INTERVAL_PADRAO = "5m"
PERIODO_PADRAO = "60d"

LIMIAR_SALTO_PCT_INTRADAY = 0.10
"""Heuristico (missao 2026-11-30, gap real de auditoria -- ver
`engine/price_sanity.py`): 10% de variacao Close-a-Close entre barras de
5min do WIN e um limiar GENEROSO (movimento intraday tipico e muito
menor que isso) escolhido para pegar corrupcao de dado obvia (ex: digito
duplicado, zero espurio, erro de unidade) sem bloquear movimento real de
mercado mesmo em dia de alta volatilidade. Pode precisar calibracao --
NAO e uma verdade absoluta."""

JANELA_SALTO_INTRADAY = 300
"""Limita a verificacao de salto (LIMIAR_SALTO_PCT_INTRADAY) as ultimas
300 barras de 5min (~3 pregoes inteiros) -- bem mais que o necessario
para ATR(14)/SMA(50)/lookback de 20 barras das estrategias atuais, mas
exclui anomalias antigas (semanas atras) que, de outra forma, travariam
TODO tick futuro so por ainda estarem dentro da janela de cache de 60
dias. Corrige incidente real de 2026-12-01 (ver docstring de
`engine/price_sanity.py`): um salto generico de 15.8% num candle de
2026-10-26 travou o motor de paper trading por mais de 1h sem gestao de
posicao, so porque esse candle ainda estava nos 60 dias de historico."""

_INTRADAY_CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "raw" / "intraday"


@runtime_checkable
class IntradayDataInterface(Protocol):
    def load_intraday(
        self, nome: str, ticker: str, interval: str = INTERVAL_PADRAO, periodo: str = PERIODO_PADRAO
    ) -> pd.DataFrame: ...


class YFinanceIntradaySource:
    """Implementacao via yfinance. Diferente de `YFinanceSource`
    (dados diarios, cache permanente em parquet): aqui o cache e so
    best-effort (grava em `data/raw/intraday/<nome>_<interval>.parquet`
    para debug/inspecao, mas SEMPRE busca dado fresco de rede -- modo
    intraday nao pode servir dado de ontem como se fosse de agora)."""

    def __init__(self, cache_dir: Path | None = None):
        self._cache_dir = cache_dir if cache_dir is not None else _INTRADAY_CACHE_DIR

    def load_intraday(
        self, nome: str, ticker: str, interval: str = INTERVAL_PADRAO, periodo: str = PERIODO_PADRAO
    ) -> pd.DataFrame:
        df = yf.download(ticker, period=periodo, interval=interval, auto_adjust=True, progress=False)
        if df is None or df.empty:
            raise RuntimeError(
                f"yfinance nao retornou dados intraday para ticker={ticker} "
                f"(nome={nome}, interval={interval}, periodo={periodo})"
            )

        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        df = df[["Open", "High", "Low", "Close", "Volume"]].copy()
        df.index.name = "Datetime"

        df = normalizar_ordem_e_duplicatas(df, contexto=f"intraday {nome} ({ticker}, interval={interval})")

        validar_candles_ohlc(
            df,
            limiar_salto_pct=LIMIAR_SALTO_PCT_INTRADAY,
            janela_salto=JANELA_SALTO_INTRADAY,
            contexto=f"intraday {nome} ({ticker}, interval={interval})",
        )

        try:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            df.to_parquet(self._cache_dir / f"{nome}_{interval}.parquet")
        except Exception:  # noqa: BLE001 -- cache e so para debug, nunca bloqueia o load real
            pass

        return df
