"""Testes de `engine/integrity_check.py` -- trades sinteticos, alguns
corretos e alguns deliberadamente corrompidos, pra provar que a
auditoria PEGA o erro (nao so que "passa" com dado bom)."""

from __future__ import annotations

from engine.execution import simular_fechamento
from engine.integrity_check import verificar_integridade_trades


def _trade_consistente(preco_entrada=100.0, preco_saida=105.0, direcao=1, tamanho=0.01, capital_antes=10_000.0, custo=5.0, slippage=2.0):
    fechamento = simular_fechamento(
        preco_entrada=preco_entrada, preco_saida=preco_saida, direcao=direcao,
        custo_pontos=custo, slippage_pontos=slippage, capital=capital_antes, tamanho_fracao=tamanho,
    )
    return {
        "trade_id": "t1",
        "preco_entrada": preco_entrada,
        "preco_saida": preco_saida,
        "direcao": "compra" if direcao == 1 else "venda",
        "tamanho_fracao_capital": tamanho,
        "custos": custo,
        "slippage_pontos": slippage,
        "resultado_capital": fechamento["resultado_capital"],
        "capital_apos": fechamento["capital_apos"],
    }


def test_trade_consistente_nao_gera_discrepancia():
    trade = _trade_consistente()
    relatorio = verificar_integridade_trades([trade])
    assert relatorio.integro is True
    assert relatorio.n_trades_verificados == 1
    assert relatorio.n_discrepancias == 0


def test_trade_com_resultado_capital_corrompido_e_detectado():
    trade = _trade_consistente()
    trade["resultado_capital"] = trade["resultado_capital"] + 50.0  # corrompe deliberadamente
    trade["capital_apos"] = trade["capital_apos"] + 50.0  # mantem capital_apos-resultado consistente p/ reconstruir capital_antes

    relatorio = verificar_integridade_trades([trade])
    assert relatorio.integro is False
    assert relatorio.n_discrepancias == 1
    assert relatorio.discrepancias[0].trade_id == "t1"
    assert relatorio.discrepancias[0].diferenca > 1.0


def test_trade_com_custo_omitido_no_recalculo_e_detectado():
    # Grava o trade como se o custo tivesse sido 0 na hora de calcular
    # (bug tipico: "custos omitidos"), mas reporta custos=5.0 -- a
    # funcao deve recalcular COM o custo declarado e achar a diferenca.
    fechamento_sem_custo = simular_fechamento(
        preco_entrada=100.0, preco_saida=105.0, direcao=1,
        custo_pontos=0.0, slippage_pontos=0.0, capital=10_000.0, tamanho_fracao=0.01,
    )
    trade = {
        "trade_id": "t2",
        "preco_entrada": 100.0,
        "preco_saida": 105.0,
        "direcao": "compra",
        "tamanho_fracao_capital": 0.01,
        "custos": 5.0,  # declarado, mas NAO foi usado no calculo gravado
        "slippage_pontos": 2.0,
        "resultado_capital": fechamento_sem_custo["resultado_capital"],
        "capital_apos": fechamento_sem_custo["capital_apos"],
    }
    relatorio = verificar_integridade_trades([trade])
    assert relatorio.integro is False


def test_multiplos_trades_mistos_conta_corretamente():
    bom = _trade_consistente()
    ruim = _trade_consistente()
    ruim["resultado_capital"] += 100.0
    ruim["capital_apos"] += 100.0

    relatorio = verificar_integridade_trades([bom, ruim])
    assert relatorio.n_trades_verificados == 2
    assert relatorio.n_discrepancias == 1
    assert relatorio.discrepancias[0].indice == 1


def test_trade_incompleto_e_pulado_nao_conta_como_discrepancia():
    trade_incompleto = {"preco_entrada": 100.0, "preco_saida": 105.0, "direcao": "compra", "resultado_capital": 5.0}
    relatorio = verificar_integridade_trades([trade_incompleto])
    assert relatorio.n_trades_verificados == 0
    assert relatorio.n_discrepancias == 0


def test_lista_vazia_retorna_relatorio_vazio_integro():
    relatorio = verificar_integridade_trades([])
    assert relatorio.integro is True
    assert relatorio.n_trades_verificados == 0


def test_direcao_numerica_tambem_funciona():
    trade = _trade_consistente(direcao=-1)
    trade["direcao"] = -1  # formato numerico (PosicaoAberta), nao string
    relatorio = verificar_integridade_trades([trade])
    assert relatorio.integro is True
    assert relatorio.n_trades_verificados == 1


def test_formato_backtest_sem_custo_proprio_e_pulado_sem_padrao():
    # Trade no formato de engine/backtest.py: sem campo "custos" nem
    # "slippage_pontos" (usa constantes de modulo, nao por-trade).
    # Sem informar o padrao, NAO deve gerar falso positivo -- deve pular.
    fechamento = simular_fechamento(
        preco_entrada=100.0, preco_saida=105.0, direcao=1,
        custo_pontos=5.0, slippage_pontos=2.0, capital=10_000.0, tamanho_fracao=0.01,
    )
    trade_formato_backtest = {
        "trade_id": "bt1",
        "preco_entrada": 100.0,
        "preco_saida": 105.0,
        "direcao": "compra",
        "tamanho_fracao_capital": 0.01,
        "resultado_capital": fechamento["resultado_capital"],
        "capital_apos": fechamento["capital_apos"],
        # sem "custos"/"slippage_pontos" -- formato real do backtest.py
    }
    relatorio_sem_padrao = verificar_integridade_trades([trade_formato_backtest])
    assert relatorio_sem_padrao.n_trades_verificados == 0  # pulado, nao falso positivo


def test_formato_backtest_com_padrao_informado_verifica_corretamente():
    fechamento = simular_fechamento(
        preco_entrada=100.0, preco_saida=105.0, direcao=1,
        custo_pontos=5.0, slippage_pontos=2.0, capital=10_000.0, tamanho_fracao=0.01,
    )
    trade_formato_backtest = {
        "trade_id": "bt1",
        "preco_entrada": 100.0,
        "preco_saida": 105.0,
        "direcao": "compra",
        "tamanho_fracao_capital": 0.01,
        "resultado_capital": fechamento["resultado_capital"],
        "capital_apos": fechamento["capital_apos"],
    }
    relatorio = verificar_integridade_trades(
        [trade_formato_backtest], custo_pontos_padrao=5.0, slippage_pontos_padrao=2.0,
    )
    assert relatorio.n_trades_verificados == 1
    assert relatorio.integro is True


def test_padrao_nao_sobrescreve_custo_proprio_do_trade():
    # Se o trade JA tem "custos" gravado, o padrao informado pelo
    # chamador NUNCA deve substituir esse valor.
    fechamento_custo_real = simular_fechamento(
        preco_entrada=100.0, preco_saida=105.0, direcao=1,
        custo_pontos=5.0, slippage_pontos=2.0, capital=10_000.0, tamanho_fracao=0.01,
    )
    trade = {
        "trade_id": "t3",
        "preco_entrada": 100.0,
        "preco_saida": 105.0,
        "direcao": "compra",
        "tamanho_fracao_capital": 0.01,
        "custos": 5.0,
        "slippage_pontos": 2.0,
        "resultado_capital": fechamento_custo_real["resultado_capital"],
        "capital_apos": fechamento_custo_real["capital_apos"],
    }
    # padrao ERRADO informado (0.0) -- nao deve ser usado, pois o trade
    # ja tem seu proprio custo gravado.
    relatorio = verificar_integridade_trades([trade], custo_pontos_padrao=0.0, slippage_pontos_padrao=0.0)
    assert relatorio.integro is True
