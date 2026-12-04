"""
Design system compartilhado das 3 abas do dashboard (reformulacao
visual 2026-12-01, pedido do Rodrigo: terminal quantitativo
profissional, estetica Bloomberg/mesa institucional).

CAMADA DE APRESENTACAO PURA -- nenhuma funcao aqui decide, calcula
risco, aprova ou altera qualquer estado de trading/pesquisa. So
formata e renderiza dado que o chamador ja leu de `engine/`/`agents/`.

## Por que este modulo existe (elimina duplicacao)

Antes da reformulacao, `dashboard/app.py` e `dashboard/live_quant_desk.py`
tinham 2 temas CSS diferentes convivendo no mesmo app, e o resumo de
backtest era renderizado 3x de formas diferentes (aba 1 completa, aba 3
coluna HISTORICAL, aba 3 Quant Metrics). Este modulo centraliza:

- a paleta e o CSS unico (`CSS`, injetado 1x por `inject_css()`);
- formatacao de numero/data/cor condicional;
- badges de `DataStatus` (proveniencia do dado do WIN) e de
  `EstadoEstrategia`/estado formal de familia de estrategia;
- um painel ("card") reutilizavel via context manager (`panel(...)`);
- o header principal compacto, igual nas 3 abas;
- a sidebar de status persistente;
- um renderizador unico do resumo de backtest e do catalogo de
  estrategias (usados em mais de 1 aba).

## Por que nao ha emojis decorativos, cards gigantes nem gradiente pesado

Pedido explicito do Rodrigo: densidade informacional alta, hierarquia
visual clara (nivel 1 >> nivel 2 >> nivel 3), nada de "SaaS generico".
"""

from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone

import pandas as pd
import streamlit as st

from engine.data_provenance import DataStatus

# ---------------------------------------------------------------------------
# Paleta (valores exatos passados pelo Rodrigo -- mudar em 1 lugar so,
# mas replicar em .streamlit/config.toml se mudar aqui, ver comentario
# no topo daquele arquivo).
# ---------------------------------------------------------------------------

BG = "#0A0C0F"
BG_SECONDARY = "#11151A"
PANEL = "#161B22"
BORDER = "#252C35"
TEXT = "#E6EAF0"
TEXT_DIM = "#8B949E"
GOOD = "#00C087"
BAD = "#FF4D5A"
WARN = "#FFB020"
INFO = "#4C8DFF"

BRT = timezone(timedelta(hours=-3), name="BRT")

