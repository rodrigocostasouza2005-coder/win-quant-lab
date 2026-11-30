"""
Dashboard Streamlit do win-quant-lab.

SOMENTE SIMULACAO: nenhum dinheiro real, nenhuma conexao a corretora ou
MT5. O WIN exibido aqui usa ^BVSP como PROXY TEMPORARIO (ver README.md e
agents/win_agent.py). Todo numero de "capital"/"equity"/"P&L" neste
dashboard e ficticio.

2 abas:
  1. Modo Sombra Diario + Backtest (V1, sem mudanca de comportamento).
  2. Paper Trading Intraday (missao 2026-11-30,
     `docs/auditoria_paper_trading_intraday_2026-11-30.md`) -- simulacao
     continua durante o pregao, ver `engine/paper_trading_engine.py`.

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

SIM_STATE_PATH = ROOT / "data" / "processed" / "sim_state.json"
BACKTEST_METRICS_PATH = ROOT / "data" / "processed" / "backtest_summary.json"

st.set_page_config(page_title="win-quant-lab (SIMULACAO)", layout="wide")

st.title("win-quant-lab -- laboratorio multiagente")
st.warning(
    "SIMULACAO com dinheiro ficticio em TODAS as abas. Sem conexao a corretora ou MT5, "
    "sem ordem real enviada em nenhum momento. O 'WIN' exibido aqui usa ^BVSP como PROXY "
    "TEMPORARIO -- nao e o contrato futuro real."
)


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


aba_sombra, aba_paper_trading, aba_live_desk = st.tabs(
    ["Modo Sombra Diario + Backtest", "Paper Trading Intraday", "LIVE QUANT DESK"]
)

with aba_sombra:
    _gerar_dados_se_ausentes()

    estado = carregar_sim_state()

    if estado is None:
        st.info(
            "Nenhum estado de simulacao encontrado ainda. Rode `python -m engine.simulate` "
            "para gerar data/processed/sim_state.json."
        )
    else:
        st.caption(f"Ultima atualizacao: {estado.get('atualizado_em', '?')} -- referencia: {estado.get('data_referencia', '?')}")

        st.header("1. Leitura dos 6 agentes de mercado")
        leituras = estado.get("leituras_mercado", {})
        cols = st.columns(len(leituras) or 1)
        for col, (nome, leitura) in zip(cols, leituras.items()):
            with col:
                st.subheader(nome)
                st.metric("Tendencia", leitura.get("trend", "?"))
                st.write(f"Momentum: {leitura.get('momentum_categoria', '?')} ({leitura.get('momentum_valor', 0):+.2f}%)")
                st.write(f"Regime de vol.: {leitura.get('vol_regime', '?')}")
                st.write(f"Forca relativa: {leitura.get('strength', 0):+.2f}")
                if leitura.get("anomaly_flag"):
                    st.error(f"Anomalia (z={leitura.get('anomaly_zscore', 0):.2f})")

        st.header("2. Cenario do agente de Contexto")
        contexto = estado.get("contexto", {})
        c1, c2 = st.columns(2)
        with c1:
            st.metric("Apetite a risco", contexto.get("risk_appetite", "?"))
        with c2:
            st.metric("Confianca do consenso", f"{contexto.get('confidence', 0):.0%}")
        if contexto.get("divergences"):
            st.warning("Divergencias detectadas:\n" + "\n".join(f"- {d}" for d in contexto["divergences"]))

        st.header("3. Decisao do Comite (com justificativa completa)")
        decisao = estado.get("decisao_comite", {})
        st.metric("Acao final", f"{decisao.get('acao', '?')} ({decisao.get('direcao', '?')})")
        st.write(f"Confianca consolidada: {decisao.get('confianca', 0):.0%}")
        st.markdown("**Justificativa, linha por linha:**")
        for linha in decisao.get("justificativa", []):
            st.markdown(f"- {linha}")

        st.header("4. Posicao ficticia e equity")
        posicao = estado.get("posicao_aberta")
        cap_col1, cap_col2, cap_col3 = st.columns(3)
        with cap_col1:
            st.metric("Capital inicial (ficticio)", f"R$ {estado.get('capital_inicial', 0):,.2f}")
        with cap_col2:
            st.metric("Capital atual (ficticio)", f"R$ {estado.get('capital_atual', 0):,.2f}")
        with cap_col3:
            if posicao:
                st.metric("Posicao aberta", f"{posicao.get('direcao', '?')} @ {posicao.get('preco_entrada', 0):.0f}")
            else:
                st.metric("Posicao aberta", "nenhuma")

    st.header("5. Backtest historico")
    resumo = carregar_backtest_summary()
    if resumo is None:
        st.info(
            "Nenhum resumo de backtest encontrado. Rode `python -m engine.backtest` "
            "(o script tambem grava data/processed/backtest_summary.json via engine/backtest.py)."
        )
    else:
        m1, m2, m3, m4 = st.columns(4)
        with m1:
            st.metric("Win rate", f"{resumo.get('win_rate', 0):.1%}")
        with m2:
            st.metric("Profit factor", f"{resumo.get('profit_factor', 0):.2f}")
        with m3:
            st.metric("Max drawdown", f"{resumo.get('max_drawdown', 0):.1%}")
        with m4:
            sharpe_val = resumo.get("sharpe_ratio")
            st.metric(
                "Sharpe (serie diaria, anualizado)",
                f"{sharpe_val:.2f}" if sharpe_val is not None else "indisponivel",
            )
        st.write(f"N trades: {resumo.get('n_trades', 0)} | Expectancy por trade: R$ {resumo.get('expectancy', 0):.2f}")

        equity_curve = resumo.get("equity_curve")
        if equity_curve:
            serie = pd.Series(equity_curve["valores"], index=pd.to_datetime(equity_curve["datas"]))
            st.subheader("Equity curve ficticia (backtest)")
            st.line_chart(serie)

        if resumo.get("montecarlo"):
            st.subheader("Monte Carlo (bootstrap, 5.000 cenarios)")
            mc = resumo["montecarlo"]
            st.write(
                f"Retorno final -- p5: {mc['retorno_p5']:+.1%}  p50: {mc['retorno_p50']:+.1%}  p95: {mc['retorno_p95']:+.1%}"
            )
            st.write(
                f"Drawdown maximo -- p5: {mc['drawdown_p5']:.1%}  p50: {mc['drawdown_p50']:.1%}  p95: {mc['drawdown_p95']:.1%}"
            )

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
    from agents.research_agent import diagnosticar_catalogo

    st.warning(
        "PAPER TRADING INTRADAY -- ainda simulacao, dinheiro ficticio. Fonte: yfinance "
        f"({INTERVAL_PADRAO}, {PERIODO_PADRAO}), proxy ^BVSP. Filtro de VOLUME DESATIVADO "
        "(volume intraday do proxy e sempre zero -- achado documentado na auditoria). "
        "ATRASO MEDIDO de ~20 minutos entre o horario real e o candle mais recente disponivel "
        "(medicao empirica real, nao suposicao) -- isto NAO e tempo real estrito, e simulacao "
        "reagindo a dado com atraso estrutural da fonte gratuita."
    )

    pt_estado = ler_estado()
    status_exib = pt_estado.status_exibicao()

    cor_status = {"RUNNING": "green", "PAUSED": "orange", "STOPPED": "gray", "ERROR": "red"}.get(status_exib, "gray")

    st.header("Status")
    h1, h2, h3, h4 = st.columns(4)
    with h1:
        st.markdown(f"**Status:** :{cor_status}[{status_exib}]")
    with h2:
        st.metric("Fonte de dados", f"yfinance {INTERVAL_PADRAO}")
    with h3:
        st.metric("Trades na sessao atual", pt_estado.n_trades_sessao)
    with h4:
        if pt_estado.ultimo_erro:
            st.error(f"Erro: {pt_estado.ultimo_erro}")

    with st.expander("Saúde do motor (health check)", expanded=False):
        saude = health_check()
        sh1, sh2, sh3, sh4 = st.columns(4)
        with sh1:
            st.metric("Kill switch", "ATIVO ⛔" if saude["kill_switch_ativo"] else "inativo")
        with sh2:
            atraso = saude["atraso_minutos_desde_ultimo_candle"]
            st.metric(
                "Atraso desde último candle",
                f"{atraso:.1f} min" if atraso is not None else "n/d",
                help=f"Limiar de alerta: {STALENESS_ALERTA_MINUTOS}min (calibrado pelo atraso estrutural "
                "medido do yfinance, ~20min -- ver docs/auditoria_operacional_paper_trading_2026-11-30.md)",
            )
        with sh3:
            if saude["atraso_alerta"]:
                st.error("⚠️ Atraso acima do normal -- possível falha do agendador")
            else:
                st.success("Dentro do esperado")
        with sh4:
            st.metric("Eventos recentes analisados", saude["eventos_recentes_analisados"])
        st.caption(f"Contagem por tipo de evento: {saude['contagem_eventos_por_tipo']}")

    st.subheader("Controles")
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

    st.header("KPIs")
    k1, k2, k3, k4, k5, k6 = st.columns(6)
    with k1:
        st.metric("Capital inicial", f"R$ {pt_estado.capital_inicial:,.2f}")
    with k2:
        st.metric("Equity atual", f"R$ {pt_estado.capital_atual:,.2f}")
    with k3:
        pnl_realizado = pt_estado.capital_atual - pt_estado.capital_inicial
        st.metric("P&L realizado", f"R$ {pnl_realizado:+,.2f}")
    with k4:
        pnl_nao_realizado = (pt_estado.posicao_aberta or {}).get("pnl_nao_realizado", 0.0)
        st.metric("P&L nao realizado", f"R$ {pnl_nao_realizado:+,.2f}")
    with k5:
        retorno_dia = pt_estado.capital_atual - pt_estado.capital_dia_inicio
        st.metric("Retorno do dia", f"R$ {retorno_dia:+,.2f}")
    with k6:
        st.metric("Posicoes abertas", 1 if pt_estado.posicao_aberta else 0)

    st.header("Posicao aberta")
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
        st.info("Nenhuma posicao aberta no momento.")

    st.header("Feed de eventos (mais recentes primeiro)")
    eventos = ler_eventos(limite=100)
    if not eventos:
        st.info("Nenhum evento registrado ainda -- inicie a sessao e rode um ciclo.")
    else:
        for ev in reversed(eventos[-30:]):
            ts = ev.get("timestamp", "")
            st.text(f"[{ts}] {ev.get('tipo', '?')}: {ev.get('detalhe', '')}")

    st.header("Historico de operacoes")
    trades = ler_trades()
    if not trades:
        st.info("Nenhuma operacao registrada ainda.")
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

    st.header("Resultado por categoria")
    from engine.paper_trading_analytics import resumo_completo

    analytics = resumo_completo(trades=ler_trades())
    if "mensagem" in analytics:
        st.info(analytics["mensagem"])
    else:
        def _tabela_de_grupos(titulo: str, grupos: dict) -> None:
            st.subheader(titulo)
            if not grupos:
                st.caption("Sem dados suficientes pra essa quebra.")
                return
            linhas = []
            for nome, m in grupos.items():
                linhas.append(
                    {
                        "Grupo": nome + (" ⚠️ amostra pequena" if m["amostra_insuficiente"] else ""),
                        "N trades": m["n_trades"],
                        "Win rate": f"{m['win_rate']:.1%}",
                        "Profit factor": f"{m['profit_factor']:.2f}",
                        "Expectancy": f"R$ {m['expectancy']:+.2f}",
                        "Resultado total": f"R$ {m['resultado_total']:+.2f}",
                    }
                )
            st.dataframe(pd.DataFrame(linhas), width="stretch", hide_index=True)

        ac1, ac2 = st.columns(2)
        with ac1:
            _tabela_de_grupos("Por estratégia", analytics["por_estrategia"])
            _tabela_de_grupos("LONG vs. SHORT", analytics["por_direcao"])
        with ac2:
            _tabela_de_grupos("Por agente", analytics["por_agente"])
            _tabela_de_grupos("Por horário de entrada", analytics["por_horario"])
        st.caption(
            "Sharpe NUNCA aparece nessas quebras (decisao deliberada -- exige serie diaria de "
            "equity, nao faz sentido sobre uma amostra de trades; ver engine/paper_trading_analytics.py)."
        )

    st.caption(
        f"Position Manager intraday: stop ATR(14 barras x {INTERVAL_PADRAO}) x "
        f"{MULTIPLICADOR_ATR_STOP_INTRADAY} | saida por tempo maximo: {MAX_BARRAS_HOLDING_INTRADAY} barras. "
        "Ver docs/auditoria_paper_trading_intraday_2026-11-30.md para limitacoes conhecidas."
    )

    st.header("Estratégias: catálogo e lacunas (Research Agent)")
    diagnostico = diagnosticar_catalogo()
    dg1, dg2 = st.columns(2)
    with dg1:
        st.subheader("Por estado formal")
        if diagnostico.contagem_por_estado_formal:
            st.dataframe(
                pd.DataFrame(
                    [{"Estado": k, "N famílias": v} for k, v in diagnostico.contagem_por_estado_formal.items()]
                ),
                width="stretch",
                hide_index=True,
            )
        else:
            st.caption("Nenhuma família avaliada formalmente ainda.")
        if diagnostico.familias_bloqueadas:
            st.caption(f"Bloqueadas (falta de dado): {', '.join(diagnostico.familias_bloqueadas)}")
    with dg2:
        st.subheader("Lacunas identificadas")
        for obs in diagnostico.observacoes:
            if "LACUNA" in obs:
                st.warning(obs)
            else:
                st.caption(obs)
    st.caption(
        "Research Agent so sugere/diagnostica -- nunca aprova, promove ou decide estado de "
        "estrategia sozinho (ver agents/research_agent.py)."
    )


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
    )
