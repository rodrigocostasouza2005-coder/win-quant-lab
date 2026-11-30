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
    da Fase 4 -- ver `research/001-breakout-false-breakout/hypothesis.md`.

    `exigir_volume` (adicionado na missao Paper Trading Intraday,
    2026-11-30): default `True` preserva EXATAMENTE o comportamento
    anterior (regressao provada em `tests/test_strategy.py`). Motivo da
    excecao: volume intraday do WIN (proxy ^BVSP via yfinance) e SEMPRE
    ZERO (achado empirico, ver
    `docs/auditoria_paper_trading_intraday_2026-11-30.md` secao 2.2) --
    com `exigir_volume=True` em modo intraday, a estrategia nunca
    confirmaria nenhum sinal. `exigir_volume=False` pula o filtro de
    volume por completo (nao finge que ha volume, so remove o gate) --
    usado explicitamente pelo motor de paper trading intraday, nunca no
    backtest/modo sombra diario."""

    def __init__(
        self,
        n_lookback: int = 20,
        filtro_volume_multiplicador: float = 1.2,
        volume_media_janela: int = 20,
        exigir_volume: bool = True,
    ):
        self.n_lookback = n_lookback
        self.filtro_volume_multiplicador = filtro_volume_multiplicador
        self.volume_media_janela = volume_media_janela
        self.exigir_volume = exigir_volume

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

        direcao = "compra" if setup == "breakout_alta" else "venda"

        if not self.exigir_volume:
            return ResultadoDeteccao(
                setup,
                direcao,
                True,
                f"{setup} (filtro de volume DESATIVADO -- dado de volume indisponivel/nao confiavel neste modo)",
            )

        volume_confirma = False
        if "Volume" in df.columns:
            media_volume = df["Volume"].rolling(self.volume_media_janela).mean().iloc[-1]
            volume_atual = df["Volume"].iloc[-1]
            if media_volume and media_volume > 0:
                volume_confirma = bool(volume_atual >= self.filtro_volume_multiplicador * media_volume)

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


class EstrategiaTrendFollowingMediasMoveis:
    """Cruzamento de medias moveis (SMA curta x SMA longa, "golden/death
    cross" classico) -- terceira familia (Fase 4b/5-prep), sugerida pelo
    `agents/research_agent.py` apos breakout (continuacao de curto prazo)
    e mean reversion (reversao, REJECTED). Aposta em TENDENCIA DE MEDIO
    PRAZO, nao em 1 evento de rompimento/desvio isolado. Ver
    `research/003-trend-following-medias-moveis/hypothesis.md`.

    Evento de entrada (discreto, nao um estado continuo): SMA curta cruza
    ACIMA da SMA longa hoje (e estava abaixo ontem) = "golden cross" ->
    compra; cruza ABAIXO = "death cross" -> venda. Confirmacao: a SMA
    longa precisa estar com INCLINACAO na mesma direcao do cruzamento
    (ela mesma subindo nos ultimos `janela_inclinacao` dias para golden
    cross, caindo para death cross) -- filtra cruzamentos que acontecem
    num contexto de media longa ainda lateral/sem tendencia clara."""

    def __init__(self, sma_curta: int = 10, sma_longa: int = 50, janela_inclinacao: int = 10):
        if sma_curta >= sma_longa:
            raise ValueError("sma_curta deve ser menor que sma_longa")
        self.sma_curta = sma_curta
        self.sma_longa = sma_longa
        self.janela_inclinacao = janela_inclinacao

    def detectar(self, df: pd.DataFrame) -> ResultadoDeteccao:
        minimo_necessario = self.sma_longa + self.janela_inclinacao + 1
        if len(df) < minimo_necessario:
            return ResultadoDeteccao("nenhum", "nenhuma", False, "historico insuficiente para as medias moveis")

        close = df["Close"]
        sma_c = close.rolling(self.sma_curta).mean()
        sma_l = close.rolling(self.sma_longa).mean()

        sma_c_hoje, sma_c_ontem = sma_c.iloc[-1], sma_c.iloc[-2]
        sma_l_hoje, sma_l_ontem = sma_l.iloc[-1], sma_l.iloc[-2]
        sma_l_passado = sma_l.iloc[-1 - self.janela_inclinacao]

        if any(pd.isna(v) for v in (sma_c_hoje, sma_c_ontem, sma_l_hoje, sma_l_ontem, sma_l_passado)):
            return ResultadoDeteccao("nenhum", "nenhuma", False, "media movel ainda nao disponivel (NaN)")

        cruzou_para_cima = sma_c_ontem <= sma_l_ontem and sma_c_hoje > sma_l_hoje
        cruzou_para_baixo = sma_c_ontem >= sma_l_ontem and sma_c_hoje < sma_l_hoje

        if cruzou_para_cima:
            setup = "golden_cross"
        elif cruzou_para_baixo:
            setup = "death_cross"
        else:
            return ResultadoDeteccao("nenhum", "nenhuma", False, "sem cruzamento de medias moveis hoje")

        inclinacao_longa_positiva = sma_l_hoje > sma_l_passado
        direcao = "compra" if setup == "golden_cross" else "venda"
        confirma_inclinacao = inclinacao_longa_positiva if setup == "golden_cross" else not inclinacao_longa_positiva

        if not confirma_inclinacao:
            return ResultadoDeteccao(
                setup,
                "nenhuma",
                False,
                f"{setup} detectado mas SMA{self.sma_longa} sem inclinacao na mesma direcao "
                f"(ultimos {self.janela_inclinacao}d) -- possivel tendencia fraca/lateral, sinal descartado",
            )

        return ResultadoDeteccao(
            setup,
            direcao,
            True,
            f"{setup} (SMA{self.sma_curta} x SMA{self.sma_longa}) com SMA{self.sma_longa} "
            f"inclinada na mesma direcao nos ultimos {self.janela_inclinacao}d",
        )


class EstrategiaVolatilityExpansion:
    """Expansao apos contracao de volatilidade ("squeeze") -- quarta
    familia (Fase 4c, sugerida pelo `agents/research_agent.py` apos
    breakout/VALIDATION, mean reversion/REJECTED, trend following/RESEARCH).
    Aposta em "momentum ignition": um dia de retorno MUITO maior que o
    usual, acontecendo logo depois de um periodo de volatilidade
    anormalmente BAIXA, tende a continuar na direcao do movimento (a
    contracao "acumulou energia" que a expansao libera). Ver
    `research/004-volatility-expansion-contraction/hypothesis.md`.

    Difere do breakout (que usa nivel de PRECO, maxima/minima) e da
    mean reversion (que usa DISTANCIA da media) -- aqui o sinal e sobre
    o REGIME DE VOLATILIDADE em si: squeeze (percentil baixo de vol
    recente) seguido de 1 dia de retorno anormalmente grande.
    """

    def __init__(
        self,
        janela_vol: int = 20,
        janela_percentil: int = 100,
        percentil_squeeze_maximo: float = 0.20,
        multiplicador_expansao: float = 2.0,
    ):
        self.janela_vol = janela_vol
        self.janela_percentil = janela_percentil
        self.percentil_squeeze_maximo = percentil_squeeze_maximo
        self.multiplicador_expansao = multiplicador_expansao

    def detectar(self, df: pd.DataFrame) -> ResultadoDeteccao:
        minimo_necessario = self.janela_percentil + self.janela_vol + 2
        if len(df) < minimo_necessario:
            return ResultadoDeteccao("nenhum", "nenhuma", False, "historico insuficiente para vol/percentil")

        retornos = df["Close"].pct_change()
        vol_rolling = retornos.rolling(self.janela_vol).std()

        vol_ontem = vol_rolling.iloc[-2]
        retorno_hoje = retornos.iloc[-1]

        if pd.isna(vol_ontem) or vol_ontem == 0 or pd.isna(retorno_hoje):
            return ResultadoDeteccao("nenhum", "nenhuma", False, "vol ou retorno indisponivel (NaN/zero)")

        janela_historica_vol = vol_rolling.iloc[-(self.janela_percentil + 1) : -1].dropna()
        if len(janela_historica_vol) < self.janela_percentil // 2:
            return ResultadoDeteccao("nenhum", "nenhuma", False, "historico de vol insuficiente para percentil")

        percentil_ontem = float((janela_historica_vol <= vol_ontem).mean())
        squeeze_confirmado = percentil_ontem <= self.percentil_squeeze_maximo

        if not squeeze_confirmado:
            return ResultadoDeteccao(
                "nenhum", "nenhuma", False,
                f"sem squeeze -- vol de ontem no percentil {percentil_ontem:.0%} "
                f"(precisa <= {self.percentil_squeeze_maximo:.0%})",
            )

        expansao = abs(retorno_hoje) >= self.multiplicador_expansao * vol_ontem
        if not expansao:
            return ResultadoDeteccao(
                "nenhum", "nenhuma", False,
                f"squeeze confirmado (percentil {percentil_ontem:.0%}) mas sem expansao hoje "
                f"(retorno {retorno_hoje:+.2%} < {self.multiplicador_expansao}x vol de ontem)",
            )

        setup = "expansao_alta" if retorno_hoje > 0 else "expansao_baixa"
        direcao = "compra" if setup == "expansao_alta" else "venda"
        return ResultadoDeteccao(
            setup,
            direcao,
            True,
            f"{setup}: squeeze confirmado (vol de ontem no percentil {percentil_ontem:.0%} dos "
            f"ultimos {self.janela_percentil}d) seguido de retorno de {retorno_hoje:+.2%} hoje "
            f"(>= {self.multiplicador_expansao}x a vol contraida)",
        )


class EstrategiaMomentumAbsoluto:
    """Momentum absoluto de serie temporal (fator classico, Jegadeesh/Titman)
    -- quinta familia (Fase 4d, sugerida pelo `agents/research_agent.py`
    apos expansao de volatilidade/REJECTED esgotar as candidatas de
    prioridade mais alta). Ver
    `research/005-momentum-absoluto/hypothesis.md`.

    Difere do trend following (Fase 4b, cruzamento de SMA curta x longa,
    reage a mudanca RECENTE de inclinacao) por usar 1 UNICO lookback bem
    mais longo (padrao 252 barras, ~1 ano) de retorno acumulado, com um
    LIMIAR de magnitude (nao so o sinal do retorno) -- aposta em
    tendencia de prazo MUITO mais longo que qualquer outra familia
    tentada ate aqui.

    Decisao de design: o evento de entrada e a TRAVESSIA do limiar (o
    retorno acumulado passa de dentro da faixa neutra para fora dela),
    nao "todo dia em que o retorno acumulado esta acima do limiar" --
    isso mantem o sinal um EVENTO discreto (1 entrada por travessia),
    igual as outras 4 familias, em vez de um estado continuo que
    reabriria posicao repetidamente enquanto o regime persistir (efeito
    colateral do motor sempre poder reabrir no dia seguinte ao
    fechamento por tempo maximo)."""

    def __init__(self, janela: int = 252, limiar: float = 0.10):
        self.janela = janela
        self.limiar = limiar

    def detectar(self, df: pd.DataFrame) -> ResultadoDeteccao:
        minimo_necessario = self.janela + 2
        if len(df) < minimo_necessario:
            return ResultadoDeteccao("nenhum", "nenhuma", False, "historico insuficiente para o lookback de momentum")

        close = df["Close"]
        retorno_acumulado = close.pct_change(self.janela)

        hoje = retorno_acumulado.iloc[-1]
        ontem = retorno_acumulado.iloc[-2]

        if pd.isna(hoje) or pd.isna(ontem):
            return ResultadoDeteccao("nenhum", "nenhuma", False, "retorno acumulado indisponivel (NaN)")

        cruzou_para_cima = ontem <= self.limiar and hoje > self.limiar
        cruzou_para_baixo = ontem >= -self.limiar and hoje < -self.limiar

        if cruzou_para_cima:
            return ResultadoDeteccao(
                "momentum_alto",
                "compra",
                True,
                f"retorno acumulado de {self.janela}d cruzou para cima de {self.limiar:+.0%} (hoje {hoje:+.2%})",
            )
        if cruzou_para_baixo:
            return ResultadoDeteccao(
                "momentum_baixo",
                "venda",
                True,
                f"retorno acumulado de {self.janela}d cruzou para baixo de {-self.limiar:+.0%} (hoje {hoje:+.2%})",
            )
        return ResultadoDeteccao(
            "nenhum", "nenhuma", False,
            f"retorno acumulado de {self.janela}d ({hoje:+.2%}) nao cruzou o limiar de {self.limiar:+.0%}",
        )
