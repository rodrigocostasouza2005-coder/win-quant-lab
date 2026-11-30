"""
Paper Trading Engine -- simulacao CONTINUA durante o pregao (missao
2026-11-30, `docs/auditoria_paper_trading_intraday_2026-11-30.md`).

SOMENTE SIMULACAO: zero dinheiro real, zero conexao a corretora/MT5,
zero ordem enviada. Mesmo nivel de seguranca do modo sombra diario
(`engine/simulate.py`) -- a diferenca e granularidade (candles
intraday, tipicamente 5 minutos) e persistencia de posicao ao longo de
VARIOS ticks dentro do mesmo pregao, nao so entre dias.

## Por que isto NAO contradiz o estado VALIDATION do breakout (Fase 3)

`engine/strategy_state.py` classificou o breakout como VALIDATION, nao
promovido a PAPER_TRADING -- aquele "PAPER_TRADING" e um ESTADO FORMAL
de uma estrategia (precisa de evidencia estatistica suficiente). Este
modulo e a INFRAESTRUTURA de paper trading em si (simulacao continua,
sem dinheiro real) -- rodar esta infraestrutura sobre o breakout nao e
"pular" a Fase 3, e o MECANISMO pelo qual a Fase 3 ganharia, com o
tempo, evidencia out-of-sample real e genuina (coletada ao vivo, nao
retroativa) para reavaliar a promocao. Nenhuma execucao real decorre
disto em nenhuma hipotese.

## Decisao: 1 instrumento, 1 estrategia, 1 posicao simultanea (por design)

Hoje o laboratorio so tem o WIN (proxy ^BVSP) e so o breakout tem
evidencia suficiente para operar continuamente (as outras 3 familias
sao REJECTED/RESEARCH, ver Fases 4/4b/4c). `MAX_POSICOES_SIMULTANEAS=1`
nao e uma limitacao arbitraria -- e o reflexo exato de "1 instrumento x
1 estrategia" nesta versao. Quando (e se) houver mais de 1 bot/estrategia
viva, o Portfolio Manager (`engine/portfolio_manager.py`, Fase 5) e quem
decide alocacao entre eles -- fora do escopo deste motor.

## Hipotese de execucao (documentada, nao escondida) + atraso MEDIDO da fonte de dados

Entrada e saida por tempo maximo executam no CLOSE do candle que gerou
o sinal/evento -- a MESMA convencao ja usada em `engine/backtest.py` e
`engine/simulate.py` (nao e uma mudanca para este motor). Isto e uma
aproximacao: em producao real, so se sabe que um candle "fechou" quando
o PROXIMO candle comeca a se formar -- executar exatamente no Close
registrado seria, em teoria, antecipar esse instante. Isso NUNCA e
look-ahead (o tick so usa o candle mais recente ja disponivel na
fonte), mas a MAGNITUDE do atraso importa para interpretar o sistema
corretamente -- e foi MEDIDA, nao suposta:

**Achado empirico (2026-11-30, 10h05-10h30 B3, 6 ticks reais)**: o
candle mais recente que o yfinance entrega para `^BVSP` intraday fica
~20,1 minutos ATRAS do horario real no momento do tick (desvio <3min
entre as 6 medicoes -- extremamente consistente, nao e ruido de rede
pontual). Ou seja: este NAO e um sistema de decisao em tempo real no
sentido estrito -- e uma simulacao que reage a informacao de mercado
com ~20 minutos de atraso estrutural, inerente a fonte de dados
gratuita usada (nao ao agendador nem ao motor). `health_check()`
(`STALENESS_ALERTA_MINUTOS=35`) foi calibrado com base nesta medicao,
para nao confundir o atraso estrutural ESPERADO com uma falha real do
agendador.

Saida por STOP e diferente: usa o proprio `nivel_stop` (nao o Close),
ja documentado em `engine/position_manager.py`. Nenhuma execucao usa
preco de uma barra ainda nao observada pelo tick atual -- a limitacao
aqui e de FRESCOR do dado disponivel, nao de look-ahead.

## Volume intraday desativado (achado empirico, nao escondido)

O WinAgent intraday usa `agents.strategy.EstrategiaBreakoutFalseBreakout(
exigir_volume=False)` -- Volume do proxy ^BVSP e SEMPRE ZERO em dado
intraday via yfinance (auditoria secao 2.2). Cada sinal gerado documenta
isso explicitamente no proprio `motivo`.

## Gate de proveniencia de dados (missao 2026-11-30)

`tick()` so abre NOVA posicao se `engine.data_provenance.classificar_fonte_win_atual()`
retornar `status` REAL ou DELAYED. Hoje isso SEMPRE bloqueia (o projeto
usa `^BVSP` como PROXY, nunca REAL) -- ver
`docs/decisao_fonte_dados_win_2026-11-30.md`. Posicoes JA abertas
continuam sendo geridas normalmente (stop, tempo maximo, fechamento de
pregao) -- o gate protege SO a abertura de posicao nova, nunca a gestao
de uma posicao existente.
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import pandas as pd

from agents.base import ContextRead
from agents.committee_agent import CommitteeAgent
from agents.context_agent import ContextAgent
from agents.market_agent import MarketAgent
from agents.risk_agent import EstadoRisco, RiskAgent
from agents.strategy import EstrategiaBreakoutFalseBreakout
from agents.win_agent import WinAgent
from engine.backtest import CUSTO_FIXO_PONTOS, MERCADOS_GLOBAIS, SLIPPAGE_PONTOS
from engine.data_loader import TICKERS, load_all
from engine.data_provenance import DataStatus, classificar_fonte_win_atual
from engine.execution import simular_fechamento
from engine.intraday_data_source import INTERVAL_PADRAO, PERIODO_PADRAO, YFinanceIntradaySource
from engine.market_calendar import status_mercado
from engine.position_manager import PosicaoAberta, abrir_posicao, avaliar_saida

_PROCESSED_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"
STATE_PATH = _PROCESSED_DIR / "paper_trading_state.json"
TRADES_LOG_PATH = _PROCESSED_DIR / "paper_trading_trades.jsonl"
EVENTS_LOG_PATH = _PROCESSED_DIR / "paper_trading_events.jsonl"
LOCK_PATH = _PROCESSED_DIR / "paper_trading.lock"
KILL_SWITCH_PATH = _PROCESSED_DIR / "paper_trading_kill_switch.flag"
"""Dedicado a este motor -- separado do kill switch do modo sombra
diario (`engine.scheduler.KILL_SWITCH_PATH`) porque sao 2 sistemas
independentes (granularidades/sessoes diferentes); acionar um nao deve
silenciosamente afetar o outro."""

CAPITAL_INICIAL_PADRAO = 10_000.0
MAX_BARRAS_HOLDING_INTRADAY = 12  # 12 x 5min = 60 minutos
MULTIPLICADOR_ATR_STOP_INTRADAY = 2.0
PERIODO_ATR_INTRADAY = 14  # 14 x 5min = 70 minutos
COOLDOWN_BARRAS_APOS_SAIDA = 1  # nao reabre no mesmo candle em que uma posicao acabou de fechar
INTERVALO_REFRESH_CONTEXTO = timedelta(minutes=30)
LOCK_STALE_APOS_SEGUNDOS = 120
MAX_POSICOES_SIMULTANEAS = 1  # ver docstring do modulo -- 1 instrumento x 1 estrategia nesta versao
STALENESS_ALERTA_MINUTOS = 35
"""Usado por health_check() -- ver docstring da funcao.

