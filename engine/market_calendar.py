"""
Calendario de pregao -- Paper Trading Intraday (missao 2026-11-30,
`docs/auditoria_paper_trading_intraday_2026-11-30.md`).

Verificacao SIMPLES de "mercado aberto agora": segunda a sexta,
10h00-17h00 horario de Brasilia (America/Sao_Paulo), baseado no horario
observado do proprio ^BVSP via yfinance (ultima barra intraday real
~16h59 -- ver auditoria secao 2.1).

## Limitacao explicita (nao resolvida por este modulo)

NAO ha calendario de feriados da B3 aqui -- `mercado_aberto_agora()`
retorna True num feriado de segunda a sexta dentro do horario, mesmo
que a B3 esteja fechada nesse dia. Resolver isso exigiria uma fonte de
feriados (ex: biblioteca `exchange_calendars` ou tabela estatica
mantida a mao) -- fora do escopo desta entrega. O motor de paper
trading trata isso com seguranca: se o mercado "parecer" aberto mas o
yfinance nao trouxer nenhuma barra nova, o ciclo so loga
"sem_novo_candle" e nao abre posicao nenhuma -- um feriado nao detectado
nao causa decisao fabricada sobre dado inexistente, so um ciclo
ocioso.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from zoneinfo import ZoneInfo

FUSO_B3 = ZoneInfo("America/Sao_Paulo")
HORA_ABERTURA = time(10, 0)
HORA_FECHAMENTO = time(17, 0)
DIAS_PREGAO = frozenset({0, 1, 2, 3, 4})  # segunda=0 ... domingo=6 (datetime.weekday())


@dataclass
class StatusMercado:
    aberto: bool
    motivo: str
    agora_b3: datetime


def status_mercado(agora: datetime | None = None) -> StatusMercado:
    """Avalia se o pregao (sessao do ^BVSP, usada como proxy do WIN)
    esta aberto no instante `agora` (default: agora mesmo, UTC convertido
    para America/Sao_Paulo). Sem calendario de feriados -- ver docstring
    do modulo."""
    if agora is None:
        agora = datetime.now(FUSO_B3)
    else:
        agora = agora.astimezone(FUSO_B3) if agora.tzinfo else agora.replace(tzinfo=FUSO_B3)

    if agora.weekday() not in DIAS_PREGAO:
        return StatusMercado(aberto=False, motivo="fim de semana", agora_b3=agora)

    hora_atual = agora.time()
    if hora_atual < HORA_ABERTURA:
        return StatusMercado(aberto=False, motivo=f"antes da abertura ({HORA_ABERTURA})", agora_b3=agora)
    if hora_atual >= HORA_FECHAMENTO:
        return StatusMercado(aberto=False, motivo=f"depois do fechamento ({HORA_FECHAMENTO})", agora_b3=agora)

    return StatusMercado(aberto=True, motivo="dentro do horario de pregao (seg-sex, sem feriados)", agora_b3=agora)


def mercado_aberto_agora(agora: datetime | None = None) -> bool:
    return status_mercado(agora).aberto
