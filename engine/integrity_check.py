"""
Auditoria continua de integridade dos trades registrados (Fase 8 da
missao autonoma 2026-11-30: "erros de calculo de retorno... erros de
P&L... stops incorretos... custos omitidos... slippage irreal").

Modulo SOMENTE LEITURA -- nunca corrige nada automaticamente, nunca
altera `trades.jsonl`/`paper_trading_trades.jsonl`. So reporta
discrepancias para decisao humana (consistente com "nunca altere os
criterios de avaliacao para fazer uma estrategia parecer melhor" --
corrigir dado historico silenciosamente teria o mesmo problema).

Reaproveita `engine.execution.simular_fechamento` -- a MESMA funcao que
gerou o resultado originalmente (no backtest ou no paper trading) --
para RECALCULAR cada trade de forma independente e comparar com o
valor gravado. Qualquer discrepancia alem de uma tolerancia de
arredondamento de ponto flutuante indica um bug real (gravacao
incorreta, campo trocado, calculo divergente entre codigo e dado
historico apos alguma mudanca)."""

from __future__ import annotations

from dataclasses import dataclass, field

from engine.execution import simular_fechamento

TOLERANCIA_PADRAO = 1e-6


@dataclass
class DiscrepanciaTrade:
    indice: int
    trade_id: str | None
    campo: str
    valor_gravado: float
    valor_recalculado: float
    diferenca: float


@dataclass
class RelatorioIntegridade:
    n_trades_verificados: int
    n_discrepancias: int
    discrepancias: list[DiscrepanciaTrade] = field(default_factory=list)

    @property
    def integro(self) -> bool:
        return self.n_discrepancias == 0


def _direcao_para_num(direcao) -> int | None:
    if direcao in (1, -1):
        return direcao
    if direcao == "compra":
        return 1
    if direcao == "venda":
        return -1
    return None


def verificar_integridade_trades(
    trades: list[dict],
    tolerancia: float = TOLERANCIA_PADRAO,
    custo_pontos_padrao: float | None = None,
    slippage_pontos_padrao: float | None = None,
) -> RelatorioIntegridade:
    """Recalcula `resultado_capital` de cada trade a partir dos campos
    brutos (preco_entrada, preco_saida, direcao, custos, slippage,
    capital_apos/tamanho) via `simular_fechamento` -- a MESMA funcao
    que produziu o numero originalmente -- e compara com o valor
    gravado. So sinaliza trades com os campos minimos necessarios;
    trades incompletos (ex: faltando `tamanho_fracao_capital`) sao
    PULADOS, nao tratados como discrepancia -- impossivel recalcular
    sem o dado, isso nao e a mesma coisa que "esta errado".

    `custo_pontos_padrao`/`slippage_pontos_padrao`: IMPORTANTE -- o
    formato de trade de `engine/paper_trading_engine.py` grava
    `custos`/`slippage_pontos` POR TRADE, mas o formato de
    `engine/backtest.py` (`trades_df`) NAO tem essas colunas (usa as
    constantes de modulo `CUSTO_FIXO_PONTOS`/`SLIPPAGE_PONTOS`, fixas
    para toda a sessao). Sem esses parametros, um trade do backtest
    sem o campo `custos` seria recalculado com custo=0 -- uma
    DISCREPANCIA FALSA (o original usou custo>0). Quando informados,
    servem de fallback APENAS para trades que nao tem o campo
    proprio -- nunca sobrescrevem um valor ja gravado no trade."""
    discrepancias: list[DiscrepanciaTrade] = []
    n_verificados = 0

    for i, trade in enumerate(trades):
        campos_obrigatorios = ("preco_entrada", "preco_saida", "direcao", "resultado_capital")
        if any(trade.get(c) is None for c in campos_obrigatorios):
            continue

        direcao_num = _direcao_para_num(trade["direcao"])
        if direcao_num is None:
            continue

        tamanho_fracao = trade.get("tamanho_fracao_capital")
        capital_referencia = trade.get("capital_apos")
        if tamanho_fracao is None or capital_referencia is None:
            continue
        # capital ANTES do fechamento -- reconstruido a partir do capital
        # DEPOIS (capital_apos) e do proprio resultado (resultado_capital),
        # unica forma de obter o capital de referencia original sem
        # persistir um campo novo em trades ja gravados.
        capital_antes = capital_referencia - trade["resultado_capital"]
        if capital_antes <= 0:
            continue

        custo = trade["custos"] if trade.get("custos") is not None else custo_pontos_padrao
        slippage = trade["slippage_pontos"] if trade.get("slippage_pontos") is not None else slippage_pontos_padrao
        if custo is None or slippage is None:
            # Nem o trade tem o campo, nem o chamador informou um
            # padrao -- impossivel recalcular com confianca, PULA (nao
            # assume 0, que geraria falso positivo).
            continue

        recalculado = simular_fechamento(
            preco_entrada=trade["preco_entrada"],
            preco_saida=trade["preco_saida"],
            direcao=direcao_num,
            custo_pontos=custo,
            slippage_pontos=slippage,
            capital=capital_antes,
            tamanho_fracao=tamanho_fracao,
        )
        n_verificados += 1

        diferenca = abs(recalculado["resultado_capital"] - trade["resultado_capital"])
        if diferenca > tolerancia:
            discrepancias.append(
                DiscrepanciaTrade(
                    indice=i,
                    trade_id=trade.get("trade_id"),
                    campo="resultado_capital",
                    valor_gravado=float(trade["resultado_capital"]),
                    valor_recalculado=float(recalculado["resultado_capital"]),
                    diferenca=float(diferenca),
                )
            )

    return RelatorioIntegridade(
        n_trades_verificados=n_verificados,
        n_discrepancias=len(discrepancias),
        discrepancias=discrepancias,
    )
