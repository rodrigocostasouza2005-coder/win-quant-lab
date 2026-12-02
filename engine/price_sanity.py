"""
Sanity check de preco para candles OHLC (missao 2026-11-30 -- gap real
encontrado em auditoria do feed intraday do WIN: nenhuma validacao
impedia um candle com preco <= 0 ou um salto implausivel de chegar ate
o motor de decisao/execucao do paper trading).

## Incidente real em producao (2026-12-01)

A validacao de salto (item 2 abaixo) originalmente verificava TODO o
historico retornado pela fonte (ex: os 60 dias completos de 5min do
modo intraday). Isso causou um incidente real: um unico candle antigo
(2026-10-26 10:45, salto de 15.8% entre barras genuinamente
consecutivas -- nao e gap de fim de semana/pregao, o delta de tempo
era de 5min normais) ficou dentro da janela de 60 dias e passou a
rejeitar TODO tick do motor de paper trading, continuamente, desde a
abertura do pregao de 2026-12-01 -- a posicao aberta ficou sem gestao
de stop por mais de 1 hora (nenhum RuntimeError e esperado interromper
a GESTAO de uma posicao ja aberta, so a captura de dado novo; mas como
a excecao e levantada na carga dos dados, ela aborta o tick inteiro
antes de chegar a gestao de posicao).

Correcao: a verificacao de salto agora so considera as ultimas
`janela_salto` barras (se fornecido) -- uma anomalia fora da janela
DECISIVA (a que realmente alimenta ATR/SMA/sinal) nao deve travar
decisoes de HOJE indefinidamente so porque ainda esta dentro do
periodo de cache historico. A verificacao de preco <= 0 (item 1)
continua global -- e barata e um preco <= 0 e sempre errado,
independente de distancia no tempo.

Duas validacoes, cada uma documentada separadamente porque sao
HEURISTICAS calibradas contra o dado real do laboratorio -- nao uma
verdade absoluta de mercado, podem precisar recalibracao:

1. Preco (Open/High/Low/Close) <= 0: usado SO para o WIN (nunca para os
   outros mercados de contexto do ContextAgent). Confirmado empiricamente
   que o Ibovespa (`^BVSP`, usado como proxy do WIN) nunca foi <= 0 em
   toda sua historia real cacheada neste projeto -- entao, para o WIN,
   preco <= 0 e sempre um sinal de dado corrompido, nunca um evento real
   de mercado. Isso NAO vale para todo instrumento: `CL=F` (petroleo,
   1 dos 5 mercados de contexto) foi a -37.63 em 2020-04-20, um evento
   REAL de mercado (contrato futuro expirando com oferta>demanda
   extrema) -- por isso esta validacao NUNCA deve ser aplicada aos
   outros mercados de contexto, so ao WIN.

2. Salto percentual |Close_t / Close_(t-1) - 1| acima de `limiar_salto_pct`:
   heuristico, calibrado por chamador (ver constantes em
   `engine/intraday_data_source.py` e `engine/data_source.py`) -- o
   limiar certo depende da granularidade (5min vs. diario) e da
   volatilidade historica real do instrumento. Pode precisar
   recalibracao se o comportamento real do mercado mudar.
"""

from __future__ import annotations

import pandas as pd


def validar_candles_ohlc(
    df: pd.DataFrame,
    *,
    limiar_salto_pct: float,
    contexto: str,
    janela_salto: int | None = None,
) -> None:
    """Levanta `RuntimeError` se `df` tiver qualquer candle com preco
    <= 0 (verificado em TODO o df) ou salto de `Close` acima de
    `limiar_salto_pct` entre barras consecutivas DENTRO das ultimas
    `janela_salto` barras (se `None`, verifica todo o df -- comportamento
    antigo, mantido como default por compatibilidade, mas NAO usado
    pelos chamadores de producao apos o incidente de 2026-12-01, ver
    docstring do modulo). Nao modifica `df`; `contexto` e so para a
    mensagem de erro (ex: "intraday win (^BVSP)")."""
    if df.empty:
        return

    colunas_preco = [c for c in ("Open", "High", "Low", "Close") if c in df.columns]
    if colunas_preco:
        nao_positivos = (df[colunas_preco] <= 0).any(axis=1)
        if nao_positivos.any():
            idx_exemplo = df.index[nao_positivos][0]
            raise RuntimeError(
                f"{contexto}: candle com preco <= 0 detectado em {idx_exemplo} -- "
                "dado rejeitado (sanity check de preco, ver engine/price_sanity.py)."
            )

    if "Close" in df.columns and len(df) > 1:
        df_para_salto = df if janela_salto is None else df.tail(janela_salto)
        if len(df_para_salto) > 1:
            saltos = df_para_salto["Close"].pct_change().abs()
            saltos_invalidos = saltos[saltos > limiar_salto_pct]
            if not saltos_invalidos.empty:
                idx_exemplo = saltos_invalidos.index[0]
                pct_exemplo = saltos_invalidos.iloc[0]
                raise RuntimeError(
                    f"{contexto}: salto implausivel de preco ({pct_exemplo:.1%}) detectado em "
                    f"{idx_exemplo} (limiar={limiar_salto_pct:.0%}, janela_salto={janela_salto}) -- "
                    "dado rejeitado (sanity check de preco, heuristico -- ver engine/price_sanity.py)."
                )


def normalizar_ordem_e_duplicatas(df: pd.DataFrame, *, contexto: str) -> pd.DataFrame:
    """Garante ordenacao temporal ascendente e remove candles com
    timestamp duplicado (missao 2026-12-02 -- gap de validacao
    encontrado na auditoria de fechamento do incidente de sanity-check:
    `validar_candles_ohlc` usa `df.tail(janela_salto)`, que SO funciona
    corretamente se o df ja estiver ordenado por tempo crescente; o
    codigo dependia implicitamente da ordem que o yfinance entrega, sem
    nenhuma garantia defensiva propria).

    Em caso de timestamp duplicado, mantem a ULTIMA ocorrencia (dado
    mais recentemente retornado pela mesma chamada de rede, por
    convencao -- nunca a primeira, que pode ser um valor provisorio).
    Nao apaga nem reescreve historico real -- so resolve duplicidade de
    INDICE dentro do MESMO df retornado por uma unica chamada, nunca
    entre dois downloads diferentes. `contexto` nao e usado hoje (sem
    log/excecao aqui, operacao silenciosa e idempotente), mas mantido
    por simetria com `validar_candles_ohlc` para facilitar instrumentacao
    futura sem mudar a assinatura."""
    se_duplicado = df.index.duplicated(keep="last")
    if se_duplicado.any():
        df = df[~se_duplicado]
    if not df.index.is_monotonic_increasing:
        df = df.sort_index()
    return df
