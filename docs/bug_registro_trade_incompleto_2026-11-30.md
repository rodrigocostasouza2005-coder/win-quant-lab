# Bug real: registro de trade incompleto (achado no 1º trade real)

Data: 2026-11-30, ~14h46 UTC (11h46 B3)

## O que aconteceu

O primeiro trade real e completo do laboratório fechou (compra,
entrada 177942,30, saída por STOP a 177126,43, resultado -R$0,46).
Validando esse trade de ponta a ponta contra as ferramentas recém-
construídas (integrity check, analytics), 2 problemas reais apareceram:

1. **`verificar_integridade_trades` pulou o trade** (`n_trades_verificados=0`)
   em vez de confirmá-lo íntegro — porque o registro de trade de
   `engine/paper_trading_engine.py` **não gravava o campo
   `tamanho_fracao_capital`**, usado na própria chamada de
   `simular_fechamento` que calculou o resultado, mas nunca copiado
   para o dict final do trade.
2. **`resumo_por_horario` classificou o trade como "desconhecida"** —
   porque o campo `data_entrada` do trade era a DATA truncada
   (`"2026-11-30"`, via `PosicaoAberta.data_entrada`), não o timestamp
   completo (`data_entrada_ts`, já existente no dict de POSIÇÃO em
   memória, mas nunca copiado para o trade final).

## Causa raiz

`_fechar_posicao()` construía o dict de trade final copiando campos
de `pos_dict` (o dict de posição em memória), mas esquecia de incluir
2 campos que já existiam ali: `tamanho_fracao_capital` e
`data_entrada_ts`. Ambos os bugs tinham a MESMA causa — campos que
existiam no dado de trabalho mas não chegavam ao registro persistido.

## Correção

`_fechar_posicao()` agora grava `tamanho_fracao_capital` (copiado de
`pos_dict`) e usa `pos_dict["data_entrada_ts"]` (timestamp completo,
não a data truncada) no campo `data_entrada` do trade — consistente
com a granularidade de `data_saida`, que sempre foi um datetime
completo. 4 testes novos provam a correção (incluindo 1 que roda o
trade fechado pela própria ferramenta de integridade e confirma
`n_trades_verificados=1`, não 0).

## Decisão sobre o trade real já gravado

**O registro real desse 1º trade (já em `data/processed/paper_trading_trades.jsonl`)
NÃO foi reescrito.** Pela mesma lógica da própria ferramenta de
integridade ("nunca corrige dado histórico em silêncio" — reescrever
retroativamente teria o mesmo problema que "ajustar critério pra
estratégia parecer melhor", mesmo sendo, neste caso, só completude de
schema, não resultado financeiro). Esse 1 trade específico vai
aparecer como "amostra insuficiente"/"desconhecida" se alguém olhar a
quebra por horário dele isoladamente — documentado aqui para que isso
não seja confundido com um bug novo no futuro. Todos os trades
seguintes (a partir deste commit) já saem completos.

## Por que isso foi encontrado

Só foi possível porque as ferramentas de auditoria (`integrity_check`,
`paper_trading_analytics`) foram validadas contra o **primeiro dado
real**, não só contra fixtures sintéticas — exatamente o valor de
rodar a validação real de ponta a ponta em vez de confiar que "passou
nos testes unitários" significa "está correto em produção".