CSS = f"""
<style>
:root {{
    --ql-bg: {BG}; --ql-bg2: {BG_SECONDARY}; --ql-panel: {PANEL}; --ql-border: {BORDER};
    --ql-text: {TEXT}; --ql-text-dim: {TEXT_DIM};
    --ql-good: {GOOD}; --ql-bad: {BAD}; --ql-warn: {WARN}; --ql-info: {INFO};
    --ql-font-ui: -apple-system, 'Segoe UI', 'Inter', system-ui, sans-serif;
    --ql-font-mono: 'Cascadia Code', 'JetBrains Mono', 'SF Mono', Consolas, monospace;
}}
.ql-panel {{
    background: var(--ql-panel); border: 1px solid var(--ql-border);
    border-radius: 3px; padding: 11px 14px 9px; margin-bottom: 10px;
    font-family: var(--ql-font-ui); color: var(--ql-text);
}}
.ql-panel-title {{
    font-size: 10.5px; letter-spacing: 0.09em; text-transform: uppercase; font-weight: 700;
    color: var(--ql-text-dim); border-bottom: 1px solid var(--ql-border);
    padding-bottom: 7px; margin-bottom: 9px; display: flex; align-items: center; gap: 7px;
}}
.ql-level1 .ql-panel-title {{ color: var(--ql-text); font-size: 11.5px; }}
.ql-level1 {{ border-color: var(--ql-border); border-width: 1px 1px 1px 3px; }}
.ql-row {{ display: flex; gap: 8px; flex-wrap: wrap; font-family: var(--ql-font-ui); }}
.ql-statgrid {{ display: flex; flex-wrap: wrap; align-items: stretch; }}
.ql-stat {{ flex: 1; min-width: 118px; padding: 2px 14px; border-left: 1px solid var(--ql-border); }}
.ql-stat:first-child {{ border-left: none; padding-left: 0; }}
.ql-stat .v {{ font-size: 17px; font-weight: 700; font-family: var(--ql-font-mono); font-variant-numeric: tabular-nums; line-height: 1.3; color: var(--ql-text); }}
.ql-stat .v.lg {{ font-size: 22px; }}
.ql-stat .l {{ font-size: 9px; color: var(--ql-text-dim); text-transform: uppercase; letter-spacing: 0.06em; margin-top: 1px; }}
.ql-good {{ color: var(--ql-good) !important; }}
.ql-bad {{ color: var(--ql-bad) !important; }}
.ql-warn {{ color: var(--ql-warn) !important; }}
.ql-info {{ color: var(--ql-info) !important; }}
.ql-dim {{ color: var(--ql-text-dim) !important; }}
.ql-mono {{ font-family: var(--ql-font-mono); font-variant-numeric: tabular-nums; }}
.ql-brand {{ font-family: var(--ql-font-ui); font-weight: 800; letter-spacing: 0.07em; color: var(--ql-text); }}
.ql-brand-accent {{ color: var(--ql-good); font-weight: 800; }}

.ql-badge {{
    display: inline-flex; align-items: center; gap: 4px; font-size: 9.5px; padding: 2px 8px;
    border-radius: 3px; text-transform: uppercase; letter-spacing: 0.05em; font-weight: 700;
    border: 1px solid currentColor; font-family: var(--ql-font-ui); white-space: nowrap;
}}
.ql-badge-good {{ color: var(--ql-good); background: rgba(0,192,135,0.10); }}
.ql-badge-bad {{ color: var(--ql-bad); background: rgba(255,77,90,0.12); }}
.ql-badge-warn {{ color: var(--ql-warn); background: rgba(255,176,32,0.14); }}
.ql-badge-info {{ color: var(--ql-info); background: rgba(76,141,255,0.12); }}
.ql-badge-dim {{ color: var(--ql-text-dim); background: rgba(139,148,158,0.08); }}
.ql-badge-proxy {{ color: var(--ql-warn); background: rgba(255,176,32,0.14); font-weight: 800; }}
.ql-badge-proxy .dot {{ animation: ql-pulse 1.6s ease-in-out infinite; }}
@keyframes ql-pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.3; }} }}
@media (prefers-reduced-motion: reduce) {{ .ql-badge-proxy .dot {{ animation: none; }} }}

.ql-pill {{
    display: inline-flex; align-items: center; gap: 4px; font-size: 9.5px; padding: 2px 8px;
    border-radius: 9px; text-transform: uppercase; letter-spacing: 0.05em; font-weight: 700;
    border: 1px solid currentColor; background: rgba(255,255,255,0.03);
}}
.ql-pill-running {{ color: var(--ql-good); }}
.ql-pill-paused {{ color: var(--ql-warn); }}
.ql-pill-stopped {{ color: var(--ql-text-dim); }}
.ql-pill-error {{ color: var(--ql-bad); }}
.ql-pill-neutral {{ color: var(--ql-text-dim); }}
.ql-dot {{ display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: currentColor; flex: none; }}
.ql-dot-live {{ animation: ql-pulse 1.8s ease-in-out infinite; }}

.ql-header {{ display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }}
.ql-sim-tag {{
    display: inline-flex; align-items: center; gap: 4px; font-size: 9px; padding: 1px 7px;
    border-radius: 3px; font-weight: 800; letter-spacing: 0.06em; color: var(--ql-bad);
    background: rgba(255,77,90,0.12); border: 1px solid var(--ql-bad); text-transform: uppercase;
}}
</style>
"""

_INJECT_FLAG = "_ql_theme_css_injected"


