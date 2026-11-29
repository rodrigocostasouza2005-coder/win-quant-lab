"""
Calculo puro de P&L de uma operacao fictícia encerrada (fechamento de
posicao), isolado do loop de decisao.

Fase 0 do roadmap (`docs/roadmap_autonomia_2026-11-29.md`, secao 6, item 2):
isto e refatoracao estrutural PURA. `simular_fechamento` reproduz, campo a
campo, exatamente o calculo que antes estava inline em
`engine/backtest.py` (~linhas 120-135) e em `engine/simulate.py` (~linhas
93-105): delta de pontos ajustado por direcao, subtracao de custo fixo e
slippage (em pontos), resultado em fracao de capital (via
`tamanho_fracao` sobre o `capital` corrente) e resultado em capital
absoluto. Nenhum numero de backtest muda por causa deste arquivo -- os
dois chamadores so passam a delegar o mesmo calculo para uma funcao
unica, em vez de duplica-lo.

Nota de design sobre `direcao`: os dois chamadores usam convencoes de
string diferentes para "compra" (`backtest.py` compara `decisao.acao ==
"comprar"`; `simulate.py` compara `direcao_anterior == "compra""`).
Para nao introduzir nenhuma logica nova de interpretacao de string aqui
(e evitar duplicar essa diferenca de convencao DENTRO desta funcao), o
sinal de direcao e resolvido pelo chamador exatamente como antes (uma
linha de comparacao de string, igual ao codigo original) e passado para
`simular_fechamento` ja como inteiro: +1 para compra/long, -1 para
venda/short.
"""

from __future__ import annotations


def simular_fechamento(
    preco_entrada: float,
    preco_saida: float,
    direcao: int,
    custo_pontos: float,
    slippage_pontos: float,
    capital: float,
    tamanho_fracao: float,
) -> dict:
    """Calcula o resultado do fechamento de UMA operacao fictícia.

    direcao: +1 para compra/long, -1 para venda/short (ja resolvido pelo
        chamador a partir da convencao de string que ele usa).
    custo_pontos / slippage_pontos: custos fixos em PONTOS do indice,
        subtraidos do delta de pontos bruto (na direcao da operacao).
    capital: capital (fictício) usado como BASE para o tamanho desta
        operacao -- e o capital "corrente" no momento da operacao (nao
        necessariamente o capital inicial do backtest), exatamente como
        `engine/backtest.py`/`engine/simulate.py` ja usavam antes desta
        refatoracao.
    tamanho_fracao: fracao do `capital` alocada nesta operacao (ex: 0.01
        = 1%), produzida pelo RiskAgent.

    Retorna um dict com cada componente intermediario do calculo
    original, para nenhum chamador perder nenhuma etapa que ja existia:
      - delta_pontos: variacao de pontos a favor da direcao, bruta (sem
        custos).
      - delta_pontos_liquido: delta_pontos menos custo_pontos e
        slippage_pontos.
      - resultado_capital: resultado em capital fictício --
        capital * tamanho_fracao * (delta_pontos_liquido / preco_entrada).
      - capital_apos: capital + resultado_capital.
    """
    delta_pontos = (preco_saida - preco_entrada) * direcao
    delta_pontos_liquido = delta_pontos - custo_pontos - slippage_pontos
    resultado_capital = capital * tamanho_fracao * (delta_pontos_liquido / preco_entrada)
    capital_apos = capital + resultado_capital

    return {
        "delta_pontos": float(delta_pontos),
        "delta_pontos_liquido": float(delta_pontos_liquido),
        "resultado_capital": float(resultado_capital),
        "capital_apos": float(capital_apos),
    }
