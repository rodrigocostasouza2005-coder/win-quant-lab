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

from engine.price_sanity import normalizar_ordem_e_duplicatas, validar_candles_ohlc

LIMIAR_SALTO_PCT_DIARIO_WIN = 0.25
"""Heuristico (missao 2026-11-30, gap real de auditoria -- ver
`engine/price_sanity.py`): 25% de variacao Close-a-Close entre barras
DIARIAS do WIN (proxy ^BVSP). Calibrado empiricamente contra os ~10 anos
de dado real ja cacheado neste projeto -- o maior salto diario real
observado foi ~14,8% (2020-03-12, crash do COVID); 25% da margem
confortavel acima do pior caso historico real, sem ficar tao solto que
pare de pegar corrupcao obvia de dado (ex: erro de casa decimal). NAO e
aplicado aos outros 5 mercados de contexto (sp500/nasdaq/bitcoin/ouro/
petroleo) -- alguns deles tem saltos diarios reais e legitimos bem
maiores (ex: bitcoin ja teve >35% em 1 dia real) que invalidariam esse
limiar para eles; o preco <= 0 tambem NAO se aplica a eles (petroleo
foi a -37.63 em 2020-04-20, um evento REAL de mercado, nao corrupcao).
Esta validacao e deliberadamente restrita ao WIN -- e o unico ativo cujo
preco esta diretamente ligado a execucao/stop/P&L deste laboratorio."""

JANELA_SALTO_DIARIO_WIN = 252
"""Limita a verificacao de salto (LIMIAR_SALTO_PCT_DIARIO_WIN) aos
ultimos 252 pregoes (~1 ano) do cache de 10 anos -- mesma correcao
aplicada ao path intraday apos o incidente real de 2026-12-01 (ver
`engine/price_sanity.py` e `engine/intraday_data_source.py`): sem isto,
UMA UNICA anomalia antiga (ex: erro de dado de alguns anos atras, ja
sem relevancia para nenhum indicador usado hoje) travaria TODA carga
futura do cache, mesmo sem nenhum problema no dado recente."""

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
            df = normalizar_ordem_e_duplicatas(df, contexto=f"daily {nome} ({ticker}) [cache]")
            if nome == "win":
                validar_candles_ohlc(
                    df,
                    limiar_salto_pct=LIMIAR_SALTO_PCT_DIARIO_WIN,
                    contexto=f"daily {nome} ({ticker}) [cache]",
                    janela_salto=JANELA_SALTO_DIARIO_WIN,
                )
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
        df = normalizar_ordem_e_duplicatas(df, contexto=f"daily {nome} ({ticker})")
        if nome == "win":
            # Validacao restrita ao WIN -- ver docstring de
            # LIMIAR_SALTO_PCT_DIARIO_WIN sobre por que os outros 5
            # mercados de contexto (ex: petroleo, que teve preco real
            # negativo em 2020) NAO passam por esta checagem.
            validar_candles_ohlc(
                df,
                limiar_salto_pct=LIMIAR_SALTO_PCT_DIARIO_WIN,
                contexto=f"daily {nome} ({ticker})",
                janela_salto=JANELA_SALTO_DIARIO_WIN,
            )
        df.to_parquet(caminho)
        return df

    def load_all(self, periodo: str = PERIODO_PADRAO, refresh: bool = False) -> dict[str, pd.DataFrame]:
        return {nome: self.load(nome, periodo=periodo, ticker=ticker, refresh=refresh) for nome, ticker in self.tickers.items()}
