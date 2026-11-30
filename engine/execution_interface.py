"""
Camada de preparacao para execucao futura (Fase 8 do roadmap,
`docs/roadmap_autonomia_2026-11-29.md`, secao 5, "Fase 8" / secao 2,
item 8): formaliza `OrderExecutionInterface` como abstracao explicita,
com `SimulationExecutionAdapter` (reusa 100% da logica ja existente de
`engine.position_manager`/`engine.execution` -- NENHUMA duplicacao) e
`MT5ExecutionAdapter` como ESQUELETO/STUB, SEM nenhuma implementacao de
rede real.

## Por que esta fase, agora (preparacao, nao conexao)

Igual ao precedente ja usado na Fase 0 (`engine/data_source.py`):
introduzir a abstracao e mais barato agora, com 1 adapter real (simulacao)
e 1 adapter-esqueleto (MT5), do que depois, quando o `Position Manager`/
`engine.backtest`/`engine.simulate` já estiverem todos acoplados
diretamente a `simular_fechamento` sem essa camada.

## O que este modulo NAO faz (restricao absoluta, nao negociavel)

- `MT5ExecutionAdapter` NAO importa nenhuma biblioteca MT5 real (ex:
  `MetaTrader5`), NAO abre nenhuma conexao de rede, NAO envia nenhuma
  ordem. TODOS os seus metodos levantam `NotImplementedError` com uma
  mensagem explicita. Isto e deliberado e testado (`tests/test_execution_interface.py`
  garante que `MT5ExecutionAdapter` nunca executa nada).
- Nenhuma credencial, token, ou configuracao de conta de corretora existe
  neste modulo nem em nenhum lugar do projeto.
- `SimulationExecutionAdapter` e o UNICO adapter funcional -- continua
  100% em modo simulacao com dinheiro ficticio (mesma garantia de
  `engine/simulate.py`/`engine/backtest.py`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import pandas as pd

from engine.execution import simular_fechamento
from engine.position_manager import PosicaoAberta, abrir_posicao, avaliar_saida


@dataclass
class ResultadoExecucao:
    """Resultado de uma execucao (abertura ou fechamento) -- contrato
    comum, independente do adapter usado."""

    sucesso: bool
    detalhe: str = ""
    dados: dict | None = None


@runtime_checkable
class OrderExecutionInterface(Protocol):
    """Contrato estrutural (mesmo padrao `Protocol` de
    `engine.data_source.MarketDataInterface` e `agents.strategy.EstrategiaSinal`)
    -- qualquer execucao futura (simulada ou MT5 real) implementa isto,
    sem o resto do sistema (Position Manager, backtest, simulate)
    precisar saber qual adapter esta por tras."""

    def abrir_posicao(
        self, data_entrada, preco_entrada: float, direcao: int, historico: pd.DataFrame
    ) -> ResultadoExecucao: ...

    def avaliar_e_fechar_se_necessario(self, barra_atual) -> ResultadoExecucao | None: ...

    def posicao_aberta(self) -> PosicaoAberta | None: ...


class SimulationExecutionAdapter:
    """UNICO adapter funcional hoje -- encapsula `engine.position_manager`
    (abrir_posicao/avaliar_saida) + `engine.execution.simular_fechamento`
    atras do contrato `OrderExecutionInterface`, sem reescrever nenhuma
    logica ja existente e validada (Fases 2-3)."""

    def __init__(self, custo_pontos: float = 0.0, slippage_pontos: float = 0.0):
        self._posicao: PosicaoAberta | None = None
        self._custo_pontos = custo_pontos
        self._slippage_pontos = slippage_pontos

    def abrir_posicao(
        self, data_entrada, preco_entrada: float, direcao: int, historico: pd.DataFrame
    ) -> ResultadoExecucao:
        if self._posicao is not None:
            return ResultadoExecucao(sucesso=False, detalhe="ja existe posicao aberta -- nunca duas entradas sobrepostas")
        self._posicao = abrir_posicao(data_entrada, preco_entrada, direcao, historico)
        return ResultadoExecucao(sucesso=True, detalhe="posicao simulada aberta", dados={"nivel_stop": self._posicao.nivel_stop})

    def avaliar_e_fechar_se_necessario(self, barra_atual) -> ResultadoExecucao | None:
        if self._posicao is None:
            return None
        resultado_saida = avaliar_saida(self._posicao, barra_atual)
        if resultado_saida is None:
            return None
        fechamento = simular_fechamento(
            preco_entrada=self._posicao.preco_entrada,
            preco_saida=resultado_saida["preco_saida"],
            direcao=self._posicao.direcao,
            custo_pontos=self._custo_pontos,
            slippage_pontos=self._slippage_pontos,
            capital=1.0,
            tamanho_fracao=1.0,
        )
        self._posicao = None
        return ResultadoExecucao(sucesso=True, detalhe=f"posicao simulada fechada ({resultado_saida['motivo']})", dados=fechamento)

    def posicao_aberta(self) -> PosicaoAberta | None:
        return self._posicao


class MT5ExecutionAdapter:
    """ESQUELETO, SEM implementacao real. Qualquer chamada levanta
    `NotImplementedError` explicitamente -- nunca conecta, nunca envia
    ordem, nunca importa biblioteca de corretora. Existe so para o
    contrato `OrderExecutionInterface` ja ter um 2o "formato" pensado
    (quais metodos uma integracao real precisaria implementar) sem
    nenhum risco de execucao acidental.

    Para ativar de verdade (fora do escopo desta sessao e desta fase):
    exigiria conta MT5 real/demo, biblioteca `MetaTrader5`, tratamento de
    reconexao/ordem duplicada/execucao parcial (ver roadmap secao 8) --
    NENHUM desses existe aqui, de proposito."""

    _MOTIVO = (
        "MT5ExecutionAdapter e um esqueleto da Fase 8 -- nao ha conexao real, "
        "nao ha biblioteca MT5 importada, nao ha credencial configurada. "
        "Ver docs/fase8_mt5_adapter_stub_2026-11-29.md."
    )

    def abrir_posicao(self, *args, **kwargs) -> ResultadoExecucao:
        raise NotImplementedError(self._MOTIVO)

    def avaliar_e_fechar_se_necessario(self, *args, **kwargs) -> ResultadoExecucao | None:
        raise NotImplementedError(self._MOTIVO)

    def posicao_aberta(self, *args, **kwargs) -> PosicaoAberta | None:
        raise NotImplementedError(self._MOTIVO)