def inject_css() -> None:
    """Injeta o CSS do design system 1x. Idempotente dentro da mesma
    sessao Streamlit -- chamadas repetidas (ex: re-run de um rerun) nao
    duplicam o bloco <style> na pagina."""
    if not st.session_state.get(_INJECT_FLAG):
        st.session_state[_INJECT_FLAG] = True
    st.markdown(CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Formatacao
# ---------------------------------------------------------------------------


def formatar_moeda(v: float | None, signed: bool = False) -> str:
    if v is None:
        return "n/d"
    sinal = "+" if signed else ""
    return f"R$ {v:{sinal},.2f}"


def formatar_pct(v: float | None, signed: bool = False, decimals: int = 1) -> str:
    if v is None:
        return "n/d"
    sinal = "+" if signed else ""
    return f"{v:{sinal}.{decimals}%}"


def cor_valor(v: float | None) -> str:
    """Classe CSS pra cor condicional: positivo=verde, negativo=vermelho,
    zero/None=neutro. Usada em qualquer P&L/retorno/expectancy."""
    if v is None:
        return "ql-dim"
    if v > 0:
        return "ql-good"
    if v < 0:
        return "ql-bad"
    return "ql-dim"


def agora_brt() -> datetime:
    return datetime.now(BRT)


def formatar_hora_brt(dt: datetime | None = None) -> str:
    dt = dt or agora_brt()
    return dt.strftime("%H:%M:%S") + " BRT"


def idade_em_minutos(timestamp_iso: str | None) -> float | None:
    """Minutos desde `timestamp_iso` (ISO 8601, com ou sem timezone) até
    agora. None se o timestamp for ausente ou ilegivel -- nunca inventa
    uma idade."""
    if not timestamp_iso:
        return None
    try:
        ts = datetime.fromisoformat(timestamp_iso)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - ts).total_seconds() / 60.0
    except Exception:  # noqa: BLE001 -- formatacao nunca pode quebrar o dashboard
        return None


# ---------------------------------------------------------------------------
# Badges
# ---------------------------------------------------------------------------

_DATA_STATUS_BADGE = {
    DataStatus.REAL: ("ql-badge-good", "REAL"),
    DataStatus.DELAYED: ("ql-badge-info", "DELAYED"),
    DataStatus.STALE: ("ql-badge-warn", "STALE"),
    # PROXY e o status permanente e conhecido do laboratorio hoje -- tem
    # que ser visualmente PROEMINENTE (ambar, nunca discreto), mas nao
    # "erro" (e documentado/deliberado, diferente de UNAVAILABLE).
    DataStatus.PROXY: ("ql-badge-proxy", "PROXY"),
    DataStatus.UNAVAILABLE: ("ql-badge-bad", "UNAVAILABLE"),
}


def badge_data_status(status: DataStatus | str, *, extra: str | None = None) -> str:
    """Badge HTML pra `DataStatus` -- NUNCA deixa PROXY parecer discreto.
    `status` pode vir como enum ou string (ex: lido de JSON)."""
    try:
        status_enum = DataStatus(status)
    except ValueError:
        return f'<span class="ql-badge ql-badge-dim"><span class="dot"></span>{status}</span>'
    classe, label = _DATA_STATUS_BADGE[status_enum]
    sufixo = f" &middot; {extra}" if extra else ""
    return f'<span class="ql-badge {classe}"><span class="dot"></span>{label}{sufixo}</span>'


# Estado formal de estrategia (engine.strategy_state.EstadoEstrategia) +
# os valores "legados" de texto livre que `research_memory` ainda guarda
# em registros antigos (`estado`, nao `resultado_resumo.estado_formal`).
_ESTADO_ESTRATEGIA_BADGE = {
    "REJECTED": ("ql-badge-bad", "REJECTED"),
    "QUARANTINED": ("ql-badge-bad", "QUARANTINED"),
    "RESEARCH": ("ql-badge-warn", "RESEARCH"),
    "BACKTEST": ("ql-badge-warn", "BACKTEST"),
    "VALIDATION": ("ql-badge-warn", "VALIDATION"),
    "PAPER_TRADING": ("ql-badge-good", "PAPER_TRADING"),
    "APPROVED": ("ql-badge-good", "APPROVED"),
}


