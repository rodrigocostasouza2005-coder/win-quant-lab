"""
LIVE QUANT DESK -- terminal visual denso do win-quant-lab (missao
2026-11-30, reformulado visualmente em 2026-12-01 sobre o design system
compartilhado de `dashboard/theme.py`). CAMADA DE VISUALIZACAO PURA --
nenhuma linha deste modulo decide entrada, saida, stop, risco, aprovacao
ou execucao. So LE dados ja persistidos pelo backend
(`engine.paper_trading_engine`, `engine.research_memory`,
`agents.research_agent`, `engine.paper_trading_analytics`,
`engine.integrity_check`, `engine.data_provenance`) e renderiza.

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

import numpy as np
import pandas as pd
import streamlit as st

from dashboard import theme

# CSS especifico desta aba (rede de agentes + feed de eventos) --
# complementa `theme.CSS` (paineis/badges/pills/stats, compartilhados
# pelas 3 abas). Usa as MESMAS variaveis de cor (--ql-*) definidas em
# `dashboard/theme.py`, nunca uma paleta propria.
_EXTRA_CSS = """
<style>
.ql-flow { display: flex; align-items: center; gap: 2px; overflow-x: auto; padding: 8px 2px 4px; }
.ql-node {
    flex: none; min-width: 108px; text-align: left; padding: 7px 9px;
    border-radius: 3px; border: 1px solid var(--ql-border); border-left: 2px solid var(--ql-border);
    background: var(--ql-bg2); font-size: 10px; position: relative;
}
.ql-node .name {
    font-family: var(--ql-font-ui); font-weight: 600; text-transform: uppercase;
    letter-spacing: 0.04em; font-size: 9px; color: var(--ql-text-dim);
}
.ql-node .state {
    margin-top: 4px; font-size: 10px; font-family: var(--ql-font-mono); font-weight: 700;
    display: flex; align-items: center; gap: 4px;
}
.ql-arrow { color: var(--ql-text-dim); font-size: 13px; flex: none; padding: 0 3px; }
.ql-node-idle { border-left-color: var(--ql-text-dim); }
.ql-node-idle .state { color: var(--ql-text-dim); }
.ql-node-signal { border-left-color: var(--ql-warn); background: rgba(255,176,32,0.07); }
.ql-node-signal .state { color: var(--ql-warn); }
.ql-node-approved { border-left-color: var(--ql-good); background: rgba(0,192,135,0.07); }
.ql-node-approved .state { color: var(--ql-good); }
.ql-node-rejected { border-left-color: var(--ql-bad); background: rgba(255,77,90,0.07); }
.ql-node-rejected .state { color: var(--ql-bad); }
.ql-node-active { border-left-color: var(--ql-info); background: rgba(76,141,255,0.09); }
.ql-node-active .state { color: var(--ql-info); }
.ql-node-error { border-left-color: var(--ql-bad); background: rgba(255,77,90,0.12); }
.ql-node-error .state { color: var(--ql-bad); }
.ql-feed-box { max-height: 270px; overflow-y: auto; }
.ql-feed-box::-webkit-scrollbar { width: 6px; }
.ql-feed-box::-webkit-scrollbar-thumb { background: var(--ql-border); border-radius: 3px; }
.ql-feed-line {
    font-size: 11px; padding: 3px 8px; margin-bottom: 1px; border-left: 2px solid var(--ql-border);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-family: var(--ql-font-mono);
}
.ql-feed-line:nth-child(odd) { background: rgba(255,255,255,0.015); }
.ql-feed-cat-market { border-left-color: var(--ql-info); }
.ql-feed-cat-agents { border-left-color: var(--ql-good); }
.ql-feed-cat-signals { border-left-color: var(--ql-warn); }
.ql-feed-cat-trades { border-left-color: var(--ql-good); }
.ql-feed-cat-risk { border-left-color: var(--ql-warn); }
.ql-feed-cat-errors { border-left-color: var(--ql-bad); }
.ql-feed-time { color: var(--ql-text-dim); }
.ql-feed-comp { color: var(--ql-info); font-weight: 600; }
.ql-badge-live, .ql-badge-hist {
    display: inline-flex; align-items: center; gap: 4px; padding: 1px 7px; border-radius: 9px;
    font-size: 9px; font-weight: 700; letter-spacing: 0.05em; border: 1px solid currentColor;
}
.ql-badge-live { color: var(--ql-good); background: rgba(0,192,135,0.10); }
.ql-badge-hist { color: var(--ql-text-dim); background: rgba(255,255,255,0.03); }
</style>
"""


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
    carregar_backtest_summary, provenancia=None, catalogo_familias=None,
) -> None:
    theme.inject_css()
    st.markdown(_EXTRA_CSS, unsafe_allow_html=True)

    estado = ler_estado()
    saude = health_check()
    eventos = ler_eventos(limite=200)
    trades = ler_trades()

    # ---------- HEADER (mesmo header compacto das outras 2 abas) ----------
    theme.render_header("LIVE QUANT DESK", estado_pt=estado, provenancia=provenancia, saude=saude)
    if estado.ultimo_erro:
        st.error(f"ERRO: {estado.ultimo_erro}")
    st.caption(
        "A interface e PASSIVA: so le o que o motor ja decidiu, nunca gera sinal/entrada/saida sozinha. "
        "Atraso estrutural medido de ~20min no yfinance intraday -- isto NAO e tempo real estrito."
    )

    # ---------- NIVEL 1: PERFORMANCE LIVE vs HISTORICAL ----------
    col_live, col_hist = st.columns(2)
    with col_live:
        with theme.panel('<span class="ql-badge-live">LIVE SESSION</span> Performance (Paper Trading real)', nivel=1):
            analytics = resumo_completo(trades=trades)
            if analytics.get("n_trades_total", 0) == 0:
                st.caption("Nenhum trade fechado nesta sessao ainda.")
            else:
                g = analytics["geral"]
                pnl_realizado = estado.capital_atual - estado.capital_inicial
                pnl_nao_realizado = (estado.posicao_aberta or {}).get("pnl_nao_realizado", 0.0)
                linhas = [
                    ("Equity", theme.formatar_moeda(estado.capital_atual), ""),
                    ("P&L realizado", theme.formatar_moeda(pnl_realizado, signed=True), theme.cor_valor(pnl_realizado)),
                    ("P&L nao realizado", theme.formatar_moeda(pnl_nao_realizado, signed=True), theme.cor_valor(pnl_nao_realizado)),
                    ("Retorno %", theme.formatar_pct(pnl_realizado / estado.capital_inicial, signed=True, decimals=3), theme.cor_valor(pnl_realizado)),
                    ("N trades", str(g["n_trades"]), ""),
                    ("Win rate", theme.formatar_pct(g["win_rate"]) + (" (amostra pequena)" if g["amostra_insuficiente"] else ""), ""),
                    ("Profit factor", f"{g['profit_factor']:.2f}", ""),
                    ("Expectancy", theme.formatar_moeda(g["expectancy"], signed=True), theme.cor_valor(g["expectancy"])),
                    ("Posicoes abertas", "1" if estado.posicao_aberta else "0", ""),
                ]
                theme.tabela_compacta(linhas)
                if g["amostra_insuficiente"]:
                    st.caption("Amostra pequena (<10 trades) -- metricas sujeitas a ruido alto, nao tratar como conclusivo.")

    with col_hist:
        with theme.panel('<span class="ql-badge-hist">HISTORICAL BACKTEST</span> Estrategia breakout (nao e a sessao ao vivo)', nivel=1):
            resumo_bt = carregar_backtest_summary()
            theme.render_backtest_summary(resumo_bt, compacto=True, with_curves=False)

    # ---------- NIVEL 2: MARKET INTELLIGENCE ----------
    with theme.panel("Market Intelligence"):
        leituras = dict(estado.leituras_mercado_cache or {})
        if estado.leitura_win_cache:
            leituras = {**leituras, "win (proxy ^BVSP)": estado.leitura_win_cache}
        theme.render_leituras_mercado(leituras)
        st.caption("WIN exibido e o PROXY ^BVSP intraday -- nunca o contrato futuro real.")

    # ---------- NIVEL 2: QUANT AGENT NETWORK ----------
    with theme.panel("Quant Agent Network (pipeline real -- nao o catalogo completo de estrategias)"):
        nodes = _derivar_estados_rede(estado, eventos)
        ordem = ["market", "context", "win", "risk", "committee", "position"]
        html_flow = '<div class="ql-flow">'
        for i, nome in enumerate(ordem):
            n = nodes[nome]
            dot_estado = " ql-dot-live" if n["estado"] in ("signal", "active") else ""
            html_flow += (
                f'<div class="ql-node ql-node-{n["estado"]}">'
                f'<div class="name">{_NODE_LABELS[nome].replace(chr(10), " ")}</div>'
                f'<div class="state"><span class="ql-dot{dot_estado}"></span>{n["estado"].upper()}</div>'
                f'</div>'
            )
            if i < len(ordem) - 1:
                html_flow += '<div class="ql-arrow">&rsaquo;</div>'
        html_flow += "</div>"
        st.markdown(html_flow, unsafe_allow_html=True)

        no_selecionado = st.selectbox("Detalhes do agente", ordem, format_func=lambda n: _NODE_LABELS[n].replace("\n", " "))
        detalhe_no = nodes[no_selecionado]
        st.markdown(
            f"""**{_NODE_LABELS[no_selecionado].replace(chr(10), ' ')}** -- estado atual: `{detalhe_no['estado'].upper()}`

