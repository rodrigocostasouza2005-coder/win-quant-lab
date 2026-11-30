"""
Agente WIN: analisa a estrutura propria do "WIN" (nesta V1, o proxy
^BVSP -- ver aviso abaixo) e gera um WinSignal.

PROXY TEMPORARIO: o contrato futuro WIN (mini-indice B3) nao tem fonte
gratuita de dados historicos diarios de qualidade via yfinance. Usamos
^BVSP (Ibovespa a vista) como PLACEHOLDER explicito para o desenvolvimento
e validacao do pipeline nesta V1. Quando houver conexao MT5 (fase futura,
fora de escopo aqui), o ticker/fonte deve ser substituido pelo contrato WIN
real -- toda a logica de agente abaixo deve continuar valendo, so a fonte
de dados troca. NAO usar este agente com dinheiro real enquanto o proxy
estiver ativo.

Linha de pesquisa desta V1: Breakout / False Breakout em barras diarias --
ver research/001-breakout-false-breakout/hypothesis.md para o racional
completo. Resumo do setup: rompimento da maxima/minima das ultimas N barras
diarias (N parametrizavel, padrao 20) confirmado por volume relativo acima
da media.

Regra de ouro: o ContextRead recebido do agente de Contexto e FILTRO, nao
gatilho. O WIN pode gerar um sinal que diverge do contexto global -- isso
so reduz a confianca do sinal, nunca o bloqueia (quem pode bloquear e o
agente de Risco, adiante no pipeline).
"""

from __future__ import annotations

import pandas as pd

from agents.base import ContextRead, WinSignal
from agents.market_agent import MarketAgent
from agents.strategy import EstrategiaBreakoutFalseBreakout, EstrategiaSinal

N_LOOKBACK_PADRAO = 20
FILTRO_VOLUME_MULTIPLICADOR = 1.2
VOLUME_MEDIA_JANELA = 20


class WinAgent:
    """Fase 4: a deteccao de setup foi extraida para `agents/strategy.py`
    (`EstrategiaSinal`) -- `WinAgent` agora so aplica a logica GENERICA
    (comum a qualquer familia de estrategia) de combinar o setup
    detectado com o `ContextRead` para produzir confianca final. O
    default (`estrategia=None`) usa `EstrategiaBreakoutFalseBreakout` com
    os MESMOS parametros de antes -- comportamento byte-a-byte identico
    ao pre-Fase 4 (ver `tests/test_strategy.py` para a prova de
    regressao)."""

    def __init__(
        self,
        ticker: str = "^BVSP",
        nome: str = "win_proxy_bvsp",
        n_lookback: int = N_LOOKBACK_PADRAO,
        estrategia: EstrategiaSinal | None = None,
    ):
        self.ticker = ticker
        self.nome = nome
        self.n_lookback = n_lookback
        self._market_agent = MarketAgent(ticker, nome)
        self.estrategia: EstrategiaSinal = estrategia if estrategia is not None else EstrategiaBreakoutFalseBreakout(
            n_lookback=n_lookback,
            filtro_volume_multiplicador=FILTRO_VOLUME_MULTIPLICADOR,
            volume_media_janela=VOLUME_MEDIA_JANELA,
        )

    def read(self, df: pd.DataFrame, contexto: ContextRead) -> WinSignal:
        deteccao = self.estrategia.detectar(df)

        if deteccao.setup == "nenhum" or not deteccao.confirmado:
            return WinSignal(
                setup="nenhum", direcao="nenhuma", confirma_contexto=False, confianca=0.0, motivo=deteccao.motivo
            )

        setup = deteccao.setup
        direcao = deteccao.direcao
        direcao_contexto_esperada = "compra" if contexto.risk_appetite == "risk-on" else (
            "venda" if contexto.risk_appetite == "risk-off" else None
        )

        confirma_contexto = direcao_contexto_esperada == direcao
        confianca_base = 0.6
        if confirma_contexto:
            confianca = min(confianca_base + 0.25 * contexto.confidence, 0.95)
            motivo = (
                f"{deteccao.motivo}; direcao ({direcao}) alinhada ao "
                f"contexto global ({contexto.risk_appetite})"
            )
        else:
            confianca = max(confianca_base - 0.25, 0.2)
            motivo = (
                f"{deteccao.motivo}; direcao ({direcao}) DIVERGE do "
                f"contexto global ({contexto.risk_appetite}) -- confianca reduzida, sinal mantido"
            )

        return WinSignal(
            setup=setup,
            direcao=direcao,
            confirma_contexto=confirma_contexto,
            confianca=round(confianca, 2),
            motivo=motivo,
        )

    def leitura_mercado(self, df: pd.DataFrame):
        """Leitura de mercado 'crua' do proprio WIN (tendencia/momentum/vol/etc),
        reusando o MarketAgent generico -- util pro dashboard mostrar o WIN
        junto dos outros 6 mercados."""
        return self._market_agent.read(df)