def badge_estado_estrategia(estado_formal: str | None) -> str:
    """Badge HTML pra estado formal de uma familia de estrategia.
    REJECTED/QUARANTINED=vermelho, RESEARCH/BACKTEST/VALIDATION=ambar,
    PAPER_TRADING/APPROVED=verde. Estado ausente/desconhecido (familia
    sem avaliacao formal ainda, ou bloqueada) usa badge neutro -- nunca
    inventa um estado."""
    if not estado_formal:
        return '<span class="ql-badge ql-badge-dim">SEM AVALIACAO</span>'
    classe, label = _ESTADO_ESTRATEGIA_BADGE.get(estado_formal, ("ql-badge-dim", estado_formal.upper()))
    return f'<span class="ql-badge {classe}">{label}</span>'


# Classificacao de PRONTIDAO OPERACIONAL (engine.readiness.ClassificacaoProntidao,
# missao 2026-12-03). Cores deliberadamente DIFERENTES do estado formal
# acima: aqui BLOQUEADA_POR_QUALIDADE_DE_DADOS e vermelho (impeditivo),
# NAO_VALIDADA e neutro/dim (nao e reprovacao, so "ainda sem evidencia" --
# mesmo um REJECTED do motor formal cai aqui, mas o badge nao deve
# parecer tao grave quanto um bloqueio de dado), EM_VALIDACAO ambar,
# VALIDADA_EM_SIMULACAO verde (mas NUNCA implica liberacao de dinheiro
# real -- isso e decidido por uma lista separada de 10 condicoes,
# fora deste badge).
_PRONTIDAO_BADGE = {
    "NAO_VALIDADA": ("ql-badge-dim", "NAO VALIDADA"),
    "EM_VALIDACAO": ("ql-badge-warn", "EM VALIDACAO"),
    "VALIDADA_EM_SIMULACAO": ("ql-badge-good", "VALIDADA EM SIMULACAO"),
    "BLOQUEADA_POR_QUALIDADE_DE_DADOS": ("ql-badge-bad", "BLOQUEADA (DADOS)"),
}


def badge_prontidao(classificacao) -> str:
    """Badge HTML pra `engine.readiness.ClassificacaoProntidao`. Aceita
    o enum ou a string do `.value` -- nunca inventa uma 5a categoria."""
    valor = classificacao.value if hasattr(classificacao, "value") else str(classificacao)
    classe, label = _PRONTIDAO_BADGE.get(valor, ("ql-badge-dim", valor))
    return f'<span class="ql-badge {classe}">{label}</span>'


_SESSAO_PILL_CLASSE = {"RUNNING": "running", "PAUSED": "paused", "STOPPED": "stopped", "ERROR": "error"}


def pill_status_sessao(status_exibicao: str) -> str:
    classe = _SESSAO_PILL_CLASSE.get(status_exibicao, "neutral")
    dot = ' <span class="ql-dot ql-dot-live"></span>' if classe == "running" else ' <span class="ql-dot"></span>'
    return f'<span class="ql-pill ql-pill-{classe}">{dot}{status_exibicao}</span>'


def tag_simulacao() -> str:
    """Tag SEMPRE presente perto de qualquer numero de capital/P&L --
    deixa explicito que a execucao e 100% simulada, nunca real."""
    return '<span class="ql-sim-tag">SIMULACAO</span>'


# ---------------------------------------------------------------------------
# Paineis / layout
# ---------------------------------------------------------------------------


