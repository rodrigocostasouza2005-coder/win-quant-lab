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

NOTA (Fase 0, `docs/roadmap_autonomia_2026-11-29.md` secao 6, item 1): a
logica de carregamento/cache que vivia aqui foi movida para
`engine/data_source.py` (`YFinanceSource`, implementando o protocolo
`MarketDataInterface`). Este modulo agora e so um WRAPPER fino que
delega para `YFinanceSource`, mantido para nao quebrar nenhum import
existente em `agents/`, `engine/backtest.py`, `engine/simulate.py` e
`tests/`. `TICKERS`/`PERIODO_PADRAO`/`load_ticker`/`load_all` continuam
se comportando exatamente como antes.
"""

from __future__ import annotations

import pandas as pd

from engine.data_source import PERIODO_PADRAO, TICKERS, YFinanceSource

_source = YFinanceSource()


def load_ticker(nome: str, ticker: str | None = None, period: str = PERIODO_PADRAO, refresh: bool = False) -> pd.DataFrame:
    """Carrega o historico diario de um ticker, usando cache em parquet.

    nome: chave usada no cache (ex: "sp500"). Se `ticker` nao for passado,
    tenta resolver via TICKERS[nome].
    refresh: se True, ignora o cache e baixa novamente via yfinance.

    Wrapper fino sobre `YFinanceSource.load` (ver engine/data_source.py) --
    comportamento identico ao desta funcao antes da Fase 0.
    """
    return _source.load(nome, periodo=period, ticker=ticker, refresh=refresh)


def load_all(period: str = PERIODO_PADRAO, refresh: bool = False) -> dict[str, pd.DataFrame]:
    """Carrega os 6 tickers do mapa TICKERS. Retorna dict nome -> DataFrame OHLCV."""
    return _source.load_all(periodo=period, refresh=refresh)


if __name__ == "__main__":
    dados = load_all()
    for nome, df in dados.items():
        print(f"{nome} ({TICKERS[nome]}): {len(df)} barras, {df.index[0].date()} a {df.index[-1].date()}")
