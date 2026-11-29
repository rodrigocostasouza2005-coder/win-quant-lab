"""
Agente de Risco: regras simples e explicitas de gestao de capital
fictício. Nao analisa mercado -- so recebe o WinSignal e o estado de risco
corrente (perdas consecutivas, perda acumulada no dia) e decide se aprova,
veta ou ajusta o tamanho da operacao.

Parametros desta V1 (documentados, ajustaveis):
- risco fixo por operacao: 1% do capital fictício
- limite de perda diaria: 3% do capital fictício (bloqueia novas entradas
  no mesmo "dia" se atingido)
- circuit breaker: 3 perdas consecutivas bloqueiam novas entradas até o
  proximo "dia" (no backtest diario, "dia" = proxima barra)
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.base import RiskDecision, WinSignal

RISCO_POR_OPERACAO = 0.01  # 1% do capital
LIMITE_PERDA_DIARIA = 0.03  # 3% do capital
LIMITE_PERDAS_CONSECUTIVAS = 3


@dataclass
class EstadoRisco:
    """Estado mutavel de risco, mantido pelo chamador (ex: engine/backtest.py)
    entre uma chamada e outra do RiskAgent."""

    perdas_consecutivas: int = 0
    perda_do_dia: float = 0.0  # fracao do capital perdida no "dia" (>=0)
    bloqueado_no_dia: bool = False

    def registrar_resultado(self, resultado_fracao_capital: float) -> None:
        """Chamar apos fechar um trade fictício. resultado_fracao_capital
        negativo = perda, positivo = ganho (fracao do capital inicial)."""
        if resultado_fracao_capital < 0:
            self.perdas_consecutivas += 1
            self.perda_do_dia += -resultado_fracao_capital
        else:
            self.perdas_consecutivas = 0

    def novo_dia(self) -> None:
        self.perda_do_dia = 0.0
        self.bloqueado_no_dia = False


class RiskAgent:
    def __init__(
        self,
        risco_por_operacao: float = RISCO_POR_OPERACAO,
        limite_perda_diaria: float = LIMITE_PERDA_DIARIA,
        limite_perdas_consecutivas: int = LIMITE_PERDAS_CONSECUTIVAS,
    ):
        self.risco_por_operacao = risco_por_operacao
        self.limite_perda_diaria = limite_perda_diaria
        self.limite_perdas_consecutivas = limite_perdas_consecutivas

    def decide(self, sinal: WinSignal, estado: EstadoRisco) -> RiskDecision:
        if sinal.direcao == "nenhuma" or sinal.setup == "nenhum":
            return RiskDecision(aprovado=False, tamanho=0.0, motivo="sem sinal do agente WIN")

        if estado.perdas_consecutivas >= self.limite_perdas_consecutivas:
            return RiskDecision(
                aprovado=False,
                tamanho=0.0,
                motivo=(
                    f"circuit breaker: {estado.perdas_consecutivas} perdas consecutivas "
                    f">= limite ({self.limite_perdas_consecutivas}); bloqueado até o proximo dia"
                ),
            )

        if estado.perda_do_dia >= self.limite_perda_diaria:
            return RiskDecision(
                aprovado=False,
                tamanho=0.0,
                motivo=(
                    f"limite de perda diaria atingido ({estado.perda_do_dia:.2%} >= "
                    f"{self.limite_perda_diaria:.2%}); bloqueado até o proximo dia"
                ),
            )

        if sinal.confianca < 0.3:
            return RiskDecision(
                aprovado=False,
                tamanho=0.0,
                motivo=f"confianca do sinal muito baixa ({sinal.confianca:.2f} < 0.30)",
            )

        return RiskDecision(
            aprovado=True,
            tamanho=self.risco_por_operacao,
            motivo=f"aprovado, risco fixo de {self.risco_por_operacao:.1%} do capital",
        )
