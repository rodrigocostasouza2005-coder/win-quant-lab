"""
Dashboard Streamlit do win-quant-lab.

SOMENTE SIMULACAO: nenhum dinheiro real, nenhuma conexao a corretora ou
MT5. O WIN exibido aqui usa ^BVSP como PROXY TEMPORARIO (ver README.md,
`engine/data_provenance.py` e `agents/win_agent.py`). Todo numero de
"capital"/"equity"/"P&L" neste dashboard e ficticio.

4 abas (reformulacao visual 2026-12-01, design system compartilhado em
`dashboard/theme.py` -- ver docstring daquele modulo pro motivo):
  1. Modo Sombra Diario + Backtest (V1, sem mudanca de comportamento).
  2. Paper Trading Intraday (missao 2026-11-30,
     `docs/auditoria_paper_trading_intraday_2026-11-30.md`) -- simulacao
     continua durante o pregao, ver `engine/paper_trading_engine.py`.
  3. LIVE QUANT DESK (`dashboard/live_quant_desk.py`).
  4. Monte Carlo Intraday (missao 2026-12-03, especificacao v3) --
     ferramenta de pesquisa sobre `engine/montecarlo_intraday.py`,
     SEM recalcular nada (so chama a funcao do modulo e exibe o
     resultado -- ver docstring da secao abaixo).

Rodar com: streamlit run dashboard/app.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dashboard import theme  # noqa: E402
from agents.research_agent import CATALOGO_FAMILIAS, diagnosticar_catalogo  # noqa: E402
from engine.data_provenance import classificar_fonte_win_atual  # noqa: E402
from engine.paper_trading_engine import (  # noqa: E402
    health_check as _health_check_global,
    ler_estado as _ler_estado_global,
)
from engine.research_memory import consultar_experimentos  # noqa: E402

SIM_STATE_PATH = ROOT / "data" / "processed" / "sim_state.json"
BACKTEST_METRICS_PATH = ROOT / "data" / "processed" / "backtest_summary.json"

st.set_page_config(page_title="QUANT LAB (SIMULACAO)", layout="wide")
theme.inject_css()


def carregar_sim_state() -> dict | None:
    if not SIM_STATE_PATH.exists():
        return None
    with open(SIM_STATE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def carregar_backtest_summary() -> dict | None:
    if not BACKTEST_METRICS_PATH.exists():
        return None
    with open(BACKTEST_METRICS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _gerar_dados_se_ausentes() -> None:
    """data/processed/*.json e regenerevel e fica fora do git (.gitignore) --
    num deploy novo (ex: Streamlit Community Cloud), esses arquivos nao
    existem ainda no container. Gera 1x, silenciosamente, na primeira
    carga; chamadas seguintes reutilizam o arquivo ja gravado em disco.
    Falha aqui NAO e fatal -- o dashboard cai de volta nas mensagens
    "nenhum dado encontrado" ja existentes abaixo."""
    if not SIM_STATE_PATH.exists():
        try:
            from engine.simulate import run_simulate

            with st.spinner("Primeira carga: gerando sim_state.json (modo sombra)..."):
                run_simulate()
        except Exception as exc:  # noqa: BLE001 -- geracao e best-effort, nunca bloqueia o dashboard
            st.caption(f"Nao foi possivel gerar sim_state.json automaticamente: {exc}")

    if not BACKTEST_METRICS_PATH.exists():
        try:
            from pathlib import Path as _Path

            from engine.backtest import _salvar_resumo_json, run_backtest

            with st.spinner("Primeira carga: rodando backtest completo (pode levar 1-2 min)..."):
                resultado = run_backtest()
                _salvar_resumo_json(resultado, _Path(BACKTEST_METRICS_PATH))
        except Exception as exc:  # noqa: BLE001
            st.caption(f"Nao foi possivel gerar backtest_summary.json automaticamente: {exc}")


# ---------------------------------------------------------------------------
# Dados globais lidos 1x por rerun, usados no header (igual nas 3 abas)
# e na sidebar de status persistente. Nenhum destes e especifico de 1
# aba -- sao o mesmo snapshot real de estado do sistema em todo lugar.
# ---------------------------------------------------------------------------

_estado_pt_global = _ler_estado_global()
_saude_global = _health_check_global()
_provenancia_global = classificar_fonte_win_atual()
_diagnostico_global = diagnosticar_catalogo()

theme.render_sidebar(
    estado_pt=_estado_pt_global,
    provenancia=_provenancia_global,
    diagnostico=_diagnostico_global,
)

aba_sombra, aba_paper_trading, aba_live_desk, aba_montecarlo = st.tabs(
    ["Modo Sombra Diario + Backtest", "Paper Trading Intraday", "LIVE QUANT DESK", "MONTE CARLO INTRADAY"]
)

with aba_sombra:
    theme.render_header(
        "MODO SOMBRA + BACKTEST",
        estado_pt=_estado_pt_global,
        provenancia=_provenancia_global,
        saude=_saude_global,
    )

    _gerar_dados_se_ausentes()
    estado = carregar_sim_state()

    if estado is None:
        st.info(
            "Nenhum estado de simulacao encontrado ainda. Rode `python -m engine.simulate` "
            "para gerar data/processed/sim_state.json."
        )
    else:
        st.caption(
            f"Referencia do modo sombra: {estado.get('data_referencia', '?')} "
            f"(atualizado em {estado.get('atualizado_em', '?')})"
        )

        # ---------- NIVEL 1: capital, posicao, sinal/decisao do comite ----------
        decisao = estado.get("decisao_comite", {})
        posicao = estado.get("posicao_aberta")
        capital_inicial = estado.get("capital_inicial", 0)
        capital_atual = estado.get("capital_atual", 0)
        pnl = capital_atual - capital_inicial

        with theme.panel("Capital, posicao e decisao do comite (ficticio)", nivel=1):
            texto_posicao = (
                f"{posicao.get('direcao', '?')} @ {posicao.get('preco_entrada', 0):.0f}" if posicao else "nenhuma"
            )
            theme.stat_grid(
                [
                    (theme.formatar_moeda(capital_atual), "Capital atual", ""),
                    (theme.formatar_moeda(pnl, signed=True), "P&amp;L ficticio", theme.cor_valor(pnl)),
                    (
                        f"{decisao.get('acao', '?')} ({decisao.get('direcao', '?')})",
                        "Acao do comite (sinal atual)",
                        "",
                    ),
                    (theme.formatar_pct(decisao.get("confianca", 0)), "Confianca consolidada", ""),
                    (texto_posicao, "Posicao aberta (exposicao)", ""),
                ],
                grande=True,
            )

        # ---------- NIVEL 2: contexto de mercado / regime ----------
        contexto = estado.get("contexto", {})
        with theme.panel("Contexto de mercado e regime (Context Agent)"):
            c1, c2 = st.columns(2)
            with c1:
                st.metric("Apetite a risco", contexto.get("risk_appetite", "?"))
            with c2:
                st.metric("Confianca do consenso", theme.formatar_pct(contexto.get("confidence", 0)))
            if contexto.get("divergences"):
                st.warning("Divergencias detectadas:\n" + "\n".join(f"- {d}" for d in contexto["divergences"]))

        # ---------- NIVEL 3: detalhe tecnico / justificativa / backtest ----------
        with st.expander("Leitura detalhada dos 6 agentes de mercado"):
            theme.render_leituras_mercado(estado.get("leituras_mercado", {}))

        with st.expander("Justificativa linha a linha do Comite de Investimento"):
            for linha in decisao.get("justificativa", []):
                st.markdown(f"- {linha}")

    with st.expander("Backtest historico (pesquisa/diagnostico, nao e a sessao ao vivo)", expanded=(estado is None)):
        resumo = carregar_backtest_summary()
        if resumo is None:
            st.info(
                "Nenhum resumo de backtest encontrado. Rode `python -m engine.backtest` "
                "(o script tambem grava data/processed/backtest_summary.json via engine/backtest.py)."
            )
        else:
            theme.render_backtest_summary(resumo, compacto=False, with_curves=True)

    st.caption(
        "win-quant-lab -- dados diarios via yfinance, WIN = proxy ^BVSP, sem corretora/MT5. "
        "Ver README.md e docs/research_log.md para detalhes e limitacoes."
    )


with aba_paper_trading:
    from engine.paper_trading_engine import (
        MAX_BARRAS_HOLDING_INTRADAY,
        MULTIPLICADOR_ATR_STOP_INTRADAY,
        STALENESS_ALERTA_MINUTOS,
        ler_estado,
        encerrar_sessao,
        esta_kill_switch_ativo,
        health_check,
        iniciar_sessao,
        ler_eventos,
        ler_trades,
        pausar_novas_entradas,
        retomar_novas_entradas,
        tick,
    )
    from engine.intraday_data_source import INTERVAL_PADRAO, PERIODO_PADRAO

    theme.render_header(
        "PAPER TRADING INTRADAY",
        estado_pt=_estado_pt_global,
        provenancia=_provenancia_global,
        saude=_saude_global,
    )

    pt_estado = ler_estado()
    status_exib = pt_estado.status_exibicao()

    # ---------- NIVEL 1: status, capital/equity, P&L, posicao, risco ----------
    pnl_realizado = pt_estado.capital_atual - pt_estado.capital_inicial
    pnl_nao_realizado = (pt_estado.posicao_aberta or {}).get("pnl_nao_realizado", 0.0)
    retorno_dia = pt_estado.capital_atual - pt_estado.capital_dia_inicio

    with theme.panel("Status, capital e P&amp;L (simulado)", nivel=1):
        theme.stat_grid(
            [
                (theme.pill_status_sessao(status_exib), "Status da sessao", ""),
                (theme.formatar_moeda(pt_estado.capital_atual), "Equity atual", ""),
                (theme.formatar_moeda(pnl_realizado, signed=True), "P&amp;L realizado", theme.cor_valor(pnl_realizado)),
                (theme.formatar_moeda(pnl_nao_realizado, signed=True), "P&amp;L nao realizado", theme.cor_valor(pnl_nao_realizado)),
                (theme.formatar_moeda(retorno_dia, signed=True), "Retorno do dia", theme.cor_valor(retorno_dia)),
                ("1" if pt_estado.posicao_aberta else "0", "Posicoes abertas", ""),
            ],
            grande=True,
        )
        if pt_estado.ultimo_erro:
            st.error(f"Erro: {pt_estado.ultimo_erro}")

    # ---------- NIVEL 2: proveniencia de dados do WIN (nunca confundir com real) ----------
    with theme.panel("Proveniencia de dados do WIN", badge_html=theme.badge_data_status(_provenancia_global.status) + " "):
        pv = _provenancia_global
        pv1, pv2, pv3 = st.columns(3)
        with pv1:
            st.caption("Instrumento")
            st.markdown(f"**{pv.ativo}** ({pv.bolsa}, {pv.tipo})")
            st.caption(f"Contrato: {pv.contrato or 'n/a (indice a vista, sem contrato)'}")
            st.caption(f"Vencimento: {pv.vencimento or 'n/a'}")
        with pv2:
            st.caption("Timeframe / fonte")
            st.markdown(f"`{pv.timeframe}` -- {INTERVAL_PADRAO}/{PERIODO_PADRAO} (yfinance)")
            st.caption(pv.fonte)
        with pv3:
            st.caption("Timestamps (UTC)")
            st.markdown(f"Cotacao: `{pv.timestamp_cotacao.isoformat()}`")
            st.markdown(f"Ingestao: `{pv.timestamp_ingestao.isoformat()}`")
        if pv.status.value == "PROXY":
            st.warning(
                "Fonte classificada como PROXY -- `^BVSP` (Ibovespa a vista), NAO o contrato futuro WIN. "
                "Novas entradas abrem normalmente mesmo assim (decisao do Rodrigo em 2026-12-14, ver "
                "`docs/decisao_reverter_bloqueio_proxy_2026-12-14.md`) -- os resultados do paper trading "
                "nao validam a estrategia no contrato real, so no proxy."
            )

    with st.expander("Saude do motor (health check)", expanded=False):
        saude = health_check()
        sh1, sh2, sh3, sh4 = st.columns(4)
        with sh1:
            st.metric("Kill switch", "ATIVO" if saude["kill_switch_ativo"] else "inativo")
        with sh2:
            atraso = saude["atraso_minutos_desde_ultimo_candle"]
            st.metric(
                "Atraso desde ultimo candle",
                f"{atraso:.1f} min" if atraso is not None else "n/d",
                help=f"Limiar de alerta: {STALENESS_ALERTA_MINUTOS}min (calibrado pelo atraso estrutural "
                "medido do yfinance, ~20min -- ver docs/auditoria_operacional_paper_trading_2026-11-30.md)",
            )
        with sh3:
            if saude["atraso_alerta"]:
                st.error("Atraso acima do normal -- possivel falha do agendador")
            else:
                st.success("Dentro do esperado")
        with sh4:
            st.metric("Eventos recentes analisados", saude["eventos_recentes_analisados"])
        st.caption(f"Contagem por tipo de evento: {saude['contagem_eventos_por_tipo']}")

    # ---------- NIVEL 3: observabilidade operacional (missao 2026-12-02/03) ----------
    with st.expander("Observabilidade operacional (metricas derivadas de eventos/log reais)", expanded=False):
        from engine.observability import classificar_estado_feed, calcular_resumo_operacional

        resumo_op = calcular_resumo_operacional()
        estado_feed = classificar_estado_feed(
            ultimo_erro=pt_estado.ultimo_erro,
            atraso_minutos=saude["atraso_minutos_desde_ultimo_candle"],
            atraso_alerta=saude["atraso_alerta"],
            sessao_ativa=pt_estado.sessao_ativa,
        )
        st.markdown(f"**Estado do feed agora:** `{estado_feed}`")

        st.caption("Alimentacao de dados")
        oc1, oc2, oc3, oc4 = st.columns(4)
        with oc1:
            st.metric("Ticks totais (log)", resumo_op.ticks_totais if resumo_op.ticks_totais is not None else "n/d")
        with oc2:
            st.metric("Desconexoes", resumo_op.desconexoes_total)
        with oc3:
            st.metric("Dados rejeitados (sanity-check)", resumo_op.dados_rejeitados_total)
        with oc4:
            st.metric("Reconexoes", resumo_op.reconexoes_total)

        st.caption("Processamento de candles")
        oc5, oc6, oc7, oc8 = st.columns(4)
        with oc5:
            st.metric("Candles novos (eventos)", resumo_op.candles_novos_eventos)
        with oc6:
            st.metric("Candles via gap (estimado)", resumo_op.candles_novos_estimados_via_gap)
        with oc7:
            st.metric("Gaps detectados", resumo_op.gaps_detectados_total)
        with oc8:
            st.metric("Ciclos pulados (lock)", resumo_op.ciclos_pulados_por_lock_total)

        st.caption("Operacao")
        oc9, oc10, oc11, oc12 = st.columns(4)
        with oc9:
            st.metric("Sinais identificados", resumo_op.sinais_identificados_total)
        with oc10:
            st.metric("Sinais aprovados", resumo_op.sinais_aprovados_total)
        with oc11:
            st.metric("Sinais bloqueados", resumo_op.sinais_bloqueados_total)
        with oc12:
            st.metric("Stops executados", resumo_op.stops_executados_total)

        if resumo_op.motivos_bloqueio:
            st.caption("Motivos de bloqueio (contagem real, nao categorias inventadas)")
            st.json(resumo_op.motivos_bloqueio)

        if resumo_op.observacoes:
            for obs_txt in resumo_op.observacoes:
                st.caption(f"Nota: {obs_txt}")

    # ---------- NIVEL 2: controles operacionais ----------
    with theme.panel("Controles"):
        ctrl1, ctrl2, ctrl3, ctrl4, ctrl5 = st.columns(5)
        with ctrl1:
            if st.button("Iniciar", disabled=(status_exib in ("RUNNING", "PAUSED")), width="stretch"):
                iniciar_sessao()
                st.rerun()
        with ctrl2:
            if st.button("Pausar novas entradas", disabled=(status_exib != "RUNNING"), width="stretch"):
                pausar_novas_entradas()
                st.rerun()
        with ctrl3:
            if st.button("Retomar", disabled=(status_exib != "PAUSED"), width="stretch"):
                retomar_novas_entradas()
                st.rerun()
        with ctrl4:
            if st.button("Encerrar sessao", disabled=(status_exib == "STOPPED"), width="stretch", type="primary"):
                encerrar_sessao()
                st.rerun()
        with ctrl5:
            if st.button("Executar 1 ciclo agora", disabled=(status_exib not in ("RUNNING", "PAUSED")), width="stretch"):
                with st.spinner("Rodando 1 ciclo (busca dado real via yfinance)..."):
                    resultado_ciclo = tick()
                st.toast(f"Ciclo: {resultado_ciclo.get('status')}")
                st.rerun()
        st.caption(
            "'Pausar novas entradas' NAO interrompe a gestao de posicoes ja abertas (stop/tempo "
            "maximo continuam sendo avaliados). 'Encerrar sessao' fecha qualquer posicao aberta "
            "explicitamente, nunca a abandona."
        )

    pt_estado = ler_estado()  # recarrega apos possivel acao de controle

    # ---------- NIVEL 1 (detalhe): posicao aberta ----------
    with theme.panel("Posicao aberta", nivel=1):
        if pt_estado.posicao_aberta:
            p = pt_estado.posicao_aberta
            tabela_posicao = pd.DataFrame(
                [
                    {
                        "Ativo": "WIN (proxy ^BVSP)",
                        "Lado": p["direcao"],
                        "Entrada": f"{p['preco_entrada']:.0f}",
                        "Preco atual": f"{p.get('preco_atual', p['preco_entrada']):.0f}",
                        "Stop": f"{p['nivel_stop_atual']:.0f}",
                        "P&L": f"R$ {p.get('pnl_nao_realizado', 0.0):+.2f}",
                        "Barras desde entrada": f"{p.get('barras_desde_entrada', 0)}/{MAX_BARRAS_HOLDING_INTRADAY}",
                    }
                ]
            )
            st.dataframe(tabela_posicao, width="stretch", hide_index=True)
            with st.expander("Detalhes completos da posicao"):
                st.json(p)
        else:
            st.caption("Nenhuma posicao aberta no momento.")

    # ---------- NIVEL 2: resultado por categoria (contexto operacional) ----------
    from engine.paper_trading_analytics import resumo_completo

    trades = ler_trades()
    with theme.panel("Resultado por categoria"):
        analytics = resumo_completo(trades=trades)
        if "mensagem" in analytics:
            st.caption(analytics["mensagem"])
        else:
            def _tabela_de_grupos(titulo: str, grupos: dict) -> None:
                st.markdown(f"**{titulo}**")
                if not grupos:
                    st.caption("Sem dados suficientes pra essa quebra.")
                    return
                linhas = []
                for nome, m in grupos.items():
                    linhas.append(
                        {
                            "Grupo": nome + (" (amostra pequena)" if m["amostra_insuficiente"] else ""),
                            "N trades": m["n_trades"],
                            "Win rate": theme.formatar_pct(m["win_rate"]),
                            "Profit factor": f"{m['profit_factor']:.2f}",
                            "Expectancy": theme.formatar_moeda(m["expectancy"], signed=True),
                            "Resultado total": theme.formatar_moeda(m["resultado_total"], signed=True),
                        }
                    )
                st.dataframe(pd.DataFrame(linhas), width="stretch", hide_index=True)

            ac1, ac2 = st.columns(2)
            with ac1:
                _tabela_de_grupos("Por estrategia", analytics["por_estrategia"])
                _tabela_de_grupos("LONG vs. SHORT", analytics["por_direcao"])
            with ac2:
                _tabela_de_grupos("Por agente", analytics["por_agente"])
                _tabela_de_grupos("Por horario de entrada", analytics["por_horario"])
            st.caption(
                "Sharpe NUNCA aparece nessas quebras (decisao deliberada -- exige serie diaria de "
                "equity, nao faz sentido sobre uma amostra de trades; ver engine/paper_trading_analytics.py)."
            )
        st.caption(
            f"Position Manager intraday: stop ATR(14 barras x {INTERVAL_PADRAO}) x "
            f"{MULTIPLICADOR_ATR_STOP_INTRADAY} | saida por tempo maximo: {MAX_BARRAS_HOLDING_INTRADAY} barras."
        )

    # ---------- NIVEL 2/3: catalogo de estrategias (Research Agent) ----------
    with theme.panel("Catalogo de estrategias (Research Agent) -- estado formal real"):
        theme.render_catalogo_estrategias(CATALOGO_FAMILIAS, consultar_experimentos())
        if _diagnostico_global.nenhuma_familia_chegou_a_execucao_continua:
            st.warning(
                "Nenhuma familia chegou a PAPER_TRADING/APPROVED ainda -- so o breakout "
                "(VALIDATION) roda neste motor hoje, ver docstring de engine/paper_trading_engine.py."
            )
        for obs in _diagnostico_global.observacoes:
            (st.warning if "LACUNA" in obs else st.caption)(obs)
        st.caption(
            "Research Agent so sugere/diagnostica -- nunca aprova, promove ou decide estado de "
            "estrategia sozinho (ver agents/research_agent.py)."
        )

    # ---------- NIVEL 2: PRONTIDAO OPERACIONAL (missao 2026-12-03) ----------
    with theme.panel("PRONTIDAO OPERACIONAL -- evidencia real de simulacao, nao liberacao de dinheiro real"):
        from engine.readiness import avaliar_prontidao_todas_familias

        st.caption(
            "Classificacao objetiva, derivada so de experimentos ja registrados -- nenhuma nota "
            "ou percentual de confianca inventado. Mesmo VALIDADA EM SIMULACAO NAO autoriza "
            "dinheiro real (ver docs/missao_capital_pequeno_2026-12-03.md para os 10 criterios "
            "separados exigidos antes disso)."
        )
        for pf in avaliar_prontidao_todas_familias():
            with st.container(border=True):
                st.markdown(f"**{pf.familia}** &nbsp; {theme.badge_prontidao(pf.classificacao)}", unsafe_allow_html=True)
                if pf.n_trades is not None:
                    pr1, pr2, pr3, pr4 = st.columns(4)
                    with pr1:
                        st.metric("N trades", pf.n_trades)
                    with pr2:
                        st.metric("Profit factor", f"{pf.profit_factor:.3f}" if pf.profit_factor is not None else "n/d")
                    with pr3:
                        st.metric("Max drawdown", theme.formatar_pct(pf.max_drawdown) if pf.max_drawdown is not None else "n/d")
                    with pr4:
                        st.metric("Estado formal motor", pf.estado_formal_motor or "n/d")
                if pf.pendencias:
                    st.caption("Pendencias para avancar de classificacao:")
                    for pend in pf.pendencias:
                        st.caption(f"- {pend}")
                st.caption(pf.fonte_dados)

    # ---------- NIVEL 3: feed de eventos e historico (detalhe/log) ----------
    with st.expander("Feed de eventos (mais recentes primeiro)"):
        eventos = ler_eventos(limite=100)
        if not eventos:
            st.caption("Nenhum evento registrado ainda -- inicie a sessao e rode um ciclo.")
        else:
            for ev in reversed(eventos[-30:]):
                ts = ev.get("timestamp", "")
                st.text(f"[{ts}] {ev.get('tipo', '?')}: {ev.get('detalhe', '')}")

    with st.expander("Historico de operacoes"):
        if not trades:
            st.caption("Nenhuma operacao registrada ainda.")
        else:
            df_trades = pd.DataFrame(trades)
            colunas_exibir = [
                c
                for c in [
                    "data_entrada", "data_saida", "estrategia", "direcao", "preco_entrada", "preco_saida",
                    "motivo_saida", "resultado_capital", "custos", "slippage_pontos",
                ]
                if c in df_trades.columns
            ]
            st.dataframe(df_trades[colunas_exibir].iloc[::-1], width="stretch", hide_index=True)

    st.caption("Ver docs/auditoria_paper_trading_intraday_2026-11-30.md para limitacoes conhecidas.")


with aba_live_desk:
    from engine.paper_trading_engine import (
        health_check as _lqd_health_check,
        ler_estado as _lqd_ler_estado,
        ler_eventos as _lqd_ler_eventos,
        ler_trades as _lqd_ler_trades,
    )
    from engine.paper_trading_analytics import resumo_completo as _lqd_resumo_completo
    from engine.research_memory import consultar_experimentos as _lqd_consultar_experimentos
    from agents.research_agent import diagnosticar_catalogo as _lqd_diagnosticar_catalogo
    from engine.integrity_check import verificar_integridade_trades as _lqd_verificar_integridade
    from dashboard import live_quant_desk

    live_quant_desk.render(
        ler_estado=_lqd_ler_estado,
        ler_eventos=_lqd_ler_eventos,
        ler_trades=_lqd_ler_trades,
        health_check=_lqd_health_check,
        resumo_completo=_lqd_resumo_completo,
        diagnosticar_catalogo=_lqd_diagnosticar_catalogo,
        verificar_integridade_trades=_lqd_verificar_integridade,
        consultar_experimentos=_lqd_consultar_experimentos,
        carregar_backtest_summary=carregar_backtest_summary,
        provenancia=_provenancia_global,
        catalogo_familias=CATALOGO_FAMILIAS,
    )


with aba_montecarlo:
    from datetime import datetime, timezone

    from agents.strategy import EstrategiaBreakoutFalseBreakout, EstrategiaMomentumAbsoluto
    from engine.backtest_intraday import _calcular_contexto_por_dia, MERCADOS_GLOBAIS, run_backtest_intraday
    from engine.data_loader import TICKERS, load_all
    from engine.intraday_data_source import INTERVAL_PADRAO, PERIODO_PADRAO, YFinanceIntradaySource
    from engine.montecarlo_intraday import (
        CriteriosComparabilidade,
        executar_montecarlo_bar_a_barra_com_sensibilidade,
    )

    VERSAO_METODOLOGICA_MC = "v3 (aprovada 2026-12-03)"

    theme.render_header("MONTE CARLO INTRADAY", estado_pt=_estado_pt_global, provenancia=_provenancia_global, saude=_saude_global)

    st.caption(
        "Ferramenta de PESQUISA, nao de execucao -- investiga se um trade individual tem respaldo em "
        "trajetorias de preco REAIS de outros dias (nunca sinteticas). Nao altera estrategia, parametros, "
        "paper trading ou gestao de risco. Ver engine/montecarlo_intraday.py para a especificacao completa."
    )

    @st.cache_data(ttl=300, show_spinner="Carregando dado intraday + rodando backtest (cache de 5min)...")
    def _carregar_backtests_para_mc():
        src = YFinanceIntradaySource()
        df_win = src.load_intraday("win", TICKERS["win"], interval=INTERVAL_PADRAO, periodo=PERIODO_PADRAO)
        dados_macro = {nome: df for nome, df in load_all().items() if nome in MERCADOS_GLOBAIS}
        dias_presentes = sorted({ts.normalize() for ts in df_win.index})
        contexto_por_dia = _calcular_contexto_por_dia(dados_macro, dias_presentes)

        resultado_breakout = run_backtest_intraday(df_win, EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False))
        resultado_momentum = run_backtest_intraday(df_win, EstrategiaMomentumAbsoluto(janela=252, limiar=0.10))
        return df_win, contexto_por_dia, resultado_breakout, resultado_momentum

    try:
        df_win_mc, contexto_por_dia_mc, resultado_breakout_mc, resultado_momentum_mc = _carregar_backtests_para_mc()
    except Exception as exc:  # noqa: BLE001 -- fonte de dado e externa (yfinance), falha nunca derruba o dashboard
        st.error(f"Nao foi possivel carregar dado intraday para o Monte Carlo: {exc}")
        st.stop()

    trades_por_familia = {
        "breakout_false_breakout_intraday_5m": resultado_breakout_mc.trades,
        "momentum_absoluto_intraday_5m": resultado_momentum_mc.trades,
    }

    with theme.panel("Selecionar trade avaliado", nivel=1):
        col_familia, col_trade = st.columns(2)
        with col_familia:
            familia_escolhida = st.selectbox("Familia / estrategia", list(trades_por_familia.keys()))
        trades_disponiveis = trades_por_familia[familia_escolhida]
        if trades_disponiveis.empty:
            st.warning(f"Nenhum trade real registrado para '{familia_escolhida}' no periodo intraday disponivel.")
            st.stop()
        with col_trade:
            opcoes_trade = [
                f"#{i} -- {row['data_entrada']} ({row['direcao']}, {row['motivo_saida']})"
                for i, row in trades_disponiveis.iterrows()
            ]
            indice_escolhido = st.selectbox("Trade real", range(len(opcoes_trade)), format_func=lambda i: opcoes_trade[i])
        trade = trades_disponiveis.iloc[indice_escolhido]

    with st.expander("Filtros de comparabilidade (heuristicos -- ver engine/montecarlo_intraday.py)", expanded=False):
        c1, c2, c3 = st.columns(3)
        with c1:
            tol_horario = st.slider("Tolerancia horario (barras de 5min)", 0, 6, 1)
            tol_vol = st.slider("Tolerancia de volatilidade (razao)", 0.1, 2.0, 0.5, step=0.1)
        with c2:
            tol_barras_restantes = st.slider("Tolerancia barras restantes", 1, 40, 12)
            exigir_regime = st.checkbox("Exigir mesmo regime (risk-on/off)", value=True)
        with c3:
            exigir_alinhamento = st.checkbox("Exigir mesmo alinhamento direcional", value=True)
        criterios_mc = CriteriosComparabilidade(
            tolerancia_horario_barras=tol_horario, tolerancia_volatilidade_razao=tol_vol,
            tolerancia_barras_restantes=tol_barras_restantes, exigir_mesmo_regime=exigir_regime,
            exigir_mesmo_alinhamento_direcional=exigir_alinhamento,
        )
        st.caption(
            "Afrouxar estes filtros AUMENTA N, mas tambem aumenta o risco de comparar dias nao-comparaveis "
            "de verdade -- a classificacao (NAO_AVALIAVEL/EXPLORATORIO/MAIS_CONSISTENTE) nao muda de "
            "significado so porque N subiu. Ver docs da missao para a justificativa de cada tolerancia padrao."
        )

    timestamp_avaliacao = datetime.now(timezone.utc)
    ts_entrada = pd.Timestamp(trade["data_entrada"])
    direcao_num = 1 if trade["direcao"] == "compra" else -1

    par_mc = executar_montecarlo_bar_a_barra_com_sensibilidade(
        df_win_mc, dia_entrada=ts_entrada, horario_entrada=ts_entrada.time(),
        preco_entrada=float(trade["preco_entrada"]), direcao=direcao_num, nivel_stop=float(trade["nivel_stop"]),
        tamanho_fracao_capital=float(trade["tamanho_fracao_capital"]), resultado_capital_real=float(trade["resultado_capital"]),
        motivo_saida_real=trade["motivo_saida"], contexto_por_dia=contexto_por_dia_mc, criterios=criterios_mc,
    )
    principal = par_mc.principal_aditiva
    sensibilidade = par_mc.sensibilidade_multiplicativa

    # ---------- NIVEL 1: resultado da avaliacao ----------
    with theme.panel("Resultado da avaliacao (metodologia ADITIVA -- principal)", badge_html=theme.badge_classificacao_montecarlo(principal.classificacao_amostra) + " ", nivel=1):
        theme.stat_grid(
            [
                (str(principal.n_dias_comparaveis), "N dias doadores", ""),
                (
                    theme.formatar_pct(principal.probabilidade_resultado_positivo) if principal.probabilidade_resultado_positivo is not None else "n/d",
                    "Probabilidade historica condicional", "",
                ),
                (
                    f"[{principal.intervalo_confianca_clopper_pearson[0]:.1%}, {principal.intervalo_confianca_clopper_pearson[1]:.1%}]"
                    if principal.intervalo_confianca_clopper_pearson else "n/d",
                    "IC 95% (Clopper-Pearson)", "",
                ),
                (
                    theme.formatar_pct(principal.percentil_representatividade) if principal.percentil_representatividade is not None else "n/d",
                    "Percentil do resultado real", "",
                ),
            ],
            grande=True,
        )
        if principal.ressalva_intervalo_confianca:
            st.warning(principal.ressalva_intervalo_confianca)
        for aviso in principal.avisos:
            st.caption(f"Nota: {aviso}")

    # ---------- NIVEL 2: resultado real observado vs. distribuicao ----------
    with theme.panel("Resultado real observado (separado da probabilidade historica)"):
        rc1, rc2, rc3 = st.columns(3)
        with rc1:
            st.metric("Motivo de saida (real)", principal.resultado_real_observado["motivo_saida"])
        with rc2:
            st.metric("Resultado (real)", theme.formatar_moeda(principal.resultado_real_observado["resultado_capital"], signed=True))
        with rc3:
            st.metric("Direcao", trade["direcao"])

        if principal.distribuicao_motivo_saida:
            st.caption("Distribuicao de motivos de saida entre as trajetorias contrafactuais:")
            st.json(principal.distribuicao_motivo_saida)
            valores_contrafactuais = [d.resultado_capital_contrafactual for d in principal.dias_doadores_utilizados if d.resultado_capital_contrafactual is not None]
            theme.render_histograma_contrafactual(valores_contrafactuais, cor=theme.GOOD)
        else:
            st.caption("Amostra insuficiente para distribuicao de resultados contrafactuais.")

    # ---------- NIVEL 2: aditiva vs. multiplicativa ----------
    with theme.panel("Comparacao: aditiva (principal) vs. multiplicativa (sensibilidade secundaria)"):
        comp1, comp2 = st.columns(2)
        with comp1:
            st.markdown("**ADITIVA** -- preserva pontos absolutos (metodologia oficial)")
            theme.stat_grid(
                [
                    (str(principal.n_dias_comparaveis), "N", ""),
                    (theme.formatar_pct(principal.probabilidade_resultado_positivo) if principal.probabilidade_resultado_positivo is not None else "n/d", "Prob.", ""),
                ],
            )
        with comp2:
            st.markdown("**MULTIPLICATIVA** -- escala proporcional (sensibilidade, NUNCA o numero principal)")
            theme.stat_grid(
                [
                    (str(sensibilidade.n_dias_comparaveis), "N", ""),
                    (theme.formatar_pct(sensibilidade.probabilidade_resultado_positivo) if sensibilidade.probabilidade_resultado_positivo is not None else "n/d", "Prob.", ""),
                ],
            )
        st.caption(
            "Os 2 numeros NUNCA sao combinados. Divergencia grande entre eles sinaliza que a conclusao "
            "depende da premissa de traducao de preco escolhida -- tratar com cautela adicional nesse caso."
        )

    # ---------- NIVEL 3: rastreabilidade ----------
    with st.expander("Rastreabilidade desta avaliacao", expanded=False):
        st.json(
            {
                "ativo": "WIN (proxy ^BVSP)",
                "familia": familia_escolhida,
                "data_operacao": str(ts_entrada.date()),
                "horario_entrada": str(ts_entrada.time()),
                "resultado_real": principal.resultado_real_observado,
                "transformacao_principal": "aditiva",
                "n_dias_doadores": principal.n_dias_comparaveis,
                "dias_doadores": [d.data for d in principal.dias_doadores_utilizados],
                "versao_metodologica": VERSAO_METODOLOGICA_MC,
                "timestamp_avaliacao_utc": timestamp_avaliacao.isoformat(),
            }
        )
        st.caption(
            "Esta avaliacao NAO e persistida entre sessoes (recalculada a cada selecao, cache de 5min so "
            "para o backtest/dado intraday) -- o projeto ainda nao tem infraestrutura de historico de "
            "avaliacoes de Monte Carlo; criar isso seria persistencia nova, fora do escopo autorizado "
            "desta missao."
        )

    if principal.concentracao_temporal:
        with st.expander("Concentracao temporal dos dias doadores", expanded=False):
            st.json(principal.concentracao_temporal)
            st.caption(
                "Mesmo com N nominal suficiente, doadores concentrados numa janela curta de calendario "
                "NAO sao observacoes verdadeiramente independentes -- ver docs da auditoria estatistica."
            )
