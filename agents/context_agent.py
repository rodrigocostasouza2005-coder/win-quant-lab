"""
Agente de Contexto/Correlacao: consolida as 5 leituras independentes dos
mercados globais (S&P 500, Nasdaq, Bitcoin, Ouro, Petroleo) em um unico
cenario de apetite a risco.

Regra de ouro do projeto: este agente produz CONTEXTO/FILTRO, nao um
gatilho. O agente WIN (agents/win_agent.py) recebe o ContextRead e decide se
confirma ou diverge -- a decisao final e sempre do WIN+Risco+Comite.
"""

from __future__ import annotations

from agents.base import ContextRead, MarketRead

# Pares historicamente correlacionados -- quando discordam de direcao,
# registramos como divergencia explicita no ContextRead.
PARES_CORRELACIONADOS = [
    ("sp500", "nasdaq"),
]


def _pontua_mercado(leitura: MarketRead) -> int:
    """+1 risk-on, -1 risk-off, 0 neutro -- hipotese simples da V1:
    alta + vol baixa/normal = risk-on; baixa + vol alta = risk-off."""
    if leitura.trend == "alta" and leitura.vol_regime in ("baixa", "normal"):
        return 1
    if leitura.trend == "baixa" and leitura.vol_regime == "alta":
        return -1
    return 0


class ContextAgent:
    def consolidate(self, leituras: dict[str, MarketRead]) -> ContextRead:
        if not leituras:
            raise ValueError("ContextAgent precisa de ao menos uma MarketRead")

        pontos = {nome: _pontua_mercado(leitura) for nome, leitura in leituras.items()}
        n_risk_on = sum(1 for p in pontos.values() if p == 1)
        n_risk_off = sum(1 for p in pontos.values() if p == -1)
        n_total = len(pontos)

        if n_risk_on > n_risk_off and n_risk_on >= n_total / 2:
            risk_appetite = "risk-on"
            maioria = n_risk_on
        elif n_risk_off > n_risk_on and n_risk_off >= n_total / 2:
            risk_appetite = "risk-off"
            maioria = n_risk_off
        else:
            risk_appetite = "neutro"
            maioria = max(n_total - n_risk_on - n_risk_off, 1)

        confidence = maioria / n_total

        divergences: list[str] = []
        for a, b in PARES_CORRELACIONADOS:
            if a in leituras and b in leituras:
                if leituras[a].trend != leituras[b].trend and "neutro" not in (
                    leituras[a].trend,
                    leituras[b].trend,
                ):
                    divergences.append(
                        f"{a} ({leituras[a].trend}) e {b} ({leituras[b].trend}) "
                        "historicamente correlacionados, mas divergem de direcao agora."
                    )

        detalhes = [leitura.resumo() for leitura in leituras.values()]

        return ContextRead(
            risk_appetite=risk_appetite,
            confidence=round(confidence, 2),
            divergences=divergences,
            detalhes=detalhes,
        )
