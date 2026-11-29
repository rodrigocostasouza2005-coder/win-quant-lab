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

N_LOOKBACK_PADRAO = 20
FILTRO_VOLUME_MULTIPLICADOR = 1.2
VOLUME_MEDIA_JANELA = 20


class WinAgent:
    def __init__(self, ticker: str = "^BVSP", nome: str = "win_proxy_bvsp", n_lookback: int = N_LOOKBACK_PADRAO):
        self.ticker = ticker
        self.nome = nome
        self.n_lookback = n_lookback
        self._market_agent = MarketAgent(ticker, nome)

    def _detecta_breakout(self, df: pd.DataFrame) -> tuple[str, bool]:
        """Retorna (setup, volume_confirma).

        setup: "breakout_alta" | "breakout_baixa" | "nenhum"
        volume_confirma: True se o volume do dia atual for >= 1.2x a media
        movel de 20 dias de volume. Se nao houver dado de volume confiavel
        (comum em indices como ^BVSP via yfinance), o filtro de volume e
        tratado como NAO confirmado (conservador) e isso fica registrado no
        motivo do sinal.
        """
        if len(df) < self.n_lookback + 1:
            return "nenhum", False

        janela_anterior = df.iloc[-(self.n_lookback + 1):-1]
        close_atual = df["Close"].iloc[-1]
        high_max = janela_anterior["High"].max()
        low_min = janela_anterior["Low"].min()

        if close_atual > high_max:
            setup = "breakout_alta"
        elif close_atual < low_min:
            setup = "breakout_baixa"
        else:
            setup = "nenhum"

        volume_confirma = False
        if setup != "nenhum" and "Volume" in df.columns:
            media_volume = df["Volume"].rolling(VOLUME_MEDIA_JANELA).mean().iloc[-1]
            volume_atual = df["Volume"].iloc[-1]
            if media_volume and media_volume > 0:
                volume_confirma = bool(volume_atual >= FILTRO_VOLUME_MULTIPLICADOR * media_volume)

        return setup, volume_confirma

    def read(self, df: pd.DataFrame, contexto: ContextRead) -> WinSignal:
        setup, volume_confirma = self._detecta_breakout(df)

        if setup == "nenhum" or not volume_confirma:
            motivo = "sem rompimento valido" if setup == "nenhum" else (
                f"{setup} detectado mas sem confirmacao de volume "
                f"(>= {FILTRO_VOLUME_MULTIPLICADOR}x media de {VOLUME_MEDIA_JANELA}d)"
            )
            return WinSignal(setup="nenhum", direcao="nenhuma", confirma_contexto=False, confianca=0.0, motivo=motivo)

        direcao = "compra" if setup == "breakout_alta" else "venda"
        direcao_contexto_esperada = "compra" if contexto.risk_appetite == "risk-on" else (
            "venda" if contexto.risk_appetite == "risk-off" else None
        )

        confirma_contexto = direcao_contexto_esperada == direcao
        confianca_base = 0.6
        if confirma_contexto:
            confianca = min(confianca_base + 0.25 * contexto.confidence, 0.95)
            motivo = (
                f"{setup} com volume confirmado; direcao ({direcao}) alinhada ao "
                f"contexto global ({contexto.risk_appetite})"
            )
        else:
            confianca = max(confianca_base - 0.25, 0.2)
            motivo = (
                f"{setup} com volume confirmado; direcao ({direcao}) DIVERGE do "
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
