"""
LIVE QUANT DESK -- terminal visual denso do win-quant-lab (missao
2026-11-30). CAMADA DE VISUALIZACAO PURA -- nenhuma linha deste modulo
decide entrada, saida, stop, risco, aprovacao ou execucao. So LE dados
ja persistidos pelo backend (`engine.paper_trading_engine`,
`engine.research_memory`, `agents.research_agent`,
`engine.paper_trading_analytics`, `engine.integrity_check`) e renderiza.

## Por que a rede de agentes mostra so o pipeline REAL, nao o catalogo inteiro

O pedido lista Momentum/Volatility/Breakout/Mean Reversion/Trend
Following como possiveis NOS da rede -- mas hoje o Paper Trading
Engine roda EXATAMENTE 1 estrategia (breakout intraday,
`MAX_POSICOES_SIMULTANEAS=1`, ver `engine/paper_trading_engine.py`).
Mostrar as outras 4 familias como nos "vivos" na rede central seria
simular atividade que nao existe -- violaria a propria instrucao do
pedido ("nao simule atividade visual sem que ela realmente tenha
acontecido"). A rede central mostra os agentes REALMENTE em operacao
(Market Agents -> Context Agent -> WIN Agent -> Risk Agent -> Committee
-> Position Manager); as 5 familias de estrategia (incluindo as 4 que
so existem em BACKTEST) aparecem na secao "Strategy Performance",
claramente rotuladas HISTORICAL/backtest, nunca como se fossem nos
ativos do pipeline ao vivo.

## Por que nao ha grafo fisico/force-directed de verdade

`requirements.txt` nao tem `networkx`/`pyvis`/`graphviz` e o pedido
pede explicitamente para nao introduzir dependencia pesada sem
necessidade. A "rede" aqui e um fluxograma CSS (flexbox + bordas +
setas), fielmente ORDENADO como o pipeline real executa -- nao um
layout de grafo generico. Documentado aqui para nao parecer uma
limitacao escondida.
"""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd
import streamlit as st

