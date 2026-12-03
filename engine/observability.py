"""
Camada de observabilidade operacional do motor de paper trading (missao
2026-12-02/03 -- "CONCLUIR OBSERVABILIDADE E VALIDAR OPERACAO INTRADAY").

## Principio central (regra explicita do Rodrigo)

"Nao basta mostrar numeros. Os indicadores precisam representar os
eventos reais do motor, sem contadores artificiais ou valores estimados
apresentados como fatos."

Por isso, tudo aqui e DERIVADO de 3 fontes que ja existem e sao
append-only (nunca reescritas): `data/processed/paper_trading_events.jsonl`
(via `ler_eventos`), `data/processed/paper_trading_trades.jsonl` (via
`ler_trades`), e `logs/sync_streamlit.log` (log operacional do
agendador, `scripts/tick_e_sincronizar.ps1`). Este modulo e PURO
READ-ONLY -- nao escreve nada, nao chama `tick()`, nao importa
`engine.paper_trading_engine` alem das funcoes de leitura ja publicas
(`ler_eventos`, `ler_trades`). Zero risco para o motor ao vivo.

## Por que `logs/sync_streamlit.log` e necessario (nao so events.jsonl)

Nem toda chamada real de `tick()` deixa rastro em `events.jsonl`: quando
o candle mais recente ainda e o MESMO do tick anterior (ex: o agendador
rodou mais rapido que a formacao de um candle novo de 5min), o tick
retorna sem registrar nenhum evento novo (ver `paper_trading_engine.py`,
bloco `if candle_novo: _registrar_evento("atualizacao_mercado", ...)`).
Ou seja, "quantos ticks o motor realmente recebeu" so e contavel de
forma completa e honesta pelo log do PROCESSO que invoca `tick()` --
`logs/sync_streamlit.log`, 1 linha "tick executado, exit code = N" por
invocacao real. Metricas de SINAL/CANDLE/BLOQUEIO continuam vindo de
`events.jsonl` (sao sempre registradas quando acontecem).

## Metricas deliberadamente NAO calculadas aqui (limitacao documentada,
nao inventada)

- "Tempo medio de processamento" por ciclo: o motor nao registra
  timestamp de INICIO e FIM de cada tick, so o timestamp de cada evento
  individual -- nao ha como derivar duracao de ciclo sem instrumentar
  `tick()` para medir isso (mudanca de codigo fora do escopo desta
  missao, que e so observabilidade read-only). Fica ausente do
  resultado, nunca estimado.
- "Candles pendentes" (backlog exato no instante da consulta): exigiria
  chamar a fonte de dados ao vivo (`YFinanceIntradaySource`) para saber
  o candle mais recente disponivel AGORA vs. o ultimo processado -- isso
  faz uma chamada de rede, o que este modulo deliberadamente NAO faz
  (mantem o dashboard rapido e sem efeito colateral). Quem quiser esse
  numero especifico pode chamar `engine.paper_trading_engine.health_check()`
  com um valor fresco de `agora`, que ja mede `atraso_minutos_desde_ultimo_candle`
  -- e a aproximacao real e ja validada deste conceito.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from engine.market_calendar import status_mercado

_SYNC_LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "sync_streamlit.log"

_RE_TICK_LINHA = re.compile(r"^\[(?P<ts>[\d\- :]+)\]\s+tick executado, exit code = (?P<exit>-?\d+)\s*$")
_RE_GAP_CANDLES = re.compile(r"^(?P<n>\d+) candles novos desde o ultimo tick")


@dataclass
class ResumoOperacional:
    """Metricas operacionais derivadas de eventos/log REAIS -- nunca
    estimadas. Campos `None` significam "nao instrumentado hoje", nunca
    "zero" (ver docstring do modulo)."""

    # --- Alimentacao de dados (fonte: logs/sync_streamlit.log) ---
    ticks_totais: int | None
    ticks_com_sucesso: int | None
    """exit code == 0 na linha do log -- nao significa "achou candle
    novo", so que o processo `tick()` terminou sem lancar excecao nao
    tratada."""
    ticks_com_falha: int | None
    horario_ultimo_tick: str | None
    idade_ultimo_tick_minutos: float | None

    # --- Alimentacao de dados (fonte: events.jsonl) ---
    desconexoes_total: int
    """Eventos `erro_dados` cuja mensagem NAO contem o marcador
    "dado rejeitado" do sanity-check (engine/price_sanity.py) -- ou
    seja, falha de rede/yfinance generica, nao rejeicao de dado
    corrompido."""
    dados_rejeitados_total: int
    """Eventos `erro_dados` cuja mensagem CONTEM "dado rejeitado"
    (levantado por `engine.price_sanity.validar_candles_ohlc`) --
    dado chegou, mas foi rejeitado pelo sanity-check, nao e falha de
    conexao."""
    reconexoes_total: int
    """Numero de vezes que um evento `erro_dados` foi seguido (mais
    tarde no log) por qualquer evento que NAO seja `erro_dados` --
    aproximacao honesta de "a fonte voltou a responder", nao um
    conceito de rede de baixo nivel (TCP/socket) que o motor nao
    observa diretamente."""
    candles_novos_eventos: int
    """Contagem de eventos `atualizacao_mercado` -- 1 por tick que viu
    um candle mais recente que o ultimo processado. NAO conta
    individualmente cada candle de dentro de um gap (ver
    `candles_novos_estimados_via_gap` para essa aproximacao textual)."""
    candles_novos_estimados_via_gap: int
    """Soma de N extraido da mensagem de cada `gap_de_candles_detectado`
    (`"N candles novos desde o ultimo tick"`) -- parsing de um template
    de string que o PRORIO codigo deste projeto gera de um unico lugar
    (`paper_trading_engine.py`, f-string fixa), nao um log de terceiro
    de formato instavel. Ainda assim e uma aproximacao textual, nao um
    contador estruturado -- documentado como tal, nunca apresentado como
    mais preciso do que e."""

    # --- Processamento (fonte: events.jsonl) ---
    gaps_detectados_total: int
    """Eventos `gap_de_candles_detectado` -- agendador atrasou/maquina
    dormiu e mais de 1 candle novo chegou de uma vez."""
    locks_obsoletos_sobrescritos_total: int
    ciclos_pulados_por_lock_total: int
    """Eventos `ciclo_pulado_lock` -- outro processo (`tick()`) ja
    estava rodando no mesmo instante; este ciclo nao fez nada."""

    # --- Operacao (fonte: events.jsonl) ---
    sinais_identificados_total: int
    """Eventos `analise_agente_win` cujo detalhe NAO e literalmente
    "sem rompimento valido" -- ou seja, o WinAgent detectou uma
    configuracao de entrada (breakout_alta/breakout_baixa), aprovada ou
    nao depois pelo comite/risco."""
    sinais_aprovados_total: int
    """Eventos `decisao_comite` cuja `acao` registrada e "comprar" ou
    "vender" (nao "nenhuma")."""
    sinais_bloqueados_total: int
    """Eventos `entrada_bloqueada`."""
    motivos_bloqueio: dict[str, int]
    """Contagem por motivo de bloqueio (texto completo do campo
    `detalhe` de `entrada_bloqueada`) -- preserva o motivo real
    registrado pelo motor, nunca uma categoria inventada."""
    trades_simulados_total: int
    """Linhas de `paper_trading_trades.jsonl` -- trades FECHADOS. Posicao
    aberta no momento nao conta aqui (ver `engine.paper_trading_engine.ler_estado()`
    para a posicao corrente, se houver)."""
    stops_executados_total: int
    """Trades fechados com `motivo_saida == "stop"`."""
    alvos_atingidos_total: int
    """Trades fechados com `motivo_saida` indicando alvo -- hoje a
    estrategia intraday nao tem alvo de lucro formal (so stop e tempo
    maximo de holding, ver `engine/position_manager.py`), entao este
    campo e esperado ser 0 hoje -- 0 real, nao ausencia de instrumentacao."""

    observacoes: list[str] = field(default_factory=list)


def _linhas_sync_log() -> list[tuple[datetime, int]]:
    """Le `logs/sync_streamlit.log` e retorna (timestamp, exit_code) de
    cada linha "tick executado". Arquivo e local (nao versionado, ver
    `.gitignore`) -- pode nao existir numa maquina nova/worktree; nesse
    caso retorna lista vazia (tratado como "nao instrumentado", nao
    como erro)."""
    if not _SYNC_LOG_PATH.exists():
        return []
    linhas: list[tuple[datetime, int]] = []
    with open(_SYNC_LOG_PATH, "r", encoding="utf-8") as f:
        for linha in f:
            m = _RE_TICK_LINHA.match(linha.strip())
            if not m:
                continue
            try:
                ts = datetime.strptime(m.group("ts"), "%Y-%m-%d %H:%M:%S")
                linhas.append((ts, int(m.group("exit"))))
            except ValueError:
                continue
    return linhas


def calcular_resumo_operacional(
    eventos: list[dict] | None = None,
    trades: list[dict] | None = None,
    agora: datetime | None = None,
) -> ResumoOperacional:
    """Calcula `ResumoOperacional` a partir de eventos/trades/log reais.
    `eventos`/`trades` podem ser injetados (testes); default: le tudo via
    `engine.paper_trading_engine.ler_eventos(limite=None)`/`ler_trades()`
    -- import feito DENTRO da funcao para este modulo nunca importar
    `paper_trading_engine` no nivel de modulo (evita qualquer risco de
    import circular e deixa explicito, no ponto de uso, que isto so
    consome as funcoes de LEITURA publicas, nunca `tick()`)."""
    if eventos is None or trades is None:
        from engine.paper_trading_engine import ler_eventos, ler_trades

        if eventos is None:
            eventos = ler_eventos(limite=None)
        if trades is None:
            trades = ler_trades()

    if agora is None:
        agora = datetime.now(timezone.utc)

    observacoes: list[str] = []

    # --- sync log (ticks reais, inclusive os que nao deixam evento) ---
    linhas_log = _linhas_sync_log()
    if linhas_log:
        ticks_totais = len(linhas_log)
        ticks_com_sucesso = sum(1 for _, exit_code in linhas_log if exit_code == 0)
        ticks_com_falha = ticks_totais - ticks_com_sucesso
        ultimo_ts, _ = linhas_log[-1]
        horario_ultimo_tick = ultimo_ts.isoformat()
        idade_minutos = (datetime.now() - ultimo_ts).total_seconds() / 60.0
    else:
        ticks_totais = ticks_com_sucesso = ticks_com_falha = None
        horario_ultimo_tick = None
        idade_minutos = None
        observacoes.append(
            "logs/sync_streamlit.log nao encontrado nesta maquina/worktree -- "
            "contadores de 'ticks totais' ficam indisponiveis (None), nao estimados."
        )

    # --- events.jsonl ---
    desconexoes = 0
    dados_rejeitados = 0
    candles_novos_eventos = 0
    candles_via_gap = 0
    gaps_total = 0
    locks_obsoletos = 0
    ciclos_pulados = 0
    sinais_identificados = 0
    sinais_bloqueados = 0
    motivos_bloqueio: dict[str, int] = {}
    reconexoes = 0
    aguardando_reconexao = False

    for ev in eventos:
        tipo = ev.get("tipo")
        detalhe = ev.get("detalhe") or ""

        if tipo == "erro_dados":
            aguardando_reconexao = True
            if "dado rejeitado" in detalhe:
                dados_rejeitados += 1
            else:
                desconexoes += 1
        else:
            if aguardando_reconexao:
                reconexoes += 1
                aguardando_reconexao = False

        if tipo == "atualizacao_mercado":
            candles_novos_eventos += 1
        elif tipo == "gap_de_candles_detectado":
            gaps_total += 1
            m = _RE_GAP_CANDLES.match(detalhe)
            if m:
                candles_via_gap += int(m.group("n"))
        elif tipo == "lock_obsoleto_sobrescrito":
            locks_obsoletos += 1
        elif tipo == "ciclo_pulado_lock":
            ciclos_pulados += 1
        elif tipo == "analise_agente_win":
            if detalhe.strip() != "sem rompimento valido":
                sinais_identificados += 1
        elif tipo == "entrada_bloqueada":
            sinais_bloqueados += 1
            motivos_bloqueio[detalhe] = motivos_bloqueio.get(detalhe, 0) + 1

    sinais_aprovados = sum(
        1 for ev in eventos if ev.get("tipo") == "decisao_comite" and ev.get("detalhe") in ("acao=comprar", "acao=vender")
    )

    trades_fechados = list(trades)
    trades_simulados_total = len(trades_fechados)
    stops_executados = sum(1 for t in trades_fechados if t.get("motivo_saida") == "stop")
    alvos_atingidos = sum(1 for t in trades_fechados if t.get("motivo_saida") == "alvo")
    if trades_simulados_total > 0 and alvos_atingidos == 0:
        observacoes.append(
            "0 trades fechados por 'alvo' ate agora -- esperado: a estrategia intraday atual "
            "(engine/position_manager.py) so fecha por stop ou tempo maximo de holding, sem alvo "
            "de lucro formal. Nao e lacuna de instrumentacao, e caracteristica real da estrategia."
        )

    if candles_via_gap and candles_via_gap < candles_novos_eventos:
        # Nao deveria acontecer (gap sempre reporta >= 1 candle novo
        # alem do que o tick ja contaria) -- se acontecer, documenta a
        # inconsistencia em vez de escolher um numero silenciosamente.
        observacoes.append(
            "candles_novos_estimados_via_gap (%d) menor que candles_novos_eventos (%d) -- "
            "inconsistencia entre eventos, investigar antes de confiar nesses dois campos juntos."
            % (candles_via_gap, candles_novos_eventos)
        )

    return ResumoOperacional(
        ticks_totais=ticks_totais,
        ticks_com_sucesso=ticks_com_sucesso,
        ticks_com_falha=ticks_com_falha,
        horario_ultimo_tick=horario_ultimo_tick,
        idade_ultimo_tick_minutos=idade_minutos,
        desconexoes_total=desconexoes,
        dados_rejeitados_total=dados_rejeitados,
        reconexoes_total=reconexoes,
        candles_novos_eventos=candles_novos_eventos,
        candles_novos_estimados_via_gap=candles_via_gap,
        gaps_detectados_total=gaps_total,
        locks_obsoletos_sobrescritos_total=locks_obsoletos,
        ciclos_pulados_por_lock_total=ciclos_pulados,
        sinais_identificados_total=sinais_identificados,
        sinais_aprovados_total=sinais_aprovados,
        sinais_bloqueados_total=sinais_bloqueados,
        motivos_bloqueio=motivos_bloqueio,
        trades_simulados_total=trades_simulados_total,
        stops_executados_total=stops_executados,
        alvos_atingidos_total=alvos_atingidos,
        observacoes=observacoes,
    )


ESTADO_FEED_MERCADO_FECHADO = "mercado_fechado"
ESTADO_FEED_MOTOR_PARADO = "motor_parado"
ESTADO_FEED_FONTE_DESCONECTADA = "fonte_desconectada"
ESTADO_FEED_DADOS_ATRASADOS = "dados_atrasados"
ESTADO_FEED_PROCESSANDO_NORMALMENTE = "processando_normalmente"
ESTADO_FEED_SEM_INFORMACAO = "sem_informacao"
"""Usado quando nao ha dado suficiente para classificar com confianca --
NUNCA tratado como 'processando normalmente' por omissao (regra
explicita do Rodrigo: 'nao classificar periodos sem informacao como
periodos operacionais')."""


def classificar_estado_feed(
    *,
    ultimo_erro: str | None,
    atraso_minutos: float | None,
    atraso_alerta: bool,
    sessao_ativa: bool,
    agora: datetime | None = None,
    limiar_motor_parado_minutos: float = 60.0,
) -> str:
    """Classifica o estado do feed/motor em exatamente 1 dos 6 estados
    nominais pedidos (mercado fechado / motor parado / fonte
    desconectada / dados atrasados / processando normalmente / sem
    informacao). Usa so campos ja reais de `health_check()` -- nao
    chama `tick()`, nao faz rede.

    `limiar_motor_parado_minutos` default = 60min, DELIBERADAMENTE acima
    de `STALENESS_ALERTA_MINUTOS=35` (`engine/paper_trading_engine.py`)
    -- `atraso_alerta` (True quando atraso > 35min) precisa continuar
    alcancavel como 'dados_atrasados' ANTES de escalar para
    'motor_parado'; se este limiar fosse <= 35, 'dados_atrasados' nunca
    seria classificado (sempre pularia direto para 'motor_parado').

    Ordem de precedencia (da mais especifica/grave para a mais
    generica): mercado fechado > fonte desconectada > motor parado >
    dados atrasados > processando normalmente. 'sem informacao' e o
    default quando os dados de entrada nao permitem nenhuma das outras
    classificacoes com confianca (ex: sessao nunca foi iniciada)."""
    status_merc = status_mercado(agora)
    if not status_merc.aberto:
        return ESTADO_FEED_MERCADO_FECHADO

    if not sessao_ativa:
        return ESTADO_FEED_SEM_INFORMACAO

    if ultimo_erro:
        return ESTADO_FEED_FONTE_DESCONECTADA

    if atraso_minutos is None:
        return ESTADO_FEED_SEM_INFORMACAO

    if atraso_minutos > limiar_motor_parado_minutos:
        return ESTADO_FEED_MOTOR_PARADO

    if atraso_alerta:
        return ESTADO_FEED_DADOS_ATRASADOS

    return ESTADO_FEED_PROCESSANDO_NORMALMENTE
