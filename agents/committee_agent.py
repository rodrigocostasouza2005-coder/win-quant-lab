"""
Agente Comite: consolida WinSignal + RiskDecision + ContextRead em uma
CommitteeDecision final, com justificativa completa e rastreavel.

Regra inegociavel: se RiskDecision.aprovado == False, a acao final e
SEMPRE "nenhuma", independente do que o WIN sinalizou. O Comite nao tem
poder de "contornar" um veto de risco.
"""

from __future__ import annotations

from datetime import date

from agents.base import CommitteeDecision, ContextRead, RiskDecision, WinSignal


class CommitteeAgent:
    def decide(
        self,
        data_ref: str | date,
        contexto: ContextRead,
        sinal: WinSignal,
        risco: RiskDecision,
    ) -> CommitteeDecision:
        data_str = data_ref.isoformat() if isinstance(data_ref, date) else str(data_ref)

        justificativa: list[str] = []

        n_divergencias = len(contexto.divergences)
        justificativa.append(
            f"Contexto: {contexto.risk_appetite} com confianca {contexto.confidence:.2f}"
            + (f"; {n_divergencias} divergencia(s) entre mercados correlacionados" if n_divergencias else "")
        )
        for div in contexto.divergences:
            justificativa.append(f"Contexto (divergencia): {div}")

        if sinal.setup == "nenhum":
            justificativa.append("WIN: nenhum setup de breakout detectado hoje")
        else:
            confirma = "confirma" if sinal.confirma_contexto else "diverge de"
            justificativa.append(
                f"WIN: {sinal.setup} ({sinal.direcao}) detectado, {confirma} o contexto global "
                f"(confianca do sinal={sinal.confianca:.2f}). {sinal.motivo}"
            )

        if risco.aprovado:
            justificativa.append(f"Risco: aprovado, tamanho {risco.tamanho:.1%} do capital. {risco.motivo}")
        else:
            justificativa.append(f"Risco: VETADO -- {risco.motivo}")

        if not risco.aprovado or sinal.direcao == "nenhuma":
            acao = "nenhuma"
            direcao = "nenhuma"
            confianca_final = 0.0
            justificativa.append("Comite: acao final = nenhuma (sem sinal valido ou vetado pelo risco)")
        else:
            acao = "comprar" if sinal.direcao == "compra" else "vender"
            direcao = sinal.direcao
            # confianca final pondera confianca do sinal WIN pela confianca do contexto
            confianca_final = round(sinal.confianca * (0.5 + 0.5 * contexto.confidence), 2)
            justificativa.append(
                f"Comite: acao final = {acao} ({direcao}), confianca consolidada {confianca_final:.2f}"
            )

        return CommitteeDecision(
            data=data_str,
            acao=acao,
            direcao=direcao,
            confianca=confianca_final,
            justificativa=justificativa,
        )
