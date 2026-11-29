"""
Dashboard Streamlit do win-quant-lab (V1).

SOMENTE SIMULACAO: nenhum dinheiro real, nenhuma conexao a corretora ou
MT5. O WIN exibido aqui usa ^BVSP como PROXY TEMPORARIO (ver README.md e
agents/win_agent.py). Todo numero de "capital"/"equity" neste dashboard e
ficticio, gerado por engine/simulate.py e engine/backtest.py.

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

st.title("win-quant-lab -- laboratorio multiagente (V1)")
st.warning(
    "SIMULACAO com dinheiro ficticio. Sem conexao a corretora ou MT5. "
    "O 'WIN' exibido aqui usa ^BVSP como PROXY TEMPORARIO -- nao e o contrato futuro real."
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
    "win-quant-lab V1 -- dados diarios via yfinance, WIN = proxy ^BVSP, sem corretora/MT5. "
    "Ver README.md e docs/research_log.md para detalhes e limitacoes."
)
