"""
Dataclasses puras que definem os "contratos" trocados entre os 9 agentes do
win-quant-lab.

Nao ha nenhum framework externo de agentes aqui -- de proposito. Cada agente
e uma funcao/classe Python comum que recebe dados e devolve uma dessas
dataclasses. Isso mantem o pipeline auditavel: dado qualquer objeto abaixo,
e possivel reconstruir exatamente por que o Comite decidiu o que decidiu.

Regra de ouro do projeto (ver README.md): informacao de um agente e
filtro/contexto para o proximo, nunca gatilho automatico e cego.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class MarketRead:
    """Leitura estruturada de UM mercado global (ou do WIN), produzida por
    agents.market_agent.MarketAgent.read().

    Cada agente de mercado e independente -- isto NAO e um indicador dentro
    de uma estrategia unica, e uma leitura completa e isolada de um mercado.
    """

    nome: str
    ticker: str
    data_referencia: str  # data (ISO) da ultima barra usada na leitura

    trend: str  # "alta" | "baixa" | "neutro"
    momentum_valor: float  # ROC em % no periodo de referencia
    momentum_categoria: str  # "forte_alta" | "alta" | "neutro" | "baixa" | "forte_baixa"

    vol_regime: str  # "baixa" | "normal" | "alta"
    vol_percentil: float  # percentil (0-1) da vol atual vs janela historica

    anomaly_flag: bool  # |z-score do retorno do dia| > limiar
    anomaly_zscore: float

    strength: float  # forca relativa: retorno acumulado vs media historica propria

    def resumo(self) -> str:
        anomalia = " (ANOMALIA)" if self.anomaly_flag else ""
        return (
            f"{self.nome}: tendencia={self.trend}, momentum={self.momentum_categoria}"
            f" ({self.momentum_valor:+.2f}%), vol={self.vol_regime}, forca={self.strength:+.2f}{anomalia}"
        )


@dataclass
class ContextRead:
    """Consolidacao das 5 leituras de mercados globais em um cenario unico,
    produzida por agents.context_agent.ContextAgent.
    """

    risk_appetite: str  # "risk-on" | "neutro" | "risk-off"
    confidence: float  # 0-1, grau de consenso entre os 5 mercados
    divergences: list[str] = field(default_factory=list)
    detalhes: list[str] = field(default_factory=list)  # uma linha de raciocinio por mercado

    def resumo(self) -> str:
        return f"Contexto global: {self.risk_appetite} (confianca={self.confidence:.2f})"


@dataclass
class WinSignal:
    """Sinal de setup do agente WIN (proxy ^BVSP), produzido por
    agents.win_agent.WinAgent.
    """

    setup: str  # "breakout_alta" | "breakout_baixa" | "nenhum"
    direcao: str  # "compra" | "venda" | "nenhuma"
    confirma_contexto: bool
    confianca: float  # 0-1
    motivo: str = ""


@dataclass
class RiskDecision:
    """Decisao do agente de Risco: aprova, veta ou ajusta o tamanho da
    posicao fictícia. Produzida por agents.risk_agent.RiskAgent.
    """

    aprovado: bool
    tamanho: float  # fracao do capital fictício (ex: 0.01 = 1%)
    motivo: str


@dataclass
class CommitteeDecision:
    """Decisao final consolidada pelo agente Comite. Nunca uma caixa preta:
    `justificativa` narra, linha por linha, o raciocinio de cada agente que
    contribuiu para a decisao.
    """

    data: str  # ISO date
    acao: str  # "comprar" | "vender" | "nenhuma"
    direcao: str  # "compra" | "venda" | "nenhuma"
    confianca: float  # 0-1
    justificativa: list[str] = field(default_factory=list)

    def texto_justificativa(self) -> str:
        return "\n".join(f"- {linha}" for linha in self.justificativa)
