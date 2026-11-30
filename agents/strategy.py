"""
Camada de "familia de estrategia" (Fase 4 do roadmap,
`docs/roadmap_autonomia_2026-11-29.md`, item 3c: "Nenhuma camada de
familias de estrategia... nao ha abstracao de Strategy").

Antes desta fase, a deteccao de setup (breakout/false breakout) estava
HARDCODED dentro de `agents/win_agent.py::WinAgent._detecta_breakout` --
nao havia como plugar uma segunda hipotese sem duplicar o resto do
`WinAgent` (integracao com `ContextRead`, logica de confianca por
alinhamento/divergencia de contexto, etc. -- tudo isso e GENERICO, nao
especifico do breakout).

Esta camada separa as duas coisas:
- `EstrategiaSinal` (Protocol): so detecta setup/direcao/confirmacao a
  partir do historico do ativo -- NAO sabe nada sobre contexto global,
  confianca ponderada, nem produz `WinSignal` (isso continua sendo
  responsabilidade do `WinAgent`, que agora delega so a deteccao bruta).
- `ResultadoDeteccao`: contrato de saida comum a qualquer estrategia.
- `EstrategiaBreakoutFalseBreakout`: a MESMA logica que existia em
  `WinAgent._detecta_breakout` antes desta fase, movida 1:1 (comportamento
  byte-a-byte identico -- ver `tests/test_strategy.py` para a prova de
  regressao).
- `EstrategiaMeanReversion`: segunda familia de hipotese, nova nesta fase
  (ver `research/002-mean-reversion-zscore/hypothesis.md` para o racional
  completo).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import pandas as pd


@dataclass
class ResultadoDeteccao:
    """Contrato de saida comum a qualquer `EstrategiaSinal`."""

    setup: str  # ex: "breakout_alta" | "reversao_baixa" | "nenhum"
    direcao: str  # "compra" | "venda" | "nenhuma"
    confirmado: bool  # True se o filtro proprio da estrategia confirma o setup
    motivo: str = ""


@runtime_checkable
class EstrategiaSinal(Protocol):
    """Contrato estrutural (mesma convencao de `engine/data_source.py::MarketDataInterface`
    -- `Protocol`, sem heranca obrigatoria, consistente com o estilo de
    dataclasses puras ja usado no projeto)."""

    def detectar(self, df: pd.DataFrame) -> ResultadoDeteccao: ...


class EstrategiaBreakoutFalseBreakout:
    """Rompimento da maxima/minima das ultimas N barras, confirmado por
    volume relativo. Logica IDENTICA a `WinAgent._detecta_breakout` antes
    da Fase 4 -- ver `research/001-breakout-false-breakout/hypothesis.md`."""

    def __init__(self, n_lookback: int = 20, filtro_volume_multiplicador: float = 1.2, volume_media_janela: int = 20):
        self.n_lookback = n_lookback
        self.filtro_volume_multiplicador = filtro_volume_multiplicador
        self.volume_media_janela = volume_media_janela

    def detectar(self, df: pd.DataFrame) -> ResultadoDeteccao:
        if len(df) < self.n_lookback + 1:
            return ResultadoDeteccao("nenhum", "nenhuma", False, "historico insuficiente para o lookback")

        janela_anterior = df.iloc[-(self.n_lookback + 1) : -1]
        close_atual = df["Close"].iloc[-1]
        high_max = janela_anterior["High"].max()
        low_min = janela_anterior["Low"].min()

        if close_atual > high_max:
            setup = "breakout_alta"
        elif close_atual < low_min:
            setup = "breakout_baixa"
        else:
            setup = "nenhum"

        if setup == "nenhum":
            return ResultadoDeteccao("nenhum", "nenhuma", False, "sem rompimento valido")

        volume_confirma = False
        if "Volume" in df.columns:
            media_volume = df["Volume"].rolling(self.volume_media_janela).mean().iloc[-1]
            volume_atual = df["Volume"].iloc[-1]
            if media_volume and media_volume > 0:
                volume_confirma = bool(volume_atual >= self.filtro_volume_multiplicador * media_volume)

        direcao = "compra" if setup == "breakout_alta" else "venda"
        if not volume_confirma:
            return ResultadoDeteccao(
                setup,
                "nenhuma",
                False,
                f"{setup} detectado mas sem confirmacao de volume "
                f"(>= {self.filtro_volume_multiplicador}x media de {self.volume_media_janela}d)",
            )
        return ResultadoDeteccao(
            setup,
            direcao,
            True,
            f"{setup} com volume confirmado (>= {self.filtro_volume_multiplicador}x media de {self.volume_media_janela}d)",
        )


class EstrategiaMeanReversion:
    """Reversao a media via z-score: quando o preco se desvia MUITO da
    media movel (|z| >= Z_LIMIAR desvios-padrao), aposta na reversao PARA
    a media, na direcao OPOSTA ao desvio -- a familia conceitualmente
    oposta ao breakout (que aposta em CONTINUACAO).

    Confirmacao: volume NAO elevado (abaixo do multiplicador) -- hipotese
    de que um desvio extremo SEM volume de conviccao e mais provavel de
    ser ruido que reverte, enquanto um desvio extremo COM volume alto
    pode ser o INICIO de uma mudanca de regime real (que nao deveria ser
    operado contra). Ver
    `research/002-mean-reversion-zscore/hypothesis.md` para o racional
    completo e H1/H2.
    """

    def __init__(
        self,
        janela: int = 20,
        z_limiar: float = 2.0,
        filtro_volume_multiplicador_maximo: float = 1.2,
        volume_media_janela: int = 20,
    ):
        self.janela = janela
        self.z_limiar = z_limiar
        self.filtro_volume_multiplicador_maximo = filtro_volume_multiplicador_maximo
        self.volume_media_janela = volume_media_janela

    def detectar(self, df: pd.DataFrame) -> ResultadoDeteccao:
        minimo_necessario = max(self.janela, self.volume_media_janela) + 1
        if len(df) < minimo_necessario:
            return ResultadoDeteccao("nenhum", "nenhuma", False, "historico insuficiente para a janela")

        close = df["Close"]
        media_movel = close.rolling(self.janela).mean().iloc[-1]
        desvio_padrao = close.rolling(self.janela).std().iloc[-1]
        close_atual = close.iloc[-1]

        if not desvio_padrao or desvio_padrao == 0 or pd.isna(desvio_padrao) or pd.isna(media_movel):
            return ResultadoDeteccao("nenhum", "nenhuma", False, "desvio padrao insuficiente/zero para z-score")

        z = (close_atual - media_movel) / desvio_padrao

        if z <= -self.z_limiar:
            setup = "reversao_alta"  # sobrevendido -- aposta em alta de volta a media
        elif z >= self.z_limiar:
            setup = "reversao_baixa"  # sobrecomprado -- aposta em baixa de volta a media
        else:
            setup = "nenhum"

        if setup == "nenhum":
            return ResultadoDeteccao("nenhum", "nenhuma", False, f"z-score {z:.2f} dentro da faixa normal (|z|<{self.z_limiar})")

        volume_nao_elevado = True
        if "Volume" in df.columns:
            media_volume = df["Volume"].rolling(self.volume_media_janela).mean().iloc[-1]
            volume_atual = df["Volume"].iloc[-1]
            if media_volume and media_volume > 0:
                volume_nao_elevado = bool(volume_atual < self.filtro_volume_multiplicador_maximo * media_volume)

        direcao = "compra" if setup == "reversao_alta" else "venda"
        if not volume_nao_elevado:
            return ResultadoDeteccao(
                setup,
                "nenhuma",
                False,
                f"{setup} (z={z:.2f}) detectado mas volume ELEVADO (>= {self.filtro_volume_multiplicador_maximo}x "
                "media) -- pode ser mudanca de regime real, nao ruido -- sinal descartado",
            )
        return ResultadoDeteccao(
            setup,
            direcao,
            True,
            f"{setup} (z={z:.2f}) com volume nao elevado (< {self.filtro_volume_multiplicador_maximo}x media) -- "
            "confirma hipotese de reversao",
        )
