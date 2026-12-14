# DECISÃO — Reversão do bloqueio de entrada por fonte PROXY

Contexto: desde `docs/decisao_fonte_dados_win_2026-11-30.md`, o paper
trading intraday nunca mais abriu posição nova (as 2 únicas posições em
`data/processed/paper_trading_trades.jsonl` são de 2026-11-30, antes do
gate entrar em vigor no mesmo dia). O motor seguiu detectando setups
válidos (`breakout_baixa`/`breakout_alta`), risco aprovando e o comitê
decidindo `comprar`/`vender` normalmente — mas toda entrada era
registrada como `entrada_bloqueada`, motivo "fonte de dados do WIN e
PROXY -- bloqueado por seguranca de dados", porque
`classificar_fonte_win_atual()` SEMPRE retorna `status=PROXY` (não existe
fonte real/gratuita/automatizável de dado intraday do WIN — ver o doc de
2026-11-30 para a pesquisa completa de provedores).

Rodrigo, ao ser avisado disso em 2026-12-14, escolheu explicitamente
**remover o bloqueio e aceitar operar sobre `^BVSP` como substituto do
WIN** — ciente de que isso significa que o paper trading intraday deixa
de validar a estratégia no contrato futuro real, e passa a validar (ou
invalidar) a estratégia rodando sobre o Ibovespa à vista como proxy.

## O que mudou

- `engine/paper_trading_engine.py`: o gate que impedia `pode_abrir` quando
  `provenancia_win.status not in (REAL, DELAYED)` foi removido. Uma nova
  posição agora abre normalmente mesmo com `status=PROXY`.
- A chamada a `classificar_fonte_win_atual()` continua acontecendo a cada
  tentativa de entrada, e o `status` resultante passou a ser gravado em
  `posicao_aberta["fonte_dados_provenancia"]` e no texto do evento
  `entrada_executada` — a transparência sobre a fonte não foi removida,
  só o bloqueio.

## O que NÃO mudou (fora de escopo desta decisão)

- `engine/data_provenance.py` continua retornando SEMPRE `PROXY` — essa
  garantia (travada por teste em `tests/test_data_provenance.py`) não foi
  tocada. Não há alegação de que o dado virou real.
- `engine/readiness.py` continua aplicando a regra de que dado PROXY
  nunca produz status `VALIDADA_EM_SIMULACAO` para fins de pesquisa/
  avaliação de estratégia (ver `docs/decisao_fonte_dados_win_2026-11-30.md`,
  item "Pendências externas"). Essa é uma afirmação sobre validade
  científica do backtest/research, separada da decisão operacional de
  deixar o paper trading abrir posição — não foi revisada aqui porque
  ninguém pediu para revisar.
- As pendências externas (BRAPI.dev para o caso diário, provedor pago
  tipo Nelogica/Cedro para intraday real) continuam em aberto, sem ação.

## Por que isso é seguro

Paper trading é simulação sem dinheiro real e sem corretora — abrir
posição sobre dado PROXY não cria risco financeiro, só risco de os
resultados não servirem como prova de que a estratégia funciona no WIN
de verdade. Essa troca foi feita conscientemente pelo Rodrigo, não
assumida por mim.
