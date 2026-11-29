"""
Agente de Risco: regras simples e explicitas de gestao de capital
fictício. Nao analisa mercado -- so recebe o WinSignal e o estado de risco
corrente (perdas consecutivas, perda acumulada no dia, cooldown de
circuit breaker) e decide se aprova, veta ou ajusta o tamanho da operacao.

Parametros desta V1 (documentados, ajustaveis):
- risco fixo por operacao: 1% do capital fictício
- limite de perda diaria: 3% do capital fictício (bloqueia novas entradas
  no mesmo "dia" se atingido; reseta todo novo dia)
- circuit breaker: 3 perdas consecutivas disparam um COOLDOWN fixo de 1
  dia que bloqueia novas entradas (ver Fase 1b / docs/correcao_fase1b_*).
  `perdas_consecutivas` persiste entre dias (so zera com um trade
  VENCEDOR) -- quem controla a duracao do bloqueio e um contador de
  cooldown independente (`dias_bloqueio_restantes`), nao o contador de
  perdas em si. Isso evita tanto o deadlock permanente da V1 original
  (circuit breaker nunca revertia) quanto o circuit breaker inerte da
  Fase 1 (resetar perdas_consecutivas todo dia o tornava sem efeito num
  backtest de 1 decisao/dia).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agents.base import RiskDecision, WinSignal

RISCO_POR_OPERACAO = 0.01  # 1% do capital
LIMITE_PERDA_DIARIA = 0.03  # 3% do capital
LIMITE_PERDAS_CONSECUTIVAS = 3
DIAS_COOLDOWN_CIRCUIT_BREAKER = 1  # duracao fixa do bloqueio, em "dias", ao disparar


def _chave_dia(data) -> str:
    """Normaliza uma data (pd.Timestamp, datetime.date/datetime ou string
    ISO) para uma chave de dia comparavel ('AAAA-MM-DD'). Usada pela guarda
    de idempotencia de EstadoRisco.novo_dia()."""
    if isinstance(data, str):
        return data[:10]
    metodo_date = getattr(data, "date", None)
    if callable(metodo_date):
        try:
            return metodo_date().isoformat()
        except TypeError:
            pass
    metodo_isoformat = getattr(data, "isoformat", None)
    if callable(metodo_isoformat):
        return metodo_isoformat()[:10]
    return str(data)[:10]


@dataclass
class EstadoRisco:
    """Estado mutavel de risco, mantido pelo chamador (ex: engine/backtest.py)
    entre uma chamada e outra do RiskAgent.

    `perdas_consecutivas` persiste entre dias (Fase 1b): so zera quando um
    trade VENCEDOR e registrado. A duracao do BLOQUEIO em si e controlada
    por `dias_bloqueio_restantes` (cooldown fixo, desacoplado do contador),
    e `bloqueado_no_dia` e sempre derivado desse cooldown -- nunca checado
    diretamente contra `perdas_consecutivas >= limite` em RiskAgent.decide().
    """

    perdas_consecutivas: int = 0
    perda_do_dia: float = 0.0  # fracao do capital perdida no "dia" (>=0)
    bloqueado_no_dia: bool = False
    dias_bloqueio_restantes: int = 0  # cooldown do circuit breaker, em "dias"
    ultima_data_processada: str | None = None  # guarda de idempotencia de novo_dia()

    def registrar_resultado(
        self,
        resultado_fracao_capital: float,
        limite_perdas_consecutivas: int = LIMITE_PERDAS_CONSECUTIVAS,
    ) -> None:
        """Chamar apos fechar um trade fictício. resultado_fracao_capital
        negativo = perda, positivo = ganho (fracao do capital inicial).

        Perda: incrementa perdas_consecutivas. Se, apos incrementar, o
        contador atingir o limite E nao houver cooldown ja ativo, dispara
        um NOVO cooldown de DIAS_COOLDOWN_CIRCUIT_BREAKER dias (bloqueia o
        resto do dia atual tambem). Isso repete toda vez que uma nova
        sequencia de perdas atingir o limite de novo (nao só na primeira
        vez), inclusive logo apos o fim de um cooldown anterior.

        Ganho: zera perdas_consecutivas. Nao afeta o cooldown em
        andamento (se houver) -- o cooldown so e controlado por
        dias_bloqueio_restantes/novo_dia().
        """
        if resultado_fracao_capital < 0:
            self.perdas_consecutivas += 1
            self.perda_do_dia += -resultado_fracao_capital
            if self.perdas_consecutivas >= limite_perdas_consecutivas and self.dias_bloqueio_restantes == 0:
                self.dias_bloqueio_restantes = DIAS_COOLDOWN_CIRCUIT_BREAKER
                self.bloqueado_no_dia = True
        else:
            self.perdas_consecutivas = 0

    def novo_dia(self, data) -> None:
        """Transicao de dia: deve ser chamado com a data (pd.Timestamp,
        datetime.date ou string ISO) do novo dia que esta comecando.

        Idempotente por data: se `data` normalizar para a MESMA chave de
        dia da ultima chamada, e um no-op completo (nao reseta
        perda_do_dia nem decrementa o cooldown de novo) -- protege contra
        chamadas duplicadas no mesmo dia.

        A cada transicao REAL de dia (data nova):
        - perda_do_dia volta a 0.0 (sempre, independente do cooldown).
        - Se houver cooldown ativo (dias_bloqueio_restantes > 0): o dia que
          esta comecando AINDA conta como bloqueado (bloqueado_no_dia =
          True) -- e so DEPOIS disso o cooldown e decrementado em 1, para
          que a PROXIMA transicao de dia veja o cooldown ja esgotado (ou
          ainda ativo, se a duracao configurada for maior que 1).
        - Se nao houver cooldown ativo, bloqueado_no_dia = False.
        - perdas_consecutivas NUNCA e resetado aqui (Fase 1b): so um trade
          vencedor zera esse contador (ver registrar_resultado()).
        """
        chave = _chave_dia(data)
        if self.ultima_data_processada == chave:
            return  # mesma data ja processada -- no-op idempotente
        self.ultima_data_processada = chave

        self.perda_do_dia = 0.0
        if self.dias_bloqueio_restantes > 0:
            self.bloqueado_no_dia = True
            self.dias_bloqueio_restantes -= 1
        else:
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

        if estado.bloqueado_no_dia:
            return RiskDecision(
                aprovado=False,
                tamanho=0.0,
                motivo=(
                    f"circuit breaker ativo: {estado.perdas_consecutivas} perdas consecutivas "
                    f"(limite {self.limite_perdas_consecutivas}); bloqueado por cooldown de "
                    f"{DIAS_COOLDOWN_CIRCUIT_BREAKER} dia ({estado.dias_bloqueio_restantes} "
                    "dia(s) restante(s) de cooldown)"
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