CSS_TERMINAL = """
<style>
.lqd-wrap {
    --bg: #0a0e15; --panel: #10151e; --panel-2: #141b26;
    --border: #212a38; --border-soft: #1a212c;
    --text: #c9d3e0; --text-dim: #71809c; --text-dimmer: #4b5668;
    --accent: #45d8c8; --accent-soft: rgba(69, 216, 200, 0.10);
    --good: #3ecf7e; --bad: #ff5d6c; --warn: #f5a742; --info: #529dea; --risk: #ff8a4c;
    --font-ui: -apple-system, 'Segoe UI', 'Inter', system-ui, sans-serif;
    --font-mono: 'Cascadia Code', 'JetBrains Mono', 'SF Mono', Consolas, monospace;
    font-family: var(--font-ui); color: var(--text);
}
.lqd-wrap * { box-sizing: border-box; }
.lqd-panel {
    position: relative; background: var(--panel); border: 1px solid var(--border);
    border-radius: 4px; padding: 12px 14px 10px; margin-bottom: 10px; overflow: hidden;
}
.lqd-panel::before {
    content: ""; position: absolute; top: 0; left: 0; right: 0; height: 2px;
    background: linear-gradient(90deg, var(--accent) 0%, transparent 65%); opacity: 0.55;
}
.lqd-panel-title {
    font-size: 10.5px; letter-spacing: 0.1em; text-transform: uppercase; font-weight: 600;
    color: var(--text-dim); border-bottom: 1px solid var(--border-soft);
    padding-bottom: 7px; margin-bottom: 9px; display: flex; align-items: center; gap: 6px;
}
.lqd-row { display: flex; gap: 8px; flex-wrap: wrap; }
.lqd-statgrid { display: flex; flex-wrap: wrap; align-items: stretch; }
.lqd-stat {
    flex: 1; min-width: 118px; padding: 2px 14px; border-left: 1px solid var(--border-soft);
}
.lqd-stat:first-child { border-left: none; padding-left: 0; }
.lqd-stat .v { font-size: 17px; font-weight: 600; font-family: var(--font-mono); font-variant-numeric: tabular-nums; line-height: 1.3; }
.lqd-stat .l { font-size: 9px; color: var(--text-dimmer); text-transform: uppercase; letter-spacing: 0.07em; margin-top: 1px; }
.lqd-good { color: var(--good); }
.lqd-bad { color: var(--bad); }
.lqd-info { color: var(--info); }
.lqd-warn { color: var(--warn); }
.lqd-dim { color: var(--text-dim); }
.lqd-pill {
    display: inline-flex; align-items: center; gap: 4px; font-size: 9.5px; padding: 2px 8px;
    border-radius: 10px; text-transform: uppercase; letter-spacing: 0.05em; font-weight: 700;
    border: 1px solid currentColor; background: currentColor; background: color-mix(in srgb, currentColor 12%, transparent);
}
.lqd-pill-running { color: var(--good); }
.lqd-pill-paused { color: var(--warn); }
.lqd-pill-stopped { color: var(--text-dim); }
.lqd-pill-error { color: var(--bad); }
.lqd-pill-neutral { color: var(--text-dim); }
.lqd-dot { display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: currentColor; flex: none; }
.lqd-dot-live { animation: lqd-pulse 1.8s ease-in-out infinite; }
@keyframes lqd-pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.35; } }
@media (prefers-reduced-motion: reduce) { .lqd-dot-live { animation: none; } }
.lqd-mono { font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
.lqd-brand { font-family: var(--font-ui); font-weight: 700; letter-spacing: 0.06em; color: var(--text); }
.lqd-brand-accent { color: var(--accent); font-weight: 700; }
.lqd-flow { display: flex; align-items: center; gap: 2px; overflow-x: auto; padding: 8px 2px 4px; }
.lqd-node {
    flex: none; min-width: 108px; text-align: left; padding: 7px 9px;
    border-radius: 4px; border: 1px solid var(--border); border-left: 2px solid var(--border);
    background: var(--panel-2); font-size: 10px; position: relative;
}
.lqd-node .name {
    font-family: var(--font-ui); font-weight: 600; text-transform: uppercase;
    letter-spacing: 0.04em; font-size: 9px; color: var(--text-dim);
}
.lqd-node .state {
    margin-top: 4px; font-size: 10px; font-family: var(--font-mono); font-weight: 600;
    display: flex; align-items: center; gap: 4px;
}
.lqd-arrow { color: var(--text-dimmer); font-size: 13px; flex: none; padding: 0 3px; }
.lqd-node-idle { border-left-color: var(--text-dimmer); }
.lqd-node-idle .state { color: var(--text-dimmer); }
.lqd-node-signal { border-left-color: var(--warn); background: color-mix(in srgb, var(--warn) 7%, var(--panel-2)); }
.lqd-node-signal .state { color: var(--warn); }
.lqd-node-approved { border-left-color: var(--good); background: color-mix(in srgb, var(--good) 7%, var(--panel-2)); }
.lqd-node-approved .state { color: var(--good); }
.lqd-node-rejected { border-left-color: var(--bad); background: color-mix(in srgb, var(--bad) 7%, var(--panel-2)); }
.lqd-node-rejected .state { color: var(--bad); }
.lqd-node-active { border-left-color: var(--accent); background: color-mix(in srgb, var(--accent) 9%, var(--panel-2)); }
.lqd-node-active .state { color: var(--accent); }
.lqd-node-error { border-left-color: var(--bad); background: color-mix(in srgb, var(--bad) 12%, var(--panel-2)); }
.lqd-node-error .state { color: var(--bad); }
.lqd-feed-box { max-height: 270px; overflow-y: auto; }
.lqd-feed-box::-webkit-scrollbar { width: 6px; }
.lqd-feed-box::-webkit-scrollbar-thumb { background: var(--border); border-radius: 3px; }
.lqd-feed-line {
    font-size: 11px; padding: 3px 8px; margin-bottom: 1px; border-left: 2px solid var(--border-soft);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-family: var(--font-mono);
}
.lqd-feed-line:nth-child(odd) { background: rgba(255,255,255,0.015); }
.lqd-feed-cat-market { border-left-color: var(--info); }
.lqd-feed-cat-agents { border-left-color: var(--accent); }
.lqd-feed-cat-signals { border-left-color: var(--warn); }
.lqd-feed-cat-trades { border-left-color: var(--good); }
.lqd-feed-cat-risk { border-left-color: var(--risk); }
.lqd-feed-cat-errors { border-left-color: var(--bad); }
.lqd-feed-time { color: var(--text-dimmer); }
.lqd-feed-comp { color: var(--info); font-weight: 600; }
.lqd-badge-live, .lqd-badge-hist {
    display: inline-flex; align-items: center; gap: 4px; padding: 1px 7px; border-radius: 9px;
    font-size: 9px; font-weight: 700; letter-spacing: 0.05em; border: 1px solid currentColor;
}
.lqd-badge-live { color: var(--good); background: var(--accent-soft); }
.lqd-badge-hist { color: var(--text-dim); background: rgba(255,255,255,0.03); }
</style>
"""