Valor calibrado por MEDICAO EMPIRICA REAL (nao suposicao): em
2026-11-30, 10h05-10h30, 6 ticks reais consecutivos contra o yfinance
mostraram um atraso ESTRUTURAL e MUITO consistente de ~20,1 minutos
entre o horario real e o candle mais recente disponivel (desvio <3min
entre as 6 medicoes) -- nao e lentidao do agendador, e uma
caracteristica da fonte de dados gratuita em si (ver
docs/auditoria_operacional_paper_trading_2026-11-30.md, secao
"Achado critico"). Um limiar de 20min (o valor original, antes desta
medicao) dispararia alerta falso SEMPRE, mesmo com o sistema
funcionando perfeitamente -- 35min da margem pra ~3 ticks (15min) de
atraso REAL alem do atraso estrutural conhecido antes de alertar."""

WIN_NOME = "win"


class LockAtivoError(Exception):
    """Outro processo (PID diferente) detem o lock e nao esta obsoleto."""


@dataclass
class EstadoSessao:
    """Estado persistido entre ticks -- `data/processed/paper_trading_state.json`."""

    sessao_id: str | None = None
    sessao_ativa: bool = False
    pausar_novas_entradas: bool = False
    ultimo_erro: str | None = None
    capital_inicial: float = CAPITAL_INICIAL_PADRAO
    capital_atual: float = CAPITAL_INICIAL_PADRAO
    capital_dia_inicio: float = CAPITAL_INICIAL_PADRAO
    data_sessao_dia: str | None = None  # ISO date -- controla reset de KPIs diarios
    posicao_aberta: dict | None = None
    ultimo_candle_processado: str | None = None  # ISO datetime da ultima barra intraday avaliada
    ultima_atualizacao_contexto: str | None = None
    contexto_cache: dict | None = None
    leituras_mercado_cache: dict | None = None
    """Cache ADITIVO (missao LIVE QUANT DESK 2026-11-30): dict nome ->
    `asdict(MarketRead)` dos 5 mercados globais, atualizado na MESMA
    cadencia de `contexto_cache` (so o dado estruturado que ja era
    calculado e descartado -- nao muda nenhuma decisao)."""
    leitura_win_cache: dict | None = None
    """Idem, para o WIN intraday -- atualizado TODO tick (reusa o
    df_win ja buscado, sem fetch adicional)."""
    estado_risco: dict = field(default_factory=lambda: asdict(EstadoRisco()))
    barras_cooldown_restantes: int = 0
    n_trades_sessao: int = 0

    def status_exibicao(self) -> str:
        if self.ultimo_erro:
            return "ERROR"
        if not self.sessao_ativa:
            return "STOPPED"
        if self.pausar_novas_entradas:
            return "PAUSED"
        return "RUNNING"


def _ler_estado() -> EstadoSessao:
    if not STATE_PATH.exists():
        return EstadoSessao()
    with open(STATE_PATH, "r", encoding="utf-8") as f:
        dados = json.load(f)
    estado_risco = dados.get("estado_risco", asdict(EstadoRisco()))
    return EstadoSessao(
        sessao_id=dados.get("sessao_id"),
        sessao_ativa=dados.get("sessao_ativa", False),
        pausar_novas_entradas=dados.get("pausar_novas_entradas", False),
        ultimo_erro=dados.get("ultimo_erro"),
        capital_inicial=dados.get("capital_inicial", CAPITAL_INICIAL_PADRAO),
        capital_atual=dados.get("capital_atual", CAPITAL_INICIAL_PADRAO),
        capital_dia_inicio=dados.get("capital_dia_inicio", CAPITAL_INICIAL_PADRAO),
        data_sessao_dia=dados.get("data_sessao_dia"),
        posicao_aberta=dados.get("posicao_aberta"),
        ultimo_candle_processado=dados.get("ultimo_candle_processado"),
        ultima_atualizacao_contexto=dados.get("ultima_atualizacao_contexto"),
        contexto_cache=dados.get("contexto_cache"),
        leituras_mercado_cache=dados.get("leituras_mercado_cache"),
        leitura_win_cache=dados.get("leitura_win_cache"),
        estado_risco=estado_risco,
        barras_cooldown_restantes=dados.get("barras_cooldown_restantes", 0),
        n_trades_sessao=dados.get("n_trades_sessao", 0),
    )


def _salvar_estado(estado: EstadoSessao) -> None:
    _PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    corpo = asdict(estado)
    corpo["status_exibicao"] = estado.status_exibicao()
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(corpo, f, ensure_ascii=False, indent=2, default=str)


def _registrar_evento(tipo: str, detalhe: str, **extra) -> None:
    _PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    entrada = {"timestamp": datetime.now(timezone.utc).isoformat(), "tipo": tipo, "detalhe": detalhe, **extra}
    with open(EVENTS_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entrada, ensure_ascii=False, default=str) + "\n")


def _registrar_trade(trade: dict) -> None:
    _PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with open(TRADES_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(trade, ensure_ascii=False, default=str) + "\n")


def ler_estado() -> EstadoSessao:
    """Alias publico de `_ler_estado` -- usado pelo dashboard
    (`dashboard/app.py`) para ler o estado persistido sem depender de
    um nome "privado"."""
    return _ler_estado()


def ler_eventos(limite: int | None = 200) -> list[dict]:
    if not EVENTS_LOG_PATH.exists():
        return []
    with open(EVENTS_LOG_PATH, "r", encoding="utf-8") as f:
        linhas = [json.loads(l) for l in f if l.strip()]
    return linhas[-limite:] if limite else linhas


def ler_trades(limite: int | None = None) -> list[dict]:
    if not TRADES_LOG_PATH.exists():
        return []
    with open(TRADES_LOG_PATH, "r", encoding="utf-8") as f:
        linhas = [json.loads(l) for l in f if l.strip()]
    return linhas[-limite:] if limite else linhas


def health_check(agora: datetime | None = None) -> dict:
    """Resumo de saude do motor -- equivalente ao `engine.scheduler.health_check`
    do modo sombra diario, mas especifico deste motor (granularidade
    intraday). NAO substitui `health_check` do modo sombra -- sao 2
    sistemas independentes (ver docstring de `KILL_SWITCH_PATH`).

    `atraso_minutos`: None se a sessao nao esta ativa, o mercado esta
    fechado, ou ainda nao ha nenhum candle processado. Quando o mercado
    esta aberto e a sessao ativa, mede quanto tempo passou desde
    `ultimo_candle_processado` -- um valor bem maior que
    `STALENESS_ALERTA_MINUTOS` sinaliza que os ticks agendados podem ter
    parado de rodar (ex: tarefa do Windows desabilitada/removida), sem
    exigir que alguem monitore o Task Scheduler diretamente."""
    if agora is None:
        agora = datetime.now(timezone.utc)

    estado = _ler_estado()
    eventos_recentes = ler_eventos(limite=50)
    contagem_por_tipo: dict[str, int] = {}
    for ev in eventos_recentes:
        contagem_por_tipo[ev.get("tipo", "?")] = contagem_por_tipo.get(ev.get("tipo", "?"), 0) + 1

    atraso_minutos: float | None = None
    atraso_alerta = False
    if estado.sessao_ativa and estado.ultimo_candle_processado:
        status_merc = status_mercado(agora)
        if status_merc.aberto:
            ultimo = datetime.fromisoformat(estado.ultimo_candle_processado)
            if ultimo.tzinfo is None:
                ultimo = ultimo.replace(tzinfo=status_merc.agora_b3.tzinfo)
            atraso_minutos = (status_merc.agora_b3 - ultimo).total_seconds() / 60.0
            atraso_alerta = atraso_minutos > STALENESS_ALERTA_MINUTOS

    return {
        "status_exibicao": estado.status_exibicao(),
        "sessao_id": estado.sessao_id,
        "kill_switch_ativo": esta_kill_switch_ativo(),
        "ultimo_erro": estado.ultimo_erro,
        "posicao_aberta": estado.posicao_aberta is not None,
        "n_trades_sessao": estado.n_trades_sessao,
        "ultimo_candle_processado": estado.ultimo_candle_processado,
        "atraso_minutos_desde_ultimo_candle": atraso_minutos,
        "atraso_alerta": atraso_alerta,
        "eventos_recentes_analisados": len(eventos_recentes),
        "contagem_eventos_por_tipo": contagem_por_tipo,
    }


def _lock_adquirir() -> bool:
    """Retorna True se adquiriu o lock. Lock obsoleto (mais antigo que
    `LOCK_STALE_APOS_SEGUNDOS`, ex: processo anterior crashou sem
    liberar) e sobrescrito automaticamente -- com um evento logado,
    para ficar auditavel."""
    _PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    if LOCK_PATH.exists():
        try:
            conteudo = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
            adquirido_em = datetime.fromisoformat(conteudo["adquirido_em"])
            idade_segundos = (datetime.now(timezone.utc) - adquirido_em).total_seconds()
        except Exception:  # noqa: BLE001 -- lock corrompido conta como obsoleto
            idade_segundos = LOCK_STALE_APOS_SEGUNDOS + 1

        if idade_segundos < LOCK_STALE_APOS_SEGUNDOS:
            return False
        _registrar_evento("lock_obsoleto_sobrescrito", f"lock com {idade_segundos:.0f}s de idade -- assumido como processo morto")

    LOCK_PATH.write_text(
        json.dumps({"pid": os.getpid(), "adquirido_em": datetime.now(timezone.utc).isoformat()}),
        encoding="utf-8",
    )
    return True


def _lock_liberar() -> None:
    LOCK_PATH.unlink(missing_ok=True)


def esta_kill_switch_ativo() -> bool:
    return KILL_SWITCH_PATH.exists()


def ativar_kill_switch(motivo: str = "") -> None:
    """Acionamento de emergencia: a PROXIMA chamada de `tick()` fecha
    qualquer posicao aberta imediatamente (motivo "kill_switch_acionado")
    e para a sessao -- nunca deixa uma posicao sem gestao."""
    _PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    KILL_SWITCH_PATH.write_text(
        json.dumps({"ativado_em": datetime.now(timezone.utc).isoformat(), "motivo": motivo}),
        encoding="utf-8",
    )


def desativar_kill_switch() -> None:
    KILL_SWITCH_PATH.unlink(missing_ok=True)


def _chave_dia(dt) -> str:
    if hasattr(dt, "date"):
        return dt.date().isoformat()
    return str(dt)[:10]


def iniciar_sessao() -> EstadoSessao:
    """Inicia (ou retoma) uma sessao de paper trading. Se a sessao
    anterior estava STOPPED, gera um `sessao_id` novo (KPIs do dia
    reiniciam); se estava PAUSED, so remove a pausa (mesma sessao)."""
    estado = _ler_estado()
    if not estado.sessao_ativa:
        estado.sessao_id = str(uuid.uuid4())
        estado.ultimo_erro = None
        _registrar_evento("sessao_iniciada", f"nova sessao {estado.sessao_id}", sessao_id=estado.sessao_id)
    estado.sessao_ativa = True
    estado.pausar_novas_entradas = False
    _salvar_estado(estado)
    return estado


def pausar_novas_entradas() -> EstadoSessao:
    estado = _ler_estado()
    estado.pausar_novas_entradas = True
    _registrar_evento("novas_entradas_pausadas", "gestao de posicoes abertas continua normalmente", sessao_id=estado.sessao_id)
    _salvar_estado(estado)
    return estado


def retomar_novas_entradas() -> EstadoSessao:
    estado = _ler_estado()
    estado.pausar_novas_entradas = False
    _registrar_evento("novas_entradas_retomadas", "", sessao_id=estado.sessao_id)
    _salvar_estado(estado)
    return estado


def encerrar_sessao(
    preco_fechamento: float | None = None,
    motivo: str = "encerramento_manual_sessao",
) -> EstadoSessao:
    """Encerra a sessao explicitamente. Se houver posicao aberta, FECHA
    (nunca abandona silenciosamente) -- usa `preco_fechamento` se
    informado (ex: ultimo preco conhecido fora de um tick real), ou
    busca o dado intraday mais recente se nao informado."""
    estado = _ler_estado()
    if estado.posicao_aberta is not None:
        if preco_fechamento is None:
            try:
                source = YFinanceIntradaySource()
                df_win = source.load_intraday(WIN_NOME, TICKERS[WIN_NOME])
                preco_fechamento = float(df_win["Close"].iloc[-1])
            except Exception as exc:  # noqa: BLE001
                _registrar_evento(
                    "erro_encerramento",
                    f"nao foi possivel obter preco para fechar posicao aberta: {exc}. "
                    "Posicao PERMANECE aberta -- NAO foi abandonada silenciosamente.",
                    sessao_id=estado.sessao_id,
                )
                _salvar_estado(estado)
                return estado
        _fechar_posicao(estado, preco_fechamento, motivo)

    estado.sessao_ativa = False
    estado.pausar_novas_entradas = False
    _registrar_evento("sessao_encerrada", motivo, sessao_id=estado.sessao_id)
    _salvar_estado(estado)
    return estado


def _fechar_posicao(estado: EstadoSessao, preco_saida: float, motivo: str, data_saida_candle=None) -> dict:
    """`data_saida_candle`: timestamp do CANDLE que efetivamente disparou
    o fechamento (stop/tempo_maximo/fechamento_pregao -- eventos
    DECIDIDOS PELO MERCADO). Quando informado, usado como `data_saida`
    do trade, em vez de `datetime.now()` -- consistencia com
    `data_entrada` (ja usa o timestamp do candle de entrada, nao o
    momento em que o tick processou). Sem isso, `data_saida` ficaria
    atrasada pelo mesmo atraso estrutural do yfinance (~20min, ver
    auditoria) em relacao ao instante real em que o mercado atingiu o
    nivel -- quebraria a quebra "por horario" do analytics para saidas.

    Quando `None` (kill_switch_acionado, encerramento_manual_sessao):
    o fechamento e um evento OPERACIONAL (decidido por quem opera o
    sistema, nao pelo mercado em si) -- `datetime.now()` e, nesse caso,
    a representacao CORRETA do momento do evento, nao uma aproximacao."""
    pos_dict = estado.posicao_aberta
    posicao = PosicaoAberta(
        data_entrada=pos_dict["data_entrada"],
        preco_entrada=pos_dict["preco_entrada"],
        direcao=pos_dict["direcao_num"],
        nivel_stop=pos_dict["nivel_stop_atual"],
        barras_desde_entrada=pos_dict.get("barras_desde_entrada", 0),
    )
    fechamento = simular_fechamento(
        preco_entrada=posicao.preco_entrada,
        preco_saida=preco_saida,
        direcao=posicao.direcao,
        custo_pontos=CUSTO_FIXO_PONTOS,
        slippage_pontos=SLIPPAGE_PONTOS,
        capital=estado.capital_atual,
        tamanho_fracao=pos_dict["tamanho_fracao_capital"],
    )
    estado.capital_atual = fechamento["capital_apos"]

    estado_risco = EstadoRisco(**estado.estado_risco)
    estado_risco.registrar_resultado(fechamento["resultado_capital"] / estado.capital_inicial, RiskAgent().limite_perdas_consecutivas)
    estado.estado_risco = asdict(estado_risco)

    trade = {
        "trade_id": pos_dict["id"],
        "sessao_id": estado.sessao_id,
        "estrategia": pos_dict["estrategia"],
        "agente_origem": pos_dict["agente_origem"],
        "direcao": pos_dict["direcao"],
        # Timestamp COMPLETO (nao a data truncada de PosicaoAberta.data_entrada
        # -- ver bug corrigido 2026-11-30: o registro de trade usava so a
        # data, quebrando a quebra "por horario" do analytics e deixando a
        # granularidade inconsistente com data_saida, que sempre foi um
        # datetime completo). "data_entrada_ts" so existe no dict de
        # POSICAO em memoria -- precisa ser copiado explicitamente aqui.
        "data_entrada": pos_dict["data_entrada_ts"],
        "data_saida": (
            data_saida_candle.isoformat() if data_saida_candle is not None else datetime.now(timezone.utc).isoformat()
        ),
        "preco_entrada": pos_dict["preco_entrada"],
        "preco_saida": preco_saida,
        "quantidade_simulada": pos_dict["quantidade_simulada"],
        "tamanho_fracao_capital": pos_dict["tamanho_fracao_capital"],
        "resultado_capital": fechamento["resultado_capital"],
        "delta_pontos_liquido": fechamento["delta_pontos_liquido"],
        "custos": CUSTO_FIXO_PONTOS,
        "slippage_pontos": SLIPPAGE_PONTOS,
        "motivo_saida": motivo,
        "motivo_entrada": pos_dict["motivo_entrada"],
        "justificativa_comite": pos_dict["justificativa_comite"],
        "capital_apos": estado.capital_atual,
    }
    _registrar_trade(trade)
    _registrar_evento(
        "saida_executada",
        f"{pos_dict['direcao']} fechada por {motivo}: {fechamento['resultado_capital']:+.2f}",
        sessao_id=estado.sessao_id,
        trade_id=pos_dict["id"],
    )

    estado.posicao_aberta = None
    estado.barras_cooldown_restantes = COOLDOWN_BARRAS_APOS_SAIDA
    estado.n_trades_sessao += 1
    return trade


def tick(
    agora: datetime | None = None,
    intraday_source=None,
    daily_loader: Callable[[], dict[str, pd.DataFrame]] | None = None,
    pular_lock: bool = False,
) -> dict:
    """Roda 1 ciclo do Paper Trading Engine. Seguro de chamar
    repetidamente (ex: a cada 5 minutos via agendador do SO) -- cada
    chamada e idempotente em relacao a candles ja processados.

    `intraday_source`/`daily_loader`: injetaveis para teste (dado
    sintetico controlado, sem rede) -- default usa
    `YFinanceIntradaySource`/`engine.data_loader.load_all`.
    """
    if agora is None:
        agora = datetime.now(timezone.utc)

    if not pular_lock and not _lock_adquirir():
        _registrar_evento("ciclo_pulado_lock", "outro processo ja esta executando um tick")
        return {"status": "skipped_lock"}

    try:
        estado = _ler_estado()

        if not estado.sessao_ativa:
            return {"status": "sessao_parada"}

        if intraday_source is None:
            intraday_source = YFinanceIntradaySource()

        if esta_kill_switch_ativo():
            # Acionamento de emergencia: fecha qualquer posicao aberta
            # AGORA (nunca a deixa sem gestao so porque o kill switch
            # ligou) e para a sessao. Tenta um preco fresco; se o fetch
            # falhar, usa o ultimo preco conhecido (marcacao a mercado
            # do tick anterior) em vez de bloquear o encerramento.
            if estado.posicao_aberta is not None:
                try:
                    df_win_ks = intraday_source.load_intraday(
                        WIN_NOME, TICKERS[WIN_NOME], interval=INTERVAL_PADRAO, periodo=PERIODO_PADRAO
                    )
                    preco_fechamento = float(df_win_ks["Close"].iloc[-1])
                except Exception:  # noqa: BLE001 -- fallback abaixo, nunca bloqueia o encerramento
                    preco_fechamento = estado.posicao_aberta.get("preco_atual", estado.posicao_aberta["preco_entrada"])
                _fechar_posicao(estado, preco_fechamento, "kill_switch_acionado")
            estado.sessao_ativa = False
            _registrar_evento(
                "kill_switch_acionado",
                "sessao encerrada automaticamente -- posicao (se havia) fechada, nunca abandonada",
                sessao_id=estado.sessao_id,
            )
            _salvar_estado(estado)
            return {"status": "kill_switch_acionado"}

        status_merc = status_mercado(agora)
        dia_atual = _chave_dia(status_merc.agora_b3)
        if estado.data_sessao_dia != dia_atual:
            estado.data_sessao_dia = dia_atual
            estado.capital_dia_inicio = estado.capital_atual

        try:
            df_win = intraday_source.load_intraday(WIN_NOME, TICKERS[WIN_NOME], interval=INTERVAL_PADRAO, periodo=PERIODO_PADRAO)
        except Exception as exc:  # noqa: BLE001
            estado.ultimo_erro = f"falha ao obter dado intraday: {exc}"
            _registrar_evento("erro_dados", str(exc), sessao_id=estado.sessao_id)
            _salvar_estado(estado)
            return {"status": "erro_dados", "erro": str(exc)}

        estado.ultimo_erro = None

        # Cache da leitura PROPRIA do WIN intraday (tendencia/momentum/vol/
        # anomalia/forca) -- reusa o MESMO df_win ja buscado acima, SEM
        # fetch adicional. Puramente aditivo (so armazena um dado ja
        # calculavel, nao influencia nenhuma decisao) -- alimenta o
        # Market Intelligence do LIVE QUANT DESK (missao 2026-11-30).
        try:
            leitura_win = WinAgent(TICKERS[WIN_NOME], WIN_NOME).leitura_mercado(df_win)
            estado.leitura_win_cache = asdict(leitura_win)
        except Exception:  # noqa: BLE001 -- cache e best-effort, nunca bloqueia o tick
            pass

        if not status_merc.aberto:
            if estado.posicao_aberta is not None and status_merc.motivo.startswith("depois do fechamento"):
                preco_fechamento = float(df_win["Close"].iloc[-1])
                _fechar_posicao(estado, preco_fechamento, "fechamento_pregao", data_saida_candle=df_win.index[-1])
            _registrar_evento("mercado_fechado", status_merc.motivo, sessao_id=estado.sessao_id)
            _salvar_estado(estado)
            return {"status": "mercado_fechado", "motivo": status_merc.motivo}

        ultimo_candle_ts = df_win.index[-1].isoformat()
        candle_novo = ultimo_candle_ts != estado.ultimo_candle_processado

        if candle_novo and estado.ultimo_candle_processado:
            # Observabilidade (nao muda logica): se mais de 1 candle se
            # formou desde o ultimo tick processado (ex: tarefa agendada
            # atrasou, maquina dormiu), a GESTAO de posicao ja trata
            # cada barra em sequencia (loop abaixo) -- mas a avaliacao de
            # NOVA entrada so olha a barra mais recente (deliberado, ver
            # docstring do modulo sobre nao agir sobre sinal "velho").
            # Registrar o gap deixa isso auditavel via health_check().
            barras_desde_ultimo_processado = df_win.loc[df_win.index > pd.Timestamp(estado.ultimo_candle_processado)]
            if len(barras_desde_ultimo_processado) > 1:
                _registrar_evento(
                    "gap_de_candles_detectado",
                    f"{len(barras_desde_ultimo_processado)} candles novos desde o ultimo tick "
                    "(provavel atraso do agendador) -- gestao de posicao reprocessa todos em ordem; "
                    "avaliacao de NOVA entrada considera so o mais recente.",
                    sessao_id=estado.sessao_id,
                )

        if estado.barras_cooldown_restantes > 0 and candle_novo:
            estado.barras_cooldown_restantes -= 1

        if estado.posicao_aberta is not None:
            # IMPORTANTE: filtra pelo timestamp COMPLETO da entrada
            # (`data_entrada_ts`), NAO por `PosicaoAberta.data_entrada`
            # (que `engine.position_manager` trunca para so a DATA --
            # correto para barras diarias, mas perderia a hora para
            # barras intraday, incluindo candles do mesmo dia anteriores
            # a entrada real como se fossem "depois"). Ver docstring do
            # modulo, secao sobre esta decisao.
            barras_nao_avaliadas = df_win.loc[
                df_win.index > pd.Timestamp(estado.posicao_aberta["data_entrada_ts"])
            ].iloc[estado.posicao_aberta.get("barras_desde_entrada", 0):]

            posicao_pm = PosicaoAberta(
                data_entrada=estado.posicao_aberta["data_entrada"],
                preco_entrada=estado.posicao_aberta["preco_entrada"],
                direcao=estado.posicao_aberta["direcao_num"],
                nivel_stop=estado.posicao_aberta["nivel_stop_atual"],
                barras_desde_entrada=estado.posicao_aberta.get("barras_desde_entrada", 0),
            )
            for timestamp_barra, barra in barras_nao_avaliadas.iterrows():
                resultado_saida = avaliar_saida(posicao_pm, barra, max_barras_holding=MAX_BARRAS_HOLDING_INTRADAY)
                if resultado_saida is not None:
                    # timestamp_barra = o CANDLE que efetivamente disparou
                    # o fechamento (stop/tempo_maximo) -- nao o instante em
                    # que o tick processou (ver docstring de _fechar_posicao,
                    # bug real encontrado no 1o trade: data_saida usava
                    # datetime.now(), ficando ~20min atrasada do evento real
                    # de mercado por causa do atraso estrutural do yfinance).
                    _fechar_posicao(
                        estado, resultado_saida["preco_saida"], resultado_saida["motivo"],
                        data_saida_candle=timestamp_barra,
                    )
                    break
                estado.posicao_aberta["barras_desde_entrada"] = posicao_pm.barras_desde_entrada

            if estado.posicao_aberta is not None:
                preco_atual = float(df_win["Close"].iloc[-1])
                direcao_num = estado.posicao_aberta["direcao_num"]
                marcacao = simular_fechamento(
                    preco_entrada=estado.posicao_aberta["preco_entrada"],
                    preco_saida=preco_atual,
                    direcao=direcao_num,
                    custo_pontos=0.0,
                    slippage_pontos=0.0,
                    capital=estado.capital_atual,
                    tamanho_fracao=estado.posicao_aberta["tamanho_fracao_capital"],
                )
                estado.posicao_aberta["pnl_nao_realizado"] = marcacao["resultado_capital"]
                estado.posicao_aberta["preco_atual"] = preco_atual

        if candle_novo:
            _registrar_evento("atualizacao_mercado", f"novo candle WIN intraday em {ultimo_candle_ts}", sessao_id=estado.sessao_id)

            contexto = _obter_contexto(estado, agora, daily_loader)

            if estado.posicao_aberta is None:
                sinal = WinAgent(
                    TICKERS[WIN_NOME],
                    WIN_NOME,
                    estrategia=EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False),
                ).read(df_win, contexto)

                _registrar_evento(
                    "analise_agente_win",
                    sinal.motivo or "sem setup",
                    sessao_id=estado.sessao_id,
                    setup=sinal.setup,
                )

                estado_risco_obj = EstadoRisco(**estado.estado_risco)
                estado_risco_obj.novo_dia(status_merc.agora_b3)
                risk_agent = RiskAgent()
                risco = risk_agent.decide(sinal, estado_risco_obj)
                estado.estado_risco = asdict(estado_risco_obj)

                if sinal.setup != "nenhum":
                    _registrar_evento(
                        "decisao_risco",
                        risco.motivo,
                        sessao_id=estado.sessao_id,
                        aprovado=risco.aprovado,
                    )

                    decisao = CommitteeAgent().decide(status_merc.agora_b3.date(), contexto, sinal, risco)
                    _registrar_evento(
                        "decisao_comite",
                        f"acao={decisao.acao}",
                        sessao_id=estado.sessao_id,
                        justificativa=decisao.justificativa,
                    )

                    # Gate de proveniencia de dados (missao 2026-11-30 --
                    # docs/decisao_fonte_dados_win_2026-11-30.md): abertura de
                    # NOVA posicao exige fonte REAL/DELAYED do WIN. Hoje o
                    # projeto usa ^BVSP como PROXY -- classificar_fonte_win_atual()
                    # SEMPRE retorna PROXY (ver engine/data_provenance.py) --
                    # entao novas entradas ficam estruturalmente bloqueadas
                    # enquanto nao houver fonte real plugada. Posicoes JA
                    # abertas continuam sendo geridas normalmente (este gate
                    # so protege o bloco de ABERTURA, nunca a gestao de saida
                    # acima, que roda independente disto).
                    provenancia_win = classificar_fonte_win_atual()
                    fonte_bloqueada = provenancia_win.status not in (DataStatus.REAL, DataStatus.DELAYED)

                    pode_abrir = (
                        decisao.acao in ("comprar", "vender")
                        and not estado.pausar_novas_entradas
                        and estado.barras_cooldown_restantes == 0
                        and not fonte_bloqueada
                    )
                    if pode_abrir:
                        preco_entrada = float(df_win["Close"].iloc[-1])
                        direcao_num = 1 if decisao.acao == "comprar" else -1
                        nova_posicao = abrir_posicao(
                            data_entrada=df_win.index[-1],
                            preco_entrada=preco_entrada,
                            direcao=direcao_num,
                            df_atv_historico_ate_entrada=df_win,
                            periodo_atr=PERIODO_ATR_INTRADAY,
                            multiplicador_atr=MULTIPLICADOR_ATR_STOP_INTRADAY,
                        )
                        estado.posicao_aberta = {
                            "id": str(uuid.uuid4()),
                            "estrategia": "breakout_false_breakout_intraday",
                            "agente_origem": "WinAgent",
                            "direcao": decisao.direcao,
                            "direcao_num": direcao_num,
                            "data_entrada": nova_posicao.data_entrada,
                            "data_entrada_ts": df_win.index[-1].isoformat(),
                            "preco_entrada": nova_posicao.preco_entrada,
                            "quantidade_simulada": 1,
                            "tamanho_fracao_capital": risco.tamanho,
                            "nivel_stop_inicial": nova_posicao.nivel_stop,
                            "nivel_stop_atual": nova_posicao.nivel_stop,
                            "atr_referencia": abs(nova_posicao.nivel_stop - nova_posicao.preco_entrada) / MULTIPLICADOR_ATR_STOP_INTRADAY,
                            "motivo_entrada": sinal.motivo,
                            "justificativa_comite": decisao.justificativa,
                            "pnl_nao_realizado": 0.0,
                            "barras_desde_entrada": 0,
                            "historico_modificacoes": [f"aberta em {nova_posicao.data_entrada}"],
                        }
                        _registrar_evento(
                            "entrada_executada",
                            f"{decisao.direcao} @ {preco_entrada:.0f}, stop {nova_posicao.nivel_stop:.0f}",
                            sessao_id=estado.sessao_id,
                        )
                    elif decisao.acao in ("comprar", "vender") and not pode_abrir:
                        if fonte_bloqueada:
                            motivo_bloqueio = (
                                f"fonte de dados do WIN e {provenancia_win.status.value} "
                                "-- bloqueado por seguranca de dados"
                            )
                        elif estado.pausar_novas_entradas:
                            motivo_bloqueio = "novas entradas pausadas"
                        else:
                            motivo_bloqueio = f"cooldown ativo ({estado.barras_cooldown_restantes} barra(s) restante(s))"
                        _registrar_evento("entrada_bloqueada", motivo_bloqueio, sessao_id=estado.sessao_id)

            estado.ultimo_candle_processado = ultimo_candle_ts

        _salvar_estado(estado)
        return {
            "status": "ok",
            "candle_novo": candle_novo,
            "posicao_aberta": estado.posicao_aberta is not None,
            "mercado_aberto": True,
        }
    finally:
        if not pular_lock:
            _lock_liberar()


def _obter_contexto(estado: EstadoSessao, agora: datetime, daily_loader: Callable[[], dict[str, pd.DataFrame]] | None) -> ContextRead:
    """Recalcula o contexto global (5 mercados + ContextAgent) so se o
    cache estiver ausente ou mais antigo que `INTERVALO_REFRESH_CONTEXTO`
    -- evita rebaixar os 5 agentes de mercado global a cada candle de
    5 minutos (ponto 9 do pedido: "evite chamadas desnecessarias")."""
    precisa_atualizar = True
    if estado.ultima_atualizacao_contexto and estado.contexto_cache:
        ultima = datetime.fromisoformat(estado.ultima_atualizacao_contexto)
        if datetime.now(timezone.utc) - ultima < INTERVALO_REFRESH_CONTEXTO:
            precisa_atualizar = False

    if not precisa_atualizar:
        return ContextRead(**estado.contexto_cache)

    loader = daily_loader if daily_loader is not None else load_all
    dados = loader()
    agentes_mercado = {nome: MarketAgent(TICKERS[nome], nome) for nome in MERCADOS_GLOBAIS}
    leituras = {nome: agente.read(dados[nome]) for nome, agente in agentes_mercado.items()}
    contexto = ContextAgent().consolidate(leituras)

    estado.contexto_cache = asdict(contexto)
    estado.leituras_mercado_cache = {nome: asdict(leitura) for nome, leitura in leituras.items()}
    estado.ultima_atualizacao_contexto = datetime.now(timezone.utc).isoformat()
    _registrar_evento("contexto_atualizado", contexto.resumo(), sessao_id=estado.sessao_id)
    return contexto


if __name__ == "__main__":
    resultado = tick()
    print(json.dumps(resultado, ensure_ascii=False, indent=2, default=str))
