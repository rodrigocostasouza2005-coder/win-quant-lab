"""
Camada de proveniencia de dados (missao 2026-11-30 -- ver
`docs/decisao_fonte_dados_win_2026-11-30.md`): torna EXPLICITA e
ESTRUTURAL uma limitacao que antes era apenas implicita -- todo o
laboratorio usa `^BVSP` (Ibovespa a vista, via yfinance) como substituto
do contrato futuro WIN (mini-indice B3) em preco de execucao, stop, P&L
e backtest.

## Por que isto existe

Pesquisa feita em 2026-11-30 (ver o doc de decisao citado acima) concluiu
que NAO existe hoje nenhuma fonte real, gratuita, automatizavel e
legitima (sem violar Termos de Servico e sem exigir corretora/MT5, que
sao banidos por regra absoluta do usuario) para dado INTRADAY do
contrato WIN. Em vez de deixar essa limitacao implicita -- um comentario
em docstring que ninguem e obrigado a reler antes de confiar no sistema
-- este modulo formaliza o status do dado como um VALOR DE CODIGO que o
resto do sistema (ex: `engine.paper_trading_engine`) pode consultar e
usar para BLOQUEAR decisoes, nao so documentar.

## Garantia central

`classificar_fonte_win_atual()` SEMPRE retorna `status=DataStatus.PROXY`
hoje -- deliberadamente NAO existe nenhum caminho de codigo aqui que
possa retornar `REAL`. Isso e travado por teste
(`tests/test_data_provenance.py`). Quando (e se) uma fonte real for
plugada no futuro (ex: BRAPI.dev para o caso diario, ou um provedor
comercial tipo Nelogica/Cedro para intraday), esta funcao precisa ser
REESCRITA para refletir isso -- o status nao e uma configuracao lida de
algum lugar, e um reflexo hardcoded do estado real e atual do projeto.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum


class DataStatus(str, Enum):
    """Status de confiabilidade de uma cotacao/feed para uso em decisao.

    REAL: dado do proprio instrumento/contrato, de fonte autorizada, com
        frescor adequado ao uso pretendido (ex: intraday para decisao
        intraday).
    DELAYED: dado REAL do instrumento certo, mas com atraso conhecido e
        aceitavel para o uso (ex: 15min de delay de uma fonte paga).
    STALE: o feed deveria estar fresco mas esta mais atrasado do que o
        aceitavel (agendador parado, cache velho servido como se fosse
        atual).
    PROXY: dado de um instrumento DIFERENTE usado como substituto (ex:
        `^BVSP` no lugar do contrato futuro WIN) -- e o status do
        laboratorio HOJE, sempre.
    UNAVAILABLE: nenhum dado pode ser obtido da fonte configurada.
    """

    REAL = "REAL"
    DELAYED = "DELAYED"
    STALE = "STALE"
    PROXY = "PROXY"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class QuoteProvenance:
    """Metadado de proveniencia de UMA cotacao/feed -- de onde veio, o
    que e (ou nao e) de verdade, e quao confiavel e para alimentar uma
    decisao de abertura de posicao."""

    ativo: str
    bolsa: str
    tipo: str
    contrato: str | None
    vencimento: date | None
    fonte: str
    timestamp_cotacao: datetime
    timestamp_ingestao: datetime
    timeframe: str
    status: DataStatus


def classificar_fonte_win_atual(
    *,
    timestamp_cotacao: datetime | None = None,
    timeframe: str = "5m",
) -> QuoteProvenance:
    """Classifica a fonte de dados do WIN usada HOJE pelo laboratorio
    (yfinance + `^BVSP`).

    SEMPRE retorna `status=DataStatus.PROXY`. `contrato` e `vencimento`
    sao sempre `None` porque o dado usado (`^BVSP`, indice a vista) nao
    tem contrato nem vencimento -- um contrato WIN real teria ambos (ex:
    "WINZ26", vencimento no ultimo dia util do mes de referencia). Nao
    ha parametro algum que faca esta funcao retornar `REAL` hoje -- ver
    docstring do modulo.
    """
    agora = datetime.now(timezone.utc)
    return QuoteProvenance(
        ativo="WIN",
        bolsa="B3",
        tipo="futuro",
        contrato=None,
        vencimento=None,
        fonte=(
            "yfinance (^BVSP, Ibovespa a vista) -- PROXY, NAO e o contrato "
            "futuro WIN. Ver docs/decisao_fonte_dados_win_2026-11-30.md."
        ),
        timestamp_cotacao=timestamp_cotacao if timestamp_cotacao is not None else agora,
        timestamp_ingestao=agora,
        timeframe=timeframe,
        status=DataStatus.PROXY,
    )
