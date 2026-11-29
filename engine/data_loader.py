"""
Carregamento e cache de dados de mercado via yfinance.

Mapa de tickers (6 mercados usados pelo pipeline de 9 agentes):
  sp500     -> ^GSPC
  nasdaq    -> ^IXIC
  bitcoin   -> BTC-USD
  ouro      -> GC=F
  petroleo  -> CL=F
  win       -> ^BVSP   (PROXY TEMPORARIO -- ver aviso abaixo)

AVISO IMPORTANTE SOBRE O "win": o contrato futuro WIN (mini-indice B3) nao
tem fonte gratuita de historico diario via yfinance. Usamos ^BVSP (Ibovespa
a vista) como placeholder temporario para desenvolver e validar o pipeline
nesta V1. Isso deve ser substituido pelo contrato WIN real quando houver
conexao MT5 (fase futura, fora de escopo desta entrega). Ver tambem
agents/win_agent.py e README.md.

Barras DIARIAS (nao intraday): fontes gratuitas (yfinance) so tem intraday
rico para ~60 dias; diario tem anos de historico, essencial para Monte
Carlo e testes de robustez estatistica nesta fase de pesquisa.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import yfinance as yf

TICKERS = {
    "sp500": "^GSPC",
    "nasdaq": "^IXIC",
    "bitcoin": "BTC-USD",
    "ouro": "GC=F",
    "petroleo": "CL=F",
    "win": "^BVSP",  # PROXY TEMPORARIO -- ver docstring do modulo
}

PERIODO_PADRAO = "10y"

_RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"


def _cache_path(nome: str) -> Path:
    return _RAW_DIR / f"{nome}.parquet"


def load_ticker(nome: str, ticker: str | None = None, period: str = PERIODO_PADRAO, refresh: bool = False) -> pd.DataFrame:
    """Carrega o historico diario de um ticker, usando cache em parquet.

    nome: chave usada no cache (ex: "sp500"). Se `ticker` nao for passado,
    tenta resolver via TICKERS[nome].
    refresh: se True, ignora o cache e baixa novamente via yfinance.
    """
    if ticker is None:
        if nome not in TICKERS:
            raise KeyError(f"Ticker desconhecido para nome='{nome}'. Use um de {list(TICKERS)} ou passe `ticker=`.")
        ticker = TICKERS[nome]

    _RAW_DIR.mkdir(parents=True, exist_ok=True)
    caminho = _cache_path(nome)

    if caminho.exists() and not refresh:
        df = pd.read_parquet(caminho)
        df.index = pd.to_datetime(df.index)
        return df

    df = yf.download(ticker, period=period, interval="1d", auto_adjust=True, progress=False)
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


def load_all(period: str = PERIODO_PADRAO, refresh: bool = False) -> dict[str, pd.DataFrame]:
    """Carrega os 6 tickers do mapa TICKERS. Retorna dict nome -> DataFrame OHLCV."""
    return {nome: load_ticker(nome, ticker, period=period, refresh=refresh) for nome, ticker in TICKERS.items()}


if __name__ == "__main__":
    dados = load_all()
    for nome, df in dados.items():
        print(f"{nome} ({TICKERS[nome]}): {len(df)} barras, {df.index[0].date()} a {df.index[-1].date()}")