@contextlib.contextmanager
def panel(titulo: str | None = None, *, badge_html: str = "", nivel: int = 2):
    """Painel/card reutilizavel. `nivel=1` da mais peso visual (titulo
    maior, borda esquerda de destaque) -- usar so pros itens de nivel 1
    da hierarquia pedida (capital, P&L, posicao, sinal, status, risco)."""
    classe_nivel = " ql-level1" if nivel == 1 else ""
    if titulo:
        st.markdown(
            f'<div class="ql-panel{classe_nivel}"><div class="ql-panel-title">{badge_html}{titulo}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(f'<div class="ql-panel{classe_nivel}">', unsafe_allow_html=True)
    try:
        yield
    finally:
        st.markdown("</div>", unsafe_allow_html=True)


def stat_grid(items: list[tuple[str, str, str]], *, grande: bool = False) -> None:
    """Grade horizontal compacta de estatisticas. Cada item: (valor_html,
    label, classe_css_opcional ex: 'ql-good')."""
    classe_v = "v lg" if grande else "v"
    html = '<div class="ql-statgrid">'
    for valor, label, classe in items:
        classe_extra = f" {classe}" if classe else ""
        html += f'<div class="ql-stat"><div class="{classe_v} ql-mono{classe_extra}">{valor}</div><div class="l">{label}</div></div>'
    html += "</div>"
    st.markdown(html, unsafe_allow_html=True)


def tabela_compacta(linhas: list[tuple[str, str, str]]) -> None:
    """Lista label/valor de 1 linha cada, alinhada aos 2 lados -- uso em
    paineis de nivel 2 (contexto) que nao justificam uma tabela/dataframe
    completa."""
    html = ""
    for label, valor, cor in linhas:
        classe = f" {cor}" if cor else ""
        html += (
            '<div class="ql-row" style="justify-content:space-between; font-size:12px; padding:2px 0;">'
            f'<span class="ql-dim">{label}</span><span class="ql-mono{classe}">{valor}</span></div>'
        )
    st.markdown(html, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Header principal (igual, compacto, nas 3 abas)
# ---------------------------------------------------------------------------


def render_header(
    modulo: str,
    *,
    estado_pt=None,
    provenancia=None,
    saude: dict | None = None,
) -> None:
    """Header compacto e consistente nas 3 abas: marca + modulo atual +
    status do sistema + status do paper trading + ultima atualizacao
    real dos dados + horario BRT + indicador de sync/conexao. Nenhum
    valor aqui e inventado -- tudo vem do `estado_pt`
    (`engine.paper_trading_engine.EstadoSessao`, via `ler_estado()`),
    `saude` (`health_check()`) e `provenancia`
    (`engine.data_provenance.classificar_fonte_win_atual()`) passados
    pelo chamador."""
    status_exib = estado_pt.status_exibicao() if estado_pt is not None else None
    pill_sessao = pill_status_sessao(status_exib) if status_exib else '<span class="ql-pill ql-pill-neutral">N/D</span>'

    if estado_pt is not None:
        ultima_atualizacao = estado_pt.ultimo_candle_processado or estado_pt.ultima_atualizacao_contexto
    else:
        ultima_atualizacao = None
    idade = idade_em_minutos(ultima_atualizacao)
    texto_atualizacao = f"ha {idade:.0f}min" if idade is not None else (ultima_atualizacao or "n/d")

    if saude is not None:
        alerta_sync = bool(saude.get("atraso_alerta"))
        sync_label = "ALERTA" if alerta_sync else "OK"
        sync_classe = "ql-badge-warn" if alerta_sync else "ql-badge-good"
    else:
        sync_label, sync_classe = "N/D", "ql-badge-dim"

    sistema_com_erro = bool(estado_pt is not None and estado_pt.ultimo_erro)
    sistema_label = "ERRO" if sistema_com_erro else "OK"
    sistema_classe = "ql-badge-bad" if sistema_com_erro else "ql-badge-good"

    provenancia_badge = badge_data_status(provenancia.status) if provenancia is not None else ""

    st.markdown(
        f"""
<div class="ql-panel ql-level1">
  <div class="ql-header">
    <div>
      <span class="ql-brand">QUANT LAB</span>
      <span class="ql-dim"> / </span>
      <span class="ql-brand-accent">{modulo}</span>
    </div>
    <div>{tag_simulacao()}</div>
  </div>
  <div class="ql-statgrid">
    <div class="ql-stat"><div class="v ql-mono"><span class="ql-badge {sistema_classe}">{sistema_label}</span></div><div class="l">Sistema</div></div>
    <div class="ql-stat"><div class="v ql-mono">{pill_sessao}</div><div class="l">Paper trading</div></div>
    <div class="ql-stat"><div class="v ql-mono">{texto_atualizacao}</div><div class="l">Ultima atualizacao</div></div>
    <div class="ql-stat"><div class="v ql-mono">{formatar_hora_brt()}</div><div class="l">Horario</div></div>
    <div class="ql-stat"><div class="v ql-mono"><span class="ql-badge {sync_classe}">{sync_label}</span></div><div class="l">Sync/conexao</div></div>
    <div class="ql-stat"><div class="v ql-mono">{provenancia_badge}</div><div class="l">Fonte WIN</div></div>
  </div>
</div>
""",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Sidebar de status persistente (ver decisao de design no README do
# dashboard / relatorio da missao -- nao duplica a navegacao por abas,
# so mantem status critico visivel ao trocar de aba)
# ---------------------------------------------------------------------------


def render_sidebar(*, estado_pt=None, provenancia=None, diagnostico=None) -> None:
    with st.sidebar:
        st.markdown(
            '<div class="ql-brand" style="font-size:15px;">QUANT LAB</div>'
            '<div class="ql-dim" style="font-size:10px; letter-spacing:0.08em; margin-bottom:8px;">LABORATORIO MULTIAGENTE</div>',
            unsafe_allow_html=True,
        )
        st.markdown(tag_simulacao(), unsafe_allow_html=True)
        st.caption("Dinheiro ficticio em TODAS as abas. Sem corretora/MT5, sem ordem real em nenhum momento.")

        st.divider()
        st.caption("FONTE DE DADOS (WIN)")
        if provenancia is not None:
            st.markdown(badge_data_status(provenancia.status), unsafe_allow_html=True)
            st.caption(provenancia.fonte)
        else:
            st.caption("n/d")

        st.divider()
        st.caption("PAPER TRADING")
        if estado_pt is not None:
            st.markdown(pill_status_sessao(estado_pt.status_exibicao()), unsafe_allow_html=True)
            pnl = estado_pt.capital_atual - estado_pt.capital_inicial
            st.markdown(
                f'<span class="ql-mono {cor_valor(pnl)}">{formatar_moeda(pnl, signed=True)}</span>'
                ' <span class="ql-dim" style="font-size:10px;">P&amp;L sessao</span>',
                unsafe_allow_html=True,
            )
        else:
            st.caption("n/d")
        st.caption(formatar_hora_brt())

        if diagnostico is not None:
            st.divider()
            st.caption("CATALOGO DE ESTRATEGIAS")
            if diagnostico.nenhuma_familia_chegou_a_execucao_continua:
                st.markdown(
                    '<span class="ql-badge ql-badge-warn">0 em PAPER_TRADING/APPROVED</span>',
                    unsafe_allow_html=True,
                )
            for estado_formal, n in sorted(diagnostico.contagem_por_estado_formal.items()):
                st.markdown(
                    f'{badge_estado_estrategia(estado_formal if estado_formal != "sem_avaliacao_formal" else None)} &times; {n}',
                    unsafe_allow_html=True,
                )


# ---------------------------------------------------------------------------
# Resumo de backtest -- UNICO renderizador (antes existiam 3 versoes
# diferentes: aba 1 completa, aba 3 coluna HISTORICAL curta, aba 3
# Quant Metrics so com equity/Monte Carlo).
# ---------------------------------------------------------------------------


def render_backtest_summary(resumo: dict | None, *, compacto: bool = False, with_curves: bool = True) -> None:
    if resumo is None:
        st.caption("Nenhum resumo de backtest encontrado.")
        return

    if compacto:
        linhas = [
            ("N trades", str(resumo.get("n_trades", 0)), ""),
            ("Win rate", formatar_pct(resumo.get("win_rate", 0)), ""),
            ("Profit factor", f"{resumo.get('profit_factor', 0):.2f}", ""),
            ("Max drawdown", formatar_pct(resumo.get("max_drawdown", 0)), "ql-bad"),
            (
                "Sharpe (diario)",
                f"{resumo['sharpe_ratio']:.2f}" if resumo.get("sharpe_ratio") is not None else "n/d",
                "",
            ),
        ]
        tabela_compacta(linhas)
    else:
        sharpe_val = resumo.get("sharpe_ratio")
        stat_grid(
            [
                (formatar_pct(resumo.get("win_rate", 0)), "Win rate", ""),
                (f"{resumo.get('profit_factor', 0):.2f}", "Profit factor", ""),
                (formatar_pct(resumo.get("max_drawdown", 0)), "Max drawdown", "ql-bad"),
                (f"{sharpe_val:.2f}" if sharpe_val is not None else "n/d", "Sharpe (diario, anualizado)", ""),
                (str(resumo.get("n_trades", 0)), "N trades", ""),
                (formatar_moeda(resumo.get("expectancy", 0), signed=True), "Expectancy/trade", cor_valor(resumo.get("expectancy", 0))),
            ]
        )

    if with_curves:
        equity_curve = resumo.get("equity_curve")
        if equity_curve:
            serie = pd.Series(equity_curve["valores"], index=pd.to_datetime(equity_curve["datas"]))
            st.caption("Equity curve (backtest, ficticia)")
            render_line_chart(serie, cor=GOOD, altura=190 if compacto else 240)

        if resumo.get("montecarlo"):
            mc = resumo["montecarlo"]
            st.caption("Monte Carlo (bootstrap, 5.000 cenarios)")
            st.write(
                f"Retorno final -- p5: {mc['retorno_p5']:+.1%}  p50: {mc['retorno_p50']:+.1%}  p95: {mc['retorno_p95']:+.1%}"
            )
            st.write(
                f"Drawdown maximo -- p5: {mc['drawdown_p5']:.1%}  p50: {mc['drawdown_p50']:.1%}  p95: {mc['drawdown_p95']:.1%}"
            )


# ---------------------------------------------------------------------------
# Catalogo de estrategias com badge de estado -- UNICO renderizador
# (usado na aba Paper Trading Intraday e na LIVE QUANT DESK). Mostra
# TODAS as familias do catalogo, nao so as que ja tem experimento --
# requisito explicito: "nenhuma estrategia em PAPER_TRADING/APPROVED"
# tem que ficar visivel, nao escondido por falta de linha na tabela.
# ---------------------------------------------------------------------------


def render_catalogo_estrategias(catalogo: list, experimentos: list[dict]) -> None:
    mais_recente_por_familia: dict[str, dict] = {}
    for exp in experimentos:
        familia = exp.get("familia")
        if not familia:
            continue
        atual = mais_recente_por_familia.get(familia)
        if atual is None or exp.get("id", 0) > atual.get("id", 0):
            mais_recente_por_familia[familia] = exp

    linhas_html = []
    for familia_obj in sorted(catalogo, key=lambda f: f.prioridade):
        exp = mais_recente_por_familia.get(familia_obj.nome)
        resumo = (exp or {}).get("resultado_resumo", {}) or {}
        estado_formal = resumo.get("estado_formal")
        badge = badge_estado_estrategia(estado_formal)
        tag_bloqueada = (
            ' <span class="ql-badge ql-badge-dim">BLOQUEADA (sem dado)</span>' if familia_obj.bloqueada else ""
        )
        n_trades = resumo.get("n_trades", "-")
        pf = f"{resumo.get('profit_factor', 0):.2f}" if isinstance(resumo.get("profit_factor"), (int, float)) else "-"
        linhas_html.append(
            '<div class="ql-row" style="justify-content:space-between; align-items:center; padding:5px 0; '
            'border-bottom:1px solid var(--ql-border); font-size:12px;">'
            f'<span>{familia_obj.nome}{tag_bloqueada}</span>'
            f'<span style="display:flex; gap:10px; align-items:center;">'
            f'<span class="ql-dim ql-mono">N={n_trades}</span>'
            f'<span class="ql-dim ql-mono">PF={pf}</span>'
            f"{badge}</span></div>"
        )
    st.markdown("".join(linhas_html), unsafe_allow_html=True)


def render_leituras_mercado(leituras: dict) -> None:
    """Renderizador unico das leituras dos agentes de mercado (6 mercados
    globais incluindo WIN) -- antes existiam 2 formatos diferentes
    (cards com `st.metric` na aba 1, `st.dataframe` na LIVE QUANT DESK)."""
    if not leituras:
        st.caption("Sem leitura de mercado cacheada ainda.")
        return
    linhas = []
    for nome, leitura in leituras.items():
        linhas.append(
            {
                "Mercado": nome.upper(),
                "Tendencia": leitura.get("trend", "?"),
                "Momentum": f"{leitura.get('momentum_valor', 0):+.2f}% ({leitura.get('momentum_categoria', '?')})",
                "Vol. regime": leitura.get("vol_regime", "?"),
                "Forca relativa": f"{leitura.get('strength', 0):+.2f}",
                "Anomalia": "SIM" if leitura.get("anomaly_flag") else "",
            }
        )
    st.dataframe(pd.DataFrame(linhas), width="stretch", hide_index=True)


# ---------------------------------------------------------------------------
# Graficos (Plotly, pra consistencia visual com a paleta -- os widgets
# nativos st.line_chart/st.bar_chart nao aceitam cor customizada por
# serie de forma consistente com o tema escuro). Fallback silencioso
# pro widget nativo se o plotly nao estiver instalado.
# ---------------------------------------------------------------------------


def render_line_chart(serie: pd.Series, *, cor: str = GOOD, altura: int = 220) -> None:
    try:
        import plotly.graph_objects as go
    except ImportError:  # pragma: no cover -- plotly esta em requirements.txt
        st.line_chart(serie, height=altura)
        return

    fig = go.Figure(go.Scatter(x=serie.index, y=serie.values, mode="lines", line=dict(color=cor, width=1.6)))
    _aplicar_tema_plotly(fig, altura)
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def render_bar_chart(serie: pd.Series, *, cor: str = INFO, altura: int = 200) -> None:
    try:
        import plotly.graph_objects as go
    except ImportError:  # pragma: no cover
        st.bar_chart(serie, height=altura)
        return

    fig = go.Figure(go.Bar(x=[str(i) for i in serie.index], y=serie.values, marker_color=cor))
    _aplicar_tema_plotly(fig, altura)
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def _aplicar_tema_plotly(fig, altura: int) -> None:
    fig.update_layout(
        height=altura,
        margin=dict(l=4, r=4, t=8, b=4),
        paper_bgcolor=PANEL,
        plot_bgcolor=PANEL,
        font=dict(color=TEXT_DIM, family="Cascadia Code, JetBrains Mono, SF Mono, Consolas, monospace", size=11),
        xaxis=dict(gridcolor=BORDER, zerolinecolor=BORDER, showgrid=False),
        yaxis=dict(gridcolor=BORDER, zerolinecolor=BORDER),
        showlegend=False,
    )


# Classificacao de amostra do Monte Carlo bar-a-barra
# (engine.montecarlo_intraday.{NAO_AVALIAVEL,EXPLORATORIO,MAIS_CONSISTENTE},
# missao 2026-12-03) -- cores deliberadamente DIFERENTES do badge de
# prontidao: aqui NAO_AVALIAVEL e neutro/dim (nao e reprovacao, so "sem
# base suficiente"), EXPLORATORIO e ambar (minimo exploratorio, nunca
# tratado como robusto), MAIS_CONSISTENTE e azul/info (NUNCA verde --
# verde sugeriria "validado", e este modulo nunca produz prova
# estatistica, so uma leitura mais consistente).
_MC_CLASSIFICACAO_BADGE = {
    "NAO_AVALIAVEL": ("ql-badge-dim", "NAO AVALIAVEL"),
    "EXPLORATORIO": ("ql-badge-warn", "EXPLORATORIO"),
    "MAIS_CONSISTENTE": ("ql-badge-info", "MAIS CONSISTENTE (nao e prova)"),
}


def badge_classificacao_montecarlo(classificacao: str) -> str:
    classe, label = _MC_CLASSIFICACAO_BADGE.get(classificacao, ("ql-badge-dim", classificacao))
    return f'<span class="ql-badge {classe}"><span class="dot"></span>{label}</span>'


def render_histograma_contrafactual(valores: list[float], *, cor: str = INFO, altura: int = 220, n_bins: int = 12) -> None:
    """Histograma dos resultados CONTRAFACTUAIS (resultado_capital de
    cada dia doador traduzido) -- reusa `render_bar_chart` (mesmo tema
    visual), construindo os bins aqui porque a distribuicao e um
    array de valores continuos, nao uma serie indexada por categoria
    como os outros graficos do projeto."""
    if not valores:
        st.caption("Sem trajetorias contrafactuais para exibir (amostra NAO_AVALIAVEL).")
        return
    import numpy as _np

    contagens, bordas = _np.histogram(valores, bins=n_bins)
    rotulos = [f"{bordas[i]:.2f}" for i in range(len(contagens))]
    serie = pd.Series(contagens, index=rotulos)
    render_bar_chart(serie, cor=cor, altura=altura)
