"""Testes de `engine/data_provenance.py` (missao 2026-11-30 -- gate
estrutural de dados do WIN, ver docs/decisao_fonte_dados_win_2026-11-30.md).

Garantia central travada aqui: `classificar_fonte_win_atual()` SEMPRE
retorna `status=PROXY`, NUNCA `REAL` -- o sistema nao pode se
auto-declarar "dado real" sem uma fonte de verdade de fato plugada."""

from __future__ import annotations

import inspect
from datetime import datetime

from engine.data_provenance import DataStatus, QuoteProvenance, classificar_fonte_win_atual


def test_classificar_fonte_win_atual_retorna_proxy():
    provenancia = classificar_fonte_win_atual()
    assert provenancia.status == DataStatus.PROXY


def test_classificar_fonte_win_atual_nunca_retorna_real_mesmo_variando_parametros():
    # Chama com varias combinacoes de argumento -- NENHUMA leva a REAL,
    # porque nao ha nenhum caminho de codigo que produza isso hoje.
    agora = datetime.now()
    for timeframe in ("1m", "5m", "15m", "1d"):
        provenancia = classificar_fonte_win_atual(timestamp_cotacao=agora, timeframe=timeframe)
        assert provenancia.status == DataStatus.PROXY
        assert provenancia.status != DataStatus.REAL


def test_classificar_fonte_win_atual_contrato_e_vencimento_sao_none():
    # Dado usado (^BVSP, indice a vista) nao tem contrato nem vencimento
    # -- diferente de um contrato futuro WIN real (ex: "WINZ26").
    provenancia = classificar_fonte_win_atual()
    assert provenancia.contrato is None
    assert provenancia.vencimento is None


def test_classificar_fonte_win_atual_fonte_deixa_claro_que_e_proxy():
    provenancia = classificar_fonte_win_atual()
    assert "proxy" in provenancia.fonte.lower() or "PROXY" in provenancia.fonte
    assert "^BVSP" in provenancia.fonte
    assert "WIN" in provenancia.fonte


def test_classificar_fonte_win_atual_ativo_bolsa_tipo():
    provenancia = classificar_fonte_win_atual()
    assert provenancia.ativo == "WIN"
    assert provenancia.bolsa == "B3"
    assert provenancia.tipo == "futuro"


def test_quote_provenance_tem_todos_os_campos_exigidos():
    provenancia = classificar_fonte_win_atual()
    assert isinstance(provenancia, QuoteProvenance)
    campos = {f for f in provenancia.__dataclass_fields__}
    assert campos == {
        "ativo", "bolsa", "tipo", "contrato", "vencimento", "fonte",
        "timestamp_cotacao", "timestamp_ingestao", "timeframe", "status",
    }


def test_data_status_tem_todos_os_valores_exigidos():
    assert {s.value for s in DataStatus} == {"REAL", "DELAYED", "STALE", "PROXY", "UNAVAILABLE"}


def test_nenhum_codigo_fonte_do_modulo_retorna_datastatus_real_ou_delayed():
    # Garantia estrutural adicional (nao so comportamental): o CODIGO-FONTE
    # de classificar_fonte_win_atual nao contem nenhuma referencia literal
    # a DataStatus.REAL nem DataStatus.DELAYED -- trava contra alguem
    # adicionar um `if`/ramo que retorne REAL sem uma fonte de verdade.
    codigo_fonte = inspect.getsource(classificar_fonte_win_atual)
    assert "DataStatus.REAL" not in codigo_fonte
    assert "DataStatus.DELAYED" not in codigo_fonte