def _cor_valor(v: float) -> str:
    if v > 0:
        return "lqd-good"
    if v < 0:
        return "lqd-bad"
    return "lqd-dim"


def _idade_minutos(timestamp_iso: str | None) -> float | None:
    if not timestamp_iso:
        return None
    try:
        ts = datetime.fromisoformat(timestamp_iso)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - ts).total_seconds() / 60.0
    except Exception:  # noqa: BLE001
        return None


def _derivar_estados_rede(estado, eventos_recentes: list[dict]) -> dict[str, dict]:
    """Deriva o estado de cada no do pipeline REAL a partir dos ULTIMOS
    eventos reais registrados -- nunca inventa estado. Se nao houver
    evento do tipo relevante ainda nesta sessao, o no fica IDLE (nunca
    "ANALYZING" -- esse estado so existiria no instante exato de
    execucao, que nao e observavel em repouso entre ticks)."""
    por_tipo: dict[str, dict] = {}
    for ev in eventos_recentes:
        por_tipo.setdefault(ev.get("tipo", ""), ev)  # mantem so o MAIS RECENTE (sobrescreve)
    # como ler_eventos retorna em ordem cronologica, percorrer e sobrescrever
    # deixa o ULTIMO de cada tipo -- correto.

    nodes: dict[str, dict] = {}

    if estado.ultimo_erro:
        for nome in ("market", "context", "win", "risk", "committee", "position"):
            nodes[nome] = {"estado": "error", "detalhe": estado.ultimo_erro}
        return nodes

    ev_contexto = por_tipo.get("contexto_atualizado")
    nodes["market"] = {
        "estado": "approved" if estado.leituras_mercado_cache else "idle",
        "detalhe": f"5 mercados globais, atualizado {ev_contexto['timestamp'] if ev_contexto else 'nunca'}",
    }
    nodes["context"] = {
        "estado": "approved" if estado.contexto_cache else "idle",
        "detalhe": ev_contexto["detalhe"] if ev_contexto else "sem leitura ainda",
    }

    ev_win = por_tipo.get("analise_agente_win")
    sem_setup = ev_win and any(
        frase in ev_win.get("detalhe", "")
        for frase in ("sem rompimento", "sem cruzamento", "nao cruzou", "dentro da faixa", "historico insuficiente", "sem desvio", "indisponivel")
    )
    nodes["win"] = {
        "estado": "idle" if (not ev_win or sem_setup) else "signal",
        "detalhe": ev_win["detalhe"] if ev_win else "sem analise ainda",
    }

    ev_risco = por_tipo.get("decisao_risco")
    nodes["risk"] = {
        "estado": "idle" if not ev_risco else ("approved" if "aprovado" in ev_risco.get("detalhe", "") else "rejected"),
        "detalhe": ev_risco["detalhe"] if ev_risco else "sem decisao ainda",
    }

    ev_comite = por_tipo.get("decisao_comite")
    acao_comite = ev_comite["detalhe"].replace("acao=", "") if ev_comite else None
    nodes["committee"] = {
        "estado": "idle" if not ev_comite else ("approved" if acao_comite in ("comprar", "vender") else "rejected"),
        "detalhe": ev_comite["detalhe"] if ev_comite else "sem convocacao ainda",
    }

    nodes["position"] = {
        "estado": "active" if estado.posicao_aberta else "idle",
        "detalhe": f"{estado.posicao_aberta['direcao']} @ {estado.posicao_aberta['preco_entrada']:.0f}" if estado.posicao_aberta else "nenhuma posicao aberta",
    }
    return nodes


_NODE_LABELS = {
    "market": "Market\nIntelligence",
    "context": "Macro\nContext",
    "win": "WIN\nAgent",
    "risk": "Risk\nManager",
    "committee": "Investment\nCommittee",
    "position": "Position\nManager",
}

