"""
Interface de fonte de dados de mercado (`MarketDataInterface`) e sua unica
implementacao atual (`YFinanceSource`).

Fase 0 do roadmap (`docs/roadmap_autonomia_2026-11-29.md`, secao 6, item 1):
isto e refatoracao estrutural PURA. A logica que antes vivia dentro de
`engine/data_loader.py::load_ticker` foi movida para dentro de
`YFinanceSource.load`, preservando EXATAMENTE o mesmo comportamento (mesmo
cache parquet em data/raw/, mesmos tickers de `TICKERS`, mesma chamada a
`yfinance.download(..., interval="1d", ...)`). Nenhum numero de backtest
muda por causa deste arquivo.

Por que isto existe: hoje so existe uma fonte (yfinance, dados diarios
publicos). Quando uma fonte MT5 (ou outra) existir no futuro, ela so
precisa implementar `MarketDataInterface.load(nome, periodo)` -- nada em
`agents/`, `engine/backtest.py` ou `engine/simulate.py` precisa saber qual
fonte concreta esta por tras da interface.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

import pandas as pd
import yfinance as yf

TICKERS = {
    "sp500": "^GSPC",
    "nasdaq": "^IXIC",
    "bitcoin": "BTC-USD",
    "ouro": "GC=F",
    "petroleo": "CL=F",
    "win": "^BVSP",  # PROXY TEMPORARIO -- ver docstring de engine/data_loader.py
}

PERIODO_PADRAO = "10y"

_RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"


@runtime_checkable
class MarketDataInterface(Protocol):
    """Contrato minimo que qualquer fonte de dados de mercado deve cumprir.

    `load(nome, periodo)` deve devolver um DataFrame OHLCV (colunas Open,
    High, Low, Close, Volume; indice DatetimeIndex) para o ativo
    identificado por `nome`. E a unica operacao exigida pelo pipeline de
    agentes/backtest hoje -- qualquer fonte futura (ex: MT5) implementa
    isto e pode substituir `YFinanceSource` sem tocar em agents/ nem em
    engine/backtest.py / engine/simulate.py.
    """

    def load(self, nome: str, periodo: str = PERIODO_PADRAO) -> pd.DataFrame: ...


class YFinanceSource:
    """Implementacao via yfinance, com cache local em parquet.

    Comportamento preservado 1:1 em relacao ao antigo
    `engine.data_loader.load_ticker`:
      - cache em `data/raw/<nome>.parquet`;
      - resolucao de ticker via `TICKERS[nome]` quando `ticker` nao e
        passado explicitamente;
      - `yf.download(ticker, period=periodo, interval="1d", auto_adjust=True, progress=False)`;
      - normalizacao de colunas MultiIndex (quando o yfinance retorna isso);
      - selecao final das colunas OHLCV e grava do cache.
    """

    def __init__(self, tickers: dict[str, str] | None = None, raw_dir: Path | None = None):
        self.tickers = tickers if tickers is not None else TICKERS
        self._raw_dir = raw_dir if raw_dir is not None else _RAW_DIR

    def _cache_path(self, nome: str) -> Path:
        return self._raw_dir / f"{nome}.parquet"

    def load(
        self,
        nome: str,
        periodo: str = PERIODO_PADRAO,
        ticker: str | None = None,
        refresh: bool = False,
    ) -> pd.DataFrame:
        if ticker is None:
            if nome not in self.tickers:
                raise KeyError(f"Ticker desconhecido para nome='{nome}'. Use um de {list(self.tickers)} ou passe `ticker=`.")
            ticker = self.tickers[nome]

        self._raw_dir.mkdir(parents=True, exist_ok=True)
        caminho = self._cache_path(nome)

        if caminho.exists() and not refresh:
            df = pd.read_parquet(caminho)
            df.index = pd.to_datetime(df.index)
            return df

        df = yf.download(ticker, period=periodo, interval="1d", auto_adjust=True, progress=False)
        if df is None or df.empty:
            raise RuntimeError(f"yfinance nao retornou dados para ticker={ticker} (nome={nome})")

        # yfinance pode retornar colunas MultiIndex (ticker, campo) para alguns
        # casos; normaliza para colunas simples OHLCV.
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        df = df[["Open", "High", "Low", "Close", "Volume"]].copy()
        df.index.name = "Date"
        df.to_parquet(caminho)
        return df

    def load_all(self, periodo: str = PERIODO_PADRAO, refresh: bool = False) -> dict[str, pd.DataFrame]:
        return {nome: self.load(nome, periodo=periodo, ticker=ticker, refresh=refresh) for nome, ticker in self.tickers.items()}