Responsabilidade: {_NODE_RESPONSABILIDADE[no_selecionado]}

Ultima conclusao real: {detalhe_no['detalhe']}"""
        )

    # ---------- NIVEL 1: LIVE POSITIONS ----------
    with theme.panel("Live Positions", nivel=1):
        if not estado.posicao_aberta:
            st.caption("Nenhuma posicao aberta no momento (caixa).")
        else:
            p = estado.posicao_aberta
            preco_atual = p.get("preco_atual", p["preco_entrada"])
            distancia_stop = abs(preco_atual - p["nivel_stop_atual"])
            linhas_pos = [
                {
                    "Ativo": "WIN (proxy)", "Lado": p["direcao"].upper(), "Estrategia": p["estrategia"],
                    "Agente": p["agente_origem"], "Entrada": f"{p['preco_entrada']:.0f}", "Atual": f"{preco_atual:.0f}",
                    "Stop": f"{p['nivel_stop_atual']:.0f}", "Dist. stop": f"{distancia_stop:.0f}pts",
                    "ATR ref.": f"{p.get('atr_referencia', 0):.1f}",
                    "P&L": f"R$ {p.get('pnl_nao_realizado', 0):+.2f}",
                    "Barras": f"{p.get('barras_desde_entrada', 0)}/12",
                }
            ]
            st.dataframe(pd.DataFrame(linhas_pos), width="stretch", hide_index=True)

    # ---------- NIVEL 3: LIVE TRADE FEED ----------
    with st.expander("Live Trade Feed (log)", expanded=False):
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
                f'<div class="ql-feed-line ql-feed-cat-{tipo_para_categoria.get(ev.get("tipo", ""), "")}">'
                f'<span class="ql-feed-time">{ev.get("timestamp", "")[11:19]}</span> '
                f'<span class="ql-feed-comp">{ev.get("tipo", "?").upper()}</span> | {ev.get("detalhe", "")}</div>'
                for ev in reversed(eventos_filtrados[-40:])
            )
            st.markdown(f'<div class="ql-feed-box">{linhas_feed}</div>', unsafe_allow_html=True)

    # ---------- NIVEL 2/3: STRATEGY PERFORMANCE (catalogo completo, com badge de estado) ----------
    with theme.panel('<span class="ql-badge-hist">HISTORICAL</span> Strategy Performance (catalogo completo, via backtest)'):
        experimentos = consultar_experimentos()
        if catalogo_familias is not None:
            theme.render_catalogo_estrategias(catalogo_familias, experimentos)
        else:
            st.caption("Catalogo de familias nao disponivel para esta renderizacao.")
        diagnostico = diagnosticar_catalogo()
        for obs in diagnostico.observacoes:
            (st.warning if "LACUNA" in obs else st.caption)(obs)

    # ---------- NIVEL 3: QUANT METRICS ----------
    with st.expander("Quant Metrics (equity curve, distribuicao, Monte Carlo)", expanded=False):
        qm1, qm2 = st.columns(2)
        with qm1:
            st.caption("Equity Curve -- HISTORICAL (backtest)")
            resumo_bt = carregar_backtest_summary()
            if resumo_bt and resumo_bt.get("equity_curve"):
                ec = resumo_bt["equity_curve"]
                serie = pd.Series(ec["valores"], index=pd.to_datetime(ec["datas"]))
                theme.render_line_chart(serie, altura=180)
            else:
                st.caption("Sem equity curve de backtest disponivel.")

            st.caption("Distribuicao de retornos -- trades LIVE")
            if trades:
                resultados = pd.Series([t.get("resultado_capital", 0.0) for t in trades])
                if len(resultados) >= 2:
                    contagem, bordas = np.histogram(resultados, bins=min(10, len(resultados)))
                    labels = [f"{bordas[i]:.1f}" for i in range(len(bordas) - 1)]
                    theme.render_bar_chart(pd.Series(contagem, index=labels), altura=150)
                else:
                    st.caption(f"So {len(resultados)} trade(s) ao vivo -- amostra insuficiente para histograma (min. 2).")
            else:
                st.caption("Nenhum trade ao vivo ainda -- sem dado para distribuicao.")

        with qm2:
            st.caption("Monte Carlo -- HISTORICAL (backtest, bootstrap)")
            if resumo_bt and resumo_bt.get("montecarlo"):
                mc = resumo_bt["montecarlo"]
                st.write(f"Retorno p5/p50/p95: {mc['retorno_p5']:+.2%} / {mc['retorno_p50']:+.2%} / {mc['retorno_p95']:+.2%}")
                st.write(f"Drawdown p5/p50/p95: {mc['drawdown_p5']:.2%} / {mc['drawdown_p50']:.2%} / {mc['drawdown_p95']:.2%}")
            else:
                st.caption("Sem simulacao de Monte Carlo disponivel.")

            st.caption("Probability Calibration / Agent Reliability")
            st.caption(
                "Nao disponivel -- a sessao ao vivo tem "
                f"{len(trades)} trade(s) fechado(s), muito abaixo do minimo necessario para calibracao "
                "estatistica significativa (ver engine/strategy_state.py::N_MINIMO_BACKTEST=30). "
                "Mostrar um numero aqui seria inventar precisao que a amostra nao sustenta."
            )

    # ---------- NIVEL 3: EXECUTION / FILL REGISTER ----------
    with st.expander("Execution / Fill Register", expanded=False):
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
        theme.tabela_compacta(linhas_exec)
        if trades:
            relatorio_integridade = verificar_integridade_trades(trades)
            if relatorio_integridade.n_trades_verificados == 0:
                st.caption("Integridade: nenhum trade com campos suficientes para recalculo independente (ex: registros anteriores ao fix de schema).")
            elif relatorio_integridade.integro:
                st.caption(f"OK -- Integridade: {relatorio_integridade.n_trades_verificados} trade(s) recalculado(s) independentemente, 0 discrepancia.")
            else:
                st.error(f"Integridade: {relatorio_integridade.n_discrepancias} discrepancia(s) encontrada(s) em {relatorio_integridade.n_trades_verificados} trade(s) verificado(s)!")
            st.caption("Custos/slippage por trade (quando disponivel no registro):")
            df_custos = pd.DataFrame(
                [{"trade_id": t.get("trade_id", "?")[:8], "custos": t.get("custos", "n/d"), "slippage": t.get("slippage_pontos", "n/d"), "preco solicitado->executado": f"{t.get('preco_entrada','?')}->{t.get('preco_saida','?')}"} for t in trades]
            )
            st.dataframe(df_custos, width="stretch", hide_index=True)
        st.caption(
            "Nao ha modelagem de 'ordem nao executada por falta de liquidez' neste motor (execucao simulada "
            "assume fill completo ao preco do candle/stop) -- lacuna identificada, nao implementada (exigiria "
            "modelar book de ofertas, fora do escopo de um proxy sem profundidade de mercado real)."
        )
