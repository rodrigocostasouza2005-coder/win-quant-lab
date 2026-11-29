"""
Modo "sombra" com dinheiro ficticio: roda o pipeline completo dos 9 agentes
sobre o dado MAIS RECENTE disponivel via yfinance (com refresh do cache) e
persiste o estado resultante em data/processed/sim_state.json.

IMPORTANTE: este modulo NAO conecta a nenhuma corretora ou ao MT5. Ele so
reaplica o pipeline de agentes sobre dados de mercado publicos (yfinance) e
grava o resultado em disco. Nao envia, nem recebe, nenhuma ordem real.

Pode ser chamado repetidamente (ex: uma vez por dia): ele mantem a posicao
ficticia aberta entre chamadas (se houver) e a equity acumulada, sem
duplicar estado -- cada chamada sobrescreve data/processed/sim_state.json
com o estado mais atual, e so fecha/abre posicao quando o dado mais
recente justifica.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from agents.committee_agent import CommitteeAgent
from agents.context_agent import ContextAgent
from agents.market_agent import MarketAgent
from agents.risk_agent import EstadoRisco, RiskAgent
from agents.win_agent import WinAgent
from engine.backtest import CUSTO_FIXO_PONTOS, MERCADOS_GLOBAIS, SLIPPAGE_PONTOS, WIN_NOME
from engine.data_loader import TICKERS, load_all
from engine.execution import simular_fechamento

_PROCESSED_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"
_SIM_STATE_PATH = _PROCESSED_DIR / "sim_state.json"

CAPITAL_INICIAL_PADRAO = 10_000.0


def _carregar_estado_anterior() -> dict:
    if _SIM_STATE_PATH.exists():
        with open(_SIM_STATE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _salvar_estado(estado: dict) -> None:
    _PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with open(_SIM_STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2, default=str)


def run_simulate(refresh: bool = True, capital_inicial: float = CAPITAL_INICIAL_PADRAO) -> dict:
    estado_anterior = _carregar_estado_anterior()
    dados = load_all(refresh=refresh)

    agentes_mercado = {nome: MarketAgent(TICKERS[nome], nome) for nome in MERCADOS_GLOBAIS}
    context_agent = ContextAgent()
    win_agent = WinAgent(TICKERS[WIN_NOME], WIN_NOME)
    risk_agent = RiskAgent()
    committee_agent = CommitteeAgent()

    leituras_globais = {nome: agente.read(dados[nome]) for nome, agente in agentes_mercado.items()}
    contexto = context_agent.consolidate(leituras_globais)

    df_win = dados[WIN_NOME]
    leitura_win_mercado = win_agent.leitura_mercado(df_win)
    sinal = win_agent.read(df_win, contexto)

    estado_risco_dict = estado_anterior.get("estado_risco", {})
    estado_risco = EstadoRisco(
        perdas_consecutivas=estado_risco_dict.get("perdas_consecutivas", 0),
        perda_do_dia=estado_risco_dict.get("perda_do_dia", 0.0),
        bloqueado_no_dia=estado_risco_dict.get("bloqueado_no_dia", False),
        dias_bloqueio_restantes=estado_risco_dict.get("dias_bloqueio_restantes", 0),
        ultima_data_processada=estado_risco_dict.get("ultima_data_processada"),
    )

    data_atual_str = df_win.index[-1].date().isoformat()
    data_anterior_sim = estado_anterior.get("data_referencia")
    if data_anterior_sim and data_anterior_sim != data_atual_str:
        estado_risco.novo_dia(data_atual_str)

    risco = risk_agent.decide(sinal, estado_risco)
    decisao = committee_agent.decide(df_win.index[-1].date(), contexto, sinal, risco)

    capital_atual = estado_anterior.get("capital_atual", capital_inicial)
    posicao_aberta = estado_anterior.get("posicao_aberta")

    # Fecha posicao ficticia aberta anteriormente, se houver, usando o preco
    # de fechamento mais recente (equivalente a 1 barra de holding, igual
    # ao backtest).
    trade_fechado = None
    if posicao_aberta:
        preco_entrada = posicao_aberta["preco_entrada"]
        direcao_anterior = posicao_aberta["direcao"]
        tamanho_anterior = posicao_aberta["tamanho_fracao_capital"]
        preco_saida = float(df_win["Close"].iloc[-1])

        sinal_direcao = 1 if direcao_anterior == "compra" else -1
        fechamento = simular_fechamento(
            preco_entrada=preco_entrada,
            preco_saida=preco_saida,
            direcao=sinal_direcao,
            custo_pontos=CUSTO_FIXO_PONTOS,
            slippage_pontos=SLIPPAGE_PONTOS,
            capital=capital_atual,
            tamanho_fracao=tamanho_anterior,
        )
        resultado_capital = fechamento["resultado_capital"]
        capital_atual = fechamento["capital_apos"]
        estado_risco.registrar_resultado(resultado_capital / capital_inicial, risk_agent.limite_perdas_consecutivas)

        trade_fechado = {
            "data_entrada": posicao_aberta["data_entrada"],
            "data_saida": data_atual_str,
            "direcao": direcao_anterior,
            "preco_entrada": preco_entrada,
            "preco_saida": preco_saida,
            "resultado_capital": resultado_capital,
        }
        posicao_aberta = None

    # Abre nova posicao ficticia se o comite decidiu agir.
    if decisao.acao in ("comprar", "vender") and posicao_aberta is None:
        posicao_aberta = {
            "data_entrada": data_atual_str,
            "direcao": decisao.direcao,
            "preco_entrada": float(df_win["Close"].iloc[-1]),
            "tamanho_fracao_capital": risco.tamanho,
        }

    novo_estado = {
        "atualizado_em": datetime.now(timezone.utc).isoformat(),
        "data_referencia": data_atual_str,
        "aviso": (
            "SIMULACAO com dinheiro ficticio. Sem conexao a corretora ou MT5. "
            "WIN e um PROXY (^BVSP) nesta V1 -- ver README."
        ),
        "leituras_mercado": {
            nome: asdict(leitura) for nome, leitura in {**leituras_globais, WIN_NOME: leitura_win_mercado}.items()
        },
        "contexto": asdict(contexto),
        "sinal_win": asdict(sinal),
        "risco": asdict(risco),
        "decisao_comite": asdict(decisao),
        "estado_risco": asdict(estado_risco),
        "capital_inicial": capital_inicial,
        "capital_atual": capital_atual,
        "posicao_aberta": posicao_aberta,
        "ultimo_trade_fechado": trade_fechado,
    }

    _salvar_estado(novo_estado)
    return novo_estado


if __name__ == "__main__":
    estado = run_simulate()
    print(f"sim_state.json atualizado em {_SIM_STATE_PATH}")
    print(f"Data de referencia: {estado['data_referencia']}")
    print(f"Decisao do comite: {estado['decisao_comite']['acao']} ({estado['decisao_comite']['direcao']})")
    print(f"Capital ficticio atual: R$ {estado['capital_atual']:.2f}")