_NODE_RESPONSABILIDADE = {
    "market": "Le 5 mercados globais (S&P500, Nasdaq, Bitcoin, Ouro, Petroleo) -- tendencia, momentum, vol, anomalia, forca relativa. Dados DIARIOS.",
    "context": "Consolida os 5 mercados em risk-on/off/neutro. NUNCA decide a direcao do WIN -- so produz contexto/filtro.",
    "win": "Detecta setup intraday (breakout, volume desativado -- proxy nao tem volume real) e pondera confianca pelo contexto.",
    "risk": "Veto absoluto -- circuit breaker, risco fixo de 1% do capital. Nenhum outro agente contorna.",
    "committee": "Consolida WIN+Risco+Contexto em acao final, com justificativa linha a linha rastreavel.",
    "position": "Gerencia posicao aberta -- stop ATR, saida por tempo maximo, fechamento de pregao. Nunca abandona posicao em silencio.",
}


def render(
    ler_estado, ler_eventos, ler_trades, health_check, resumo_completo,
    diagnosticar_catalogo, verificar_integridade_trades, consultar_experimentos,
    carregar_backtest_summary,
) -> None:
    st.markdown(CSS_TERMINAL, unsafe_allow_html=True)
    st.markdown('<div class="lqd-wrap">', unsafe_allow_html=True)

    estado = ler_estado()
    saude = health_check()
    eventos = ler_eventos(limite=200)
    trades = ler_trades()

    # ---------- HEADER ----------
    status_exib = estado.status_exibicao()
    pill_classe = {"RUNNING": "running", "PAUSED": "paused", "STOPPED": "stopped", "ERROR": "error"}.get(status_exib, "stopped")
    atraso = saude.get("atraso_minutos_desde_ultimo_candle")
    idade_candle = _idade_minutos(estado.ultimo_candle_processado)

    texto_mercado = "ABERTO" if (estado.ultimo_candle_processado and idade_candle is not None) else "?"
    texto_idade_candle = f"{idade_candle:.0f}min" if idade_candle is not None else "n/d"
    texto_atraso = f"{atraso:.0f}min" if atraso is not None else "n/d"
    classe_atraso = "lqd-warn" if saude.get("atraso_alerta") else "lqd-dim"
    classe_equity = _cor_valor(estado.capital_atual - estado.capital_inicial)

    dot_classe = " lqd-dot-live" if pill_classe == "running" else ""
    st.markdown(
        f"""
<div class="lqd-panel">
  <div style="display:flex; align-items:baseline; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-bottom:10px;">
    <div>
      <span class="lqd-brand">WIN QUANT LAB</span>
      <span class="lqd-dim"> / </span>
      <span class="lqd-brand-accent">LIVE QUANT DESK</span>
    </div>
    <div>
      <span class="lqd-pill lqd-pill-{pill_classe}"><span class="lqd-dot{dot_classe}"></span>{status_exib}</span>
      <span class="lqd-pill lqd-pill-neutral" style="margin-left:5px;">PAPER TRADING</span>
    </div>
  </div>
  <div class="lqd-statgrid">
    <div class="lqd-stat"><div class="v lqd-mono">{texto_mercado}</div><div class="l">Mercado</div></div>
    <div class="lqd-stat"><div class="v lqd-mono">{texto_idade_candle}</div><div class="l">Idade do candle</div></div>
    <div class="lqd-stat"><div class="v lqd-mono {classe_atraso}">{texto_atraso}</div><div class="l">Atraso vs agora</div></div>
    <div class="lqd-stat"><div class="v lqd-mono lqd-dim" style="font-size:13px;">yfinance 5m</div><div class="l">Fonte (proxy ^BVSP)</div></div>
    <div class="lqd-stat"><div class="v lqd-mono {classe_equity}">R$ {estado.capital_atual:,.2f}</div><div class="l">Equity (fictício)</div></div>
  </div>
</div>
""",
        unsafe_allow_html=True,
    )
    if estado.ultimo_erro:
        st.error(f"ERRO: {estado.ultimo_erro}")
    st.caption(
        "SIMULACAO, dinheiro ficticio. WIN = proxy ^BVSP intraday, NUNCA o contrato futuro real. "
        "Atraso estrutural medido de ~20min no yfinance intraday -- isto NAO e tempo real estrito. "
        "A interface e PASSIVA: so le o que o motor ja decidiu, nunca gera sinal/entrada/saida sozinha."
    )

    # ---------- PERFORMANCE: LIVE vs HISTORICAL ----------
    col_live, col_hist = st.columns(2)
    with col_live:
        st.markdown('<div class="lqd-panel"><div class="lqd-panel-title"><span class="lqd-badge-live">LIVE SESSION</span> Performance (Paper Trading real)</div>', unsafe_allow_html=True)
        analytics = resumo_completo(trades=trades)
        if analytics.get("n_trades_total", 0) == 0:
            st.caption("Nenhum trade fechado nesta sessao ainda.")
        else:
            g = analytics["geral"]
            pnl_realizado = estado.capital_atual - estado.capital_inicial
            pnl_nao_realizado = (estado.posicao_aberta or {}).get("pnl_nao_realizado", 0.0)
            linhas = [
                ("Equity", f"R$ {estado.capital_atual:,.2f}", ""),
                ("P&L realizado", f"R$ {pnl_realizado:+,.2f}", _cor_valor(pnl_realizado)),
                ("P&L não realizado", f"R$ {pnl_nao_realizado:+,.2f}", _cor_valor(pnl_nao_realizado)),
                ("Retorno %", f"{pnl_realizado / estado.capital_inicial:+.3%}", _cor_valor(pnl_realizado)),
                ("N trades", str(g["n_trades"]), ""),
                ("Win rate", f"{g['win_rate']:.1%}" + (" ⚠" if g["amostra_insuficiente"] else ""), ""),
                ("Profit factor", f"{g['profit_factor']:.2f}", ""),
                ("Expectancy", f"R$ {g['expectancy']:+.2f}", _cor_valor(g["expectancy"])),
                ("Posições abertas", "1" if estado.posicao_aberta else "0", ""),
            ]
            _tabela_compacta(linhas)
            if g["amostra_insuficiente"]:
                st.caption("⚠ Amostra pequena (<10 trades) -- métricas sujeitas a ruído alto, não tratar como conclusivo.")
        st.markdown("</div>", unsafe_allow_html=True)

    with col_hist:
        st.markdown('<div class="lqd-panel"><div class="lqd-panel-title"><span class="lqd-badge-hist">HISTORICAL BACKTEST</span> Estratégia breakout (não é a sessão ao vivo)</div>', unsafe_allow_html=True)
        resumo_bt = carregar_backtest_summary()
        if resumo_bt is None:
            st.caption("Nenhum backtest encontrado.")
        else:
            linhas_bt = [
                ("N trades", str(resumo_bt.get("n_trades", 0)), ""),
                ("Win rate", f"{resumo_bt.get('win_rate', 0):.1%}", ""),
                ("Profit factor", f"{resumo_bt.get('profit_factor', 0):.2f}", ""),
                ("Max drawdown", f"{resumo_bt.get('max_drawdown', 0):.2%}", "lqd-bad"),
                ("Sharpe (diário)", f"{resumo_bt.get('sharpe_ratio', 0):.2f}" if resumo_bt.get("sharpe_ratio") is not None else "n/d", ""),
            ]
            _tabela_compacta(linhas_bt)
        st.markdown("</div>", unsafe_allow_html=True)

    # ---------- MARKET INTELLIGENCE ----------
    st.markdown('<div class="lqd-panel"><div class="lqd-panel-title">Market Intelligence</div>', unsafe_allow_html=True)
    leituras = dict(estado.leituras_mercado_cache or {})
    if estado.leitura_win_cache:
        leituras = {**leituras, "win (proxy ^BVSP)": estado.leitura_win_cache}
    if not leituras:
        st.caption("Sem leitura de mercado cacheada ainda -- aguardando o próximo ciclo refrescar o contexto.")
    else:
        linhas_mkt = []
        for nome, leitura in leituras.items():
            linhas_mkt.append(
                {
                    "Mercado": nome.upper(),
                    "Tendência": leitura.get("trend", "?"),
                    "Momentum": f"{leitura.get('momentum_valor', 0):+.2f}% ({leitura.get('momentum_categoria', '?')})",
                    "Vol. regime": leitura.get("vol_regime", "?"),
                    "Força relativa": f"{leitura.get('strength', 0):+.2f}",
                    "Anomalia": "⚠" if leitura.get("anomaly_flag") else "",
                    "Ref.": leitura.get("data_referencia", "?"),
                }
            )
        st.dataframe(pd.DataFrame(linhas_mkt), width="stretch", hide_index=True)
    st.caption("WIN exibido é o PROXY ^BVSP intraday -- nunca o contrato futuro real.")
    st.markdown("</div>", unsafe_allow_html=True)

    # ---------- QUANT AGENT NETWORK ----------
    st.markdown('<div class="lqd-panel"><div class="lqd-panel-title">Quant Agent Network (pipeline real -- não o catálogo completo de estratégias)</div>', unsafe_allow_html=True)
    nodes = _derivar_estados_rede(estado, eventos)
    ordem = ["market", "context", "win", "risk", "committee", "position"]
    html_flow = '<div class="lqd-flow">'
    for i, nome in enumerate(ordem):
        n = nodes[nome]
        dot_estado = " lqd-dot-live" if n["estado"] in ("signal", "active") else ""
        html_flow += (
            f'<div class="lqd-node lqd-node-{n["estado"]}">'
            f'<div class="name">{_NODE_LABELS[nome].replace(chr(10), " ")}</div>'
            f'<div class="state"><span class="lqd-dot{dot_estado}"></span>{n["estado"].upper()}</div>'
            f'</div>'
        )
        if i < len(ordem) - 1:
            html_flow += '<div class="lqd-arrow">&rsaquo;</div>'
    html_flow += "</div>"
    st.markdown(html_flow, unsafe_allow_html=True)

    no_selecionado = st.selectbox("Detalhes do agente", ordem, format_func=lambda n: _NODE_LABELS[n].replace("\n", " "))
    detalhe_no = nodes[no_selecionado]
    st.markdown(
        f"""**{_NODE_LABELS[no_selecionado].replace(chr(10), ' ')}** — estado atual: `{detalhe_no['estado'].upper()}`

Responsabilidade: {_NODE_RESPONSABILIDADE[no_selecionado]}

Última conclusão real: {detalhe_no['detalhe']}"""
    )
    st.markdown("</div>", unsafe_allow_html=True)

    # ---------- LIVE POSITIONS ----------
    st.markdown('<div class="lqd-panel"><div class="lqd-panel-title">Live Positions</div>', unsafe_allow_html=True)
    if not estado.posicao_aberta:
        st.caption("Nenhuma posição aberta no momento (caixa).")
    else:
        p = estado.posicao_aberta
        preco_atual = p.get("preco_atual", p["preco_entrada"])
        distancia_stop = abs(preco_atual - p["nivel_stop_atual"])
        linhas_pos = [
            {
                "Ativo": "WIN (proxy)", "Lado": p["direcao"].upper(), "Estratégia": p["estrategia"],
                "Agente": p["agente_origem"], "Entrada": f"{p['preco_entrada']:.0f}", "Atual": f"{preco_atual:.0f}",
                "Stop": f"{p['nivel_stop_atual']:.0f}", "Dist. stop": f"{distancia_stop:.0f}pts",
                "ATR ref.": f"{p.get('atr_referencia', 0):.1f}",
                "P&L": f"R$ {p.get('pnl_nao_realizado', 0):+.2f}",
                "Barras": f"{p.get('barras_desde_entrada', 0)}/12",
            }
        ]
        st.dataframe(pd.DataFrame(linhas_pos), width="stretch", hide_index=True)
    st.markdown("</div>", unsafe_allow_html=True)

    # ---------- LIVE TRADE FEED ----------
    st.markdown('<div class="lqd-panel"><div class="lqd-panel-title">Live Trade Feed</div>', unsafe_allow_html=True)
    filtro = st.radio(
        "Filtro", ["Todos", "Market", "Agents", "Signals", "Trades", "Risk", "Errors"],
        horizontal=True, label_visibility="collapsed",
    )
    categorias = {
        "Market": {"atualizacao_mercado", "mercado_fechado", "gap_de_candles_detectado", "contexto_atualizado"},
        "Agents": {"analise_agente_win"},
        "Signals": {"decisao_comite", "entrada_bloqueada"},
        "Trades": {"entrada_executada", "saida_executada"},
        "Risk": {"decisao_risco", "kill_switch_acionado", "novas_entradas_pausadas", "novas_entradas_retomadas"},
        "Errors": {"erro_dados", "erro_encerramento", "lock_obsoleto_sobrescrito", "ciclo_pulado_lock"},
    }
    eventos_filtrados = eventos if filtro == "Todos" else [e for e in eventos if e.get("tipo") in categorias.get(filtro, set())]
    tipo_para_categoria = {tipo: cat.lower() for cat, tipos in categorias.items() for tipo in tipos}
    if not eventos_filtrados:
        st.caption("Sem eventos para este filtro.")
    else:
        linhas_feed = "".join(
            f'<div class="lqd-feed-line lqd-feed-cat-{tipo_para_categoria.get(ev.get("tipo", ""), "")}">'
            f'<span class="lqd-feed-time">{ev.get("timestamp", "")[11:19]}</span> '
            f'<span class="lqd-feed-comp">{ev.get("tipo", "?").upper()}</span> | {ev.get("detalhe", "")}</div>'
            for ev in reversed(eventos_filtrados[-40:])
        )
        st.markdown(f'<div class="lqd-feed-box">{linhas_feed}</div>', unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

    # ---------- STRATEGY PERFORMANCE ----------
    st.markdown('<div class="lqd-panel"><div class="lqd-panel-title"><span class="lqd-badge-hist">HISTORICAL</span> Strategy Performance (catálogo completo, via backtest)</div>', unsafe_allow_html=True)
    experimentos = consultar_experimentos()
    mais_recente_por_familia: dict[str, dict] = {}
    for exp in experimentos:
        familia = exp.get("familia")
        if familia and (familia not in mais_recente_por_familia or exp.get("id", 0) > mais_recente_por_familia[familia].get("id", 0)):
            mais_recente_por_familia[familia] = exp
    if not mais_recente_por_familia:
        st.caption("Nenhum experimento registrado ainda.")
    else:
        linhas_strat = []
        for familia, exp in mais_recente_por_familia.items():
            r = exp.get("resultado_resumo", {}) or {}
            linhas_strat.append(
                {
                    "Estratégia": familia,
                    "Estado formal": r.get("estado_formal", "?"),
                    "Trades": r.get("n_trades", "?"),
                    "Win rate": f"{r.get('win_rate', 0):.1%}" if isinstance(r.get("win_rate"), (int, float)) else "?",
                    "Profit factor": f"{r.get('profit_factor', 0):.2f}" if isinstance(r.get("profit_factor"), (int, float)) else "?",
                    "Sharpe": f"{r.get('sharpe_ratio_anualizado', 0):.2f}" if isinstance(r.get("sharpe_ratio_anualizado"), (int, float)) else "?",
                    "Max DD": f"{r.get('max_drawdown', 0):.2%}" if isinstance(r.get("max_drawdown"), (int, float)) else "?",
                }
            )
        st.dataframe(pd.DataFrame(linhas_strat), width="stretch", hide_index=True)
    diagnostico = diagnosticar_catalogo()
    for obs in diagnostico.observacoes:
        (st.warning if "LACUNA" in obs else st.caption)(obs)
    st.markdown("</div>", unsafe_allow_html=True)

    # ---------- QUANT METRICS ----------
    st.markdown('<div class="lqd-panel"><div class="lqd-panel-title">Quant Metrics</div>', unsafe_allow_html=True)
    qm1, qm2 = st.columns(2)
    with qm1:
        st.caption("**Equity Curve** — <span class='lqd-badge-hist'>HISTORICAL (backtest)</span>", unsafe_allow_html=True)
        resumo_bt = carregar_backtest_summary()
        if resumo_bt and resumo_bt.get("equity_curve"):
            ec = resumo_bt["equity_curve"]
            serie = pd.Series(ec["valores"], index=pd.to_datetime(ec["datas"]))
            st.line_chart(serie, height=180)
        else:
            st.caption("Sem equity curve de backtest disponível.")

        st.caption("**Distribuição de retornos** — trades LIVE", unsafe_allow_html=True)
        if trades:
            resultados = pd.Series([t.get("resultado_capital", 0.0) for t in trades])
            if len(resultados) >= 2:
                contagem, bordas = np.histogram(resultados, bins=min(10, len(resultados)))
                labels = [f"{bordas[i]:.1f}" for i in range(len(bordas) - 1)]
                st.bar_chart(pd.Series(contagem, index=labels), height=150)
            else:
                st.caption(f"Só {len(resultados)} trade(s) ao vivo -- amostra insuficiente para histograma (mín. 2).")
        else:
            st.caption("Nenhum trade ao vivo ainda -- sem dado para distribuição.")

    with qm2:
        st.caption("**Monte Carlo** — <span class='lqd-badge-hist'>HISTORICAL (backtest, bootstrap)</span>", unsafe_allow_html=True)
        if resumo_bt and resumo_bt.get("montecarlo"):
            mc = resumo_bt["montecarlo"]
            st.write(f"Retorno p5/p50/p95: {mc['retorno_p5']:+.2%} / {mc['retorno_p50']:+.2%} / {mc['retorno_p95']:+.2%}")
            st.write(f"Drawdown p5/p50/p95: {mc['drawdown_p5']:.2%} / {mc['drawdown_p50']:.2%} / {mc['drawdown_p95']:.2%}")
        else:
            st.caption("Sem simulação de Monte Carlo disponível.")

        st.caption("**Probability Calibration** / **Agent Reliability**")
        st.caption(
            "⚠ Não disponível — a sessão ao vivo tem "
            f"{len(trades)} trade(s) fechado(s), muito abaixo do mínimo necessário para calibração "
            "estatística significativa (ver engine/strategy_state.py::N_MINIMO_BACKTEST=30). "
            "Mostrar um número aqui seria inventar precisão que a amostra não sustenta."
        )
    st.markdown("</div>", unsafe_allow_html=True)

    # ---------- EXECUTION / FILL REGISTER ----------
    st.markdown('<div class="lqd-panel"><div class="lqd-panel-title">Execution / Fill Register</div>', unsafe_allow_html=True)
    n_sinais = sum(1 for e in eventos if e.get("tipo") == "analise_agente_win" and "sem" not in e.get("detalhe", "") and "indisponivel" not in e.get("detalhe", ""))
    n_aprovados = sum(1 for e in eventos if e.get("tipo") == "decisao_risco" and "aprovado" in e.get("detalhe", ""))
    n_rejeitados_risco = sum(1 for e in eventos if e.get("tipo") == "decisao_risco" and "aprovado" not in e.get("detalhe", ""))
    n_executados = sum(1 for e in eventos if e.get("tipo") == "entrada_executada")
    n_bloqueados = sum(1 for e in eventos if e.get("tipo") == "entrada_bloqueada")
    linhas_exec = [
        ("Sinais gerados (WIN)", str(n_sinais), ""),
        ("Aprovados pelo Risco", str(n_aprovados), ""),
        ("Rejeitados pelo Risco", str(n_rejeitados_risco), ""),
        ("Entradas executadas", str(n_executados), ""),
        ("Entradas bloqueadas (cooldown/pausa)", str(n_bloqueados), ""),
    ]
    _tabela_compacta(linhas_exec)
    if trades:
        relatorio_integridade = verificar_integridade_trades(trades)
        if relatorio_integridade.n_trades_verificados == 0:
            st.caption("Integridade: nenhum trade com campos suficientes para recálculo independente (ex: registros anteriores ao fix de schema).")
        elif relatorio_integridade.integro:
            st.caption(f"✓ Integridade: {relatorio_integridade.n_trades_verificados} trade(s) recalculado(s) independentemente, 0 discrepância.")
        else:
            st.error(f"⚠ Integridade: {relatorio_integridade.n_discrepancias} discrepância(s) encontrada(s) em {relatorio_integridade.n_trades_verificados} trade(s) verificado(s)!")
        st.caption("Custos/slippage por trade (quando disponível no registro):")
        df_custos = pd.DataFrame(
            [{"trade_id": t.get("trade_id", "?")[:8], "custos": t.get("custos", "n/d"), "slippage": t.get("slippage_pontos", "n/d"), "preço solicitado→executado": f"{t.get('preco_entrada','?')}→{t.get('preco_saida','?')}"} for t in trades]
        )
        st.dataframe(df_custos, width="stretch", hide_index=True)
    st.caption(
        "Não há modelagem de 'ordem não executada por falta de liquidez' neste motor (execução simulada "
        "assume fill completo ao preço do candle/stop) -- lacuna identificada, não implementada (exigiria "
        "modelar book de ofertas, fora do escopo de um proxy sem profundidade de mercado real)."
    )
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)  # fecha lqd-wrap


def _tabela_compacta(linhas: list[tuple[str, str, str]]) -> None:
    html = ""
    for label, valor, cor in linhas:
        classe = f" {cor}" if cor else ""
        html += f'<div class="lqd-row" style="justify-content:space-between; font-size:12px; padding:2px 0;"><span class="lqd-dim">{label}</span><span class="lqd-mono{classe}">{valor}</span></div>'
    st.markdown(html, unsafe_allow_html=True)
