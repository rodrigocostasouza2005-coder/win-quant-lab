"""Testes do circuit breaker do RiskAgent (agents/risk_agent.py).

Fase 1b (docs/correcao_fase1b_circuitbreaker_2026-11-29.md): decisao final do
Rodrigo apos a Fase 1 revelar que resetar `perdas_consecutivas` em TODO
`novo_dia()` tornava o circuit breaker inerte num backtest de 1 decisao/dia
(0 vetos em 120 trades). Design atual:

- `perdas_consecutivas` persiste entre dias -- so zera com um trade
  VENCEDOR (`registrar_resultado`).
- O BLOQUEIO em si tem duracao propria e desacoplada: um cooldown fixo de
  exatamente 1 dia (`dias_bloqueio_restantes`), disparado toda vez que um
  trade perdedor leva `perdas_consecutivas` a atingir o limite (3) e nao ha
  cooldown ja ativo.
- `bloqueado_no_dia` e sempre DERIVADO do cooldown (nunca checado contra
  `perdas_consecutivas >= limite` diretamente em `RiskAgent.decide()`).

Isso evita tanto o deadlock permanente da V1 original (circuit breaker nunca
revertia) quanto o circuit breaker inerte da Fase 1 intermediaria.
"""

from __future__ import annotations

from agents.base import WinSignal
from agents.risk_agent import EstadoRisco, RiskAgent

SINAL_VALIDO = WinSignal(
    setup="breakout_alta",
    direcao="compra",
    confirma_contexto=True,
    confianca=0.9,
)


def _perder(estado: EstadoRisco, agente: RiskAgent, fracao: float = -0.01) -> None:
    """Registra um trade perdedor fictício (fracao negativa do capital)."""
    estado.registrar_resultado(fracao, agente.limite_perdas_consecutivas)


def _ganhar(estado: EstadoRisco, agente: RiskAgent, fracao: float = 0.01) -> None:
    """Registra um trade vencedor fictício (fracao positiva do capital)."""
    estado.registrar_resultado(fracao, agente.limite_perdas_consecutivas)


def test_1_tres_perdas_consecutivas_disparam_cooldown_no_dia_do_gatilho():
    agente = RiskAgent()
    estado = EstadoRisco()

    # Antes de qualquer perda, o setup valido deve ser aprovado.
    assert agente.decide(SINAL_VALIDO, estado).aprovado is True

    # Duas perdas ainda nao disparam o cooldown.
    _perder(estado, agente)
    _perder(estado, agente)
    assert estado.perdas_consecutivas == 2
    assert estado.dias_bloqueio_restantes == 0
    assert agente.decide(SINAL_VALIDO, estado).aprovado is True

    # A 3a perda consecutiva dispara o cooldown e bloqueia o RESTO do dia
    # do gatilho (ainda sem nenhuma troca de dia).
    _perder(estado, agente)
    assert estado.perdas_consecutivas == 3
    assert estado.dias_bloqueio_restantes == 1
    assert estado.bloqueado_no_dia is True

    decisao = agente.decide(SINAL_VALIDO, estado)
    assert decisao.aprovado is False
    assert decisao.tamanho == 0.0
    assert "circuit breaker" in decisao.motivo


def test_2_dia_seguinte_ao_gatilho_ainda_esta_bloqueado():
    agente = RiskAgent()
    estado = EstadoRisco()
    for _ in range(3):
        _perder(estado, agente)
    assert estado.dias_bloqueio_restantes == 1

    # Transicao para o dia seguinte (D+1): o cooldown de 1 dia "gasta" esse
    # dia -- AINDA deve bloquear.
    estado.novo_dia("2024-03-02")
    assert estado.bloqueado_no_dia is True
    assert estado.dias_bloqueio_restantes == 0  # ja foi consumido para D+1

    decisao = agente.decide(SINAL_VALIDO, estado)
    assert decisao.aprovado is False
    assert "circuit breaker" in decisao.motivo


def test_3_dois_dias_depois_do_gatilho_volta_a_avaliar_normalmente():
    agente = RiskAgent()
    estado = EstadoRisco()
    for _ in range(3):
        _perder(estado, agente)

    estado.novo_dia("2024-03-02")  # D+1 -- ainda bloqueado (ver teste 2)
    estado.novo_dia("2024-03-03")  # D+2 -- cooldown esgotado

    assert estado.bloqueado_no_dia is False
    decisao = agente.decide(SINAL_VALIDO, estado)
    assert decisao.aprovado is True
    assert decisao.tamanho == agente.risco_por_operacao


def test_4_perda_pos_cooldown_com_contador_ainda_no_limite_dispara_novo_cooldown():
    agente = RiskAgent()
    estado = EstadoRisco()
    for _ in range(3):
        _perder(estado, agente)
    estado.novo_dia("2024-03-02")  # D+1
    estado.novo_dia("2024-03-03")  # D+2 -- desbloqueado, perdas_consecutivas ainda == 3

    assert estado.bloqueado_no_dia is False
    assert estado.perdas_consecutivas == 3

    # Primeira operacao pos-cooldown perde: contador sobe para 4 (>= limite)
    # e nao ha cooldown ativo -- dispara OUTRO cooldown de 1 dia imediatamente.
    _perder(estado, agente)
    assert estado.perdas_consecutivas == 4
    assert estado.dias_bloqueio_restantes == 1
    assert estado.bloqueado_no_dia is True

    decisao = agente.decide(SINAL_VALIDO, estado)
    assert decisao.aprovado is False
    assert "circuit breaker" in decisao.motivo


def test_5_vitoria_pos_cooldown_zera_contador_e_nao_dispara_cooldown_novo():
    agente = RiskAgent()
    estado = EstadoRisco()
    for _ in range(3):
        _perder(estado, agente)
    estado.novo_dia("2024-03-02")  # D+1
    estado.novo_dia("2024-03-03")  # D+2 -- desbloqueado

    # Primeira operacao pos-cooldown vence: perdas_consecutivas zera, e NAO
    # dispara nenhum cooldown novo.
    _ganhar(estado, agente)
    assert estado.perdas_consecutivas == 0
    assert estado.dias_bloqueio_restantes == 0
    assert estado.bloqueado_no_dia is False

    decisao = agente.decide(SINAL_VALIDO, estado)
    assert decisao.aprovado is True

    # Precisa de uma nova sequencia de 3 perdas DO ZERO para bloquear de novo.
    _perder(estado, agente)
    _perder(estado, agente)
    assert estado.dias_bloqueio_restantes == 0
    assert agente.decide(SINAL_VALIDO, estado).aprovado is True
    _perder(estado, agente)
    assert estado.dias_bloqueio_restantes == 1
    assert agente.decide(SINAL_VALIDO, estado).aprovado is False


def test_6_novo_dia_chamado_duas_vezes_com_mesma_data_e_idempotente():
    agente = RiskAgent()
    estado = EstadoRisco()
    for _ in range(3):
        _perder(estado, agente)
    assert estado.dias_bloqueio_restantes == 1

    # Primeira chamada para D+1: consome o cooldown (decrementa 1 -> 0),
    # mas o dia ainda fica bloqueado.
    estado.novo_dia("2024-05-10")
    assert estado.dias_bloqueio_restantes == 0
    assert estado.bloqueado_no_dia is True

    # Chamada DUPLICADA com a MESMA data: nao deve ter nenhum efeito
    # adicional -- em particular, nao deve decrementar dias_bloqueio_restantes
    # de novo (o que ja esta em 0 e nunca deveria ficar negativo), nem mudar
    # bloqueado_no_dia.
    estado.novo_dia("2024-05-10")
    assert estado.dias_bloqueio_restantes == 0
    assert estado.bloqueado_no_dia is True

    # Uma chamada com uma data REALMENTE nova (D+2) e que deve, enfim,
    # desbloquear.
    estado.novo_dia("2024-05-11")
    assert estado.bloqueado_no_dia is False


def test_7_perda_do_dia_sempre_reseta_a_cada_novo_dia_independente_do_cooldown():
    agente = RiskAgent()
    estado = EstadoRisco()
    for _ in range(3):
        _perder(estado, agente)
    assert estado.perda_do_dia > 0.0
    assert estado.dias_bloqueio_restantes == 1  # cooldown ativo

    estado.novo_dia("2024-06-01")
    # perda_do_dia reseta todo dia, mesmo com o cooldown ainda em vigor.
    assert estado.perda_do_dia == 0.0
    assert estado.bloqueado_no_dia is True  # cooldown continua valendo


def test_8_limite_de_perda_diaria_continua_funcionando_como_antes():
    agente = RiskAgent()
    estado = EstadoRisco()

    # Acumula perda do dia proxima do limite (3%), mas ainda dentro dele.
    _perder(estado, agente, fracao=-0.02)
    assert estado.perda_do_dia < agente.limite_perda_diaria
    assert estado.dias_bloqueio_restantes == 0  # so 1 perda -- circuit breaker nao entra em jogo
    assert agente.decide(SINAL_VALIDO, estado).aprovado is True

    # Mais uma perda ultrapassa o limite de perda diaria -- veto esperado,
    # sem relacao com o circuit breaker (perdas_consecutivas == 2, abaixo
    # do limite de 3).
    _perder(estado, agente, fracao=-0.02)
    assert estado.perda_do_dia >= agente.limite_perda_diaria
    assert estado.perdas_consecutivas == 2
    decisao = agente.decide(SINAL_VALIDO, estado)
    assert decisao.aprovado is False
    assert "perda diaria" in decisao.motivo

    # O veto de perda diaria so e resolvido pela troca de dia (novo_dia()),
    # exatamente como antes desta mudanca.
    estado.novo_dia("2024-07-01")
    assert estado.perda_do_dia == 0.0
    assert agente.decide(SINAL_VALIDO, estado).aprovado is True
    assert agente.limite_perda_diaria == 0.03  # parametro de risco inalterado
