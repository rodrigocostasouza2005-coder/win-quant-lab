# RELATÓRIO — Integração oficial do WIN ao QuantLabTrade (win-quant-lab)

Resposta à missão "MISSÃO — INTEGRAÇÃO OFICIAL DO MINI ÍNDICE (WIN) AO QUANTLABTRADE" (2026-12-02) e sua continuação "MISSÃO — CONCLUIR OBSERVABILIDADE E VALIDAR OPERAÇÃO INTRADAY" (2026-12-03). "QuantLabTrade" foi confirmado pelo Rodrigo como sendo o próprio projeto `win-quant-lab` — não existe nenhuma plataforma/corretora externa adicional a integrar. Este relatório reaproveita a pesquisa e implementação já feitas em 2026-11-30/12-01 (não refeitas do zero) e cobre apenas o que era genuinamente novo em cada pedido.

**Atualização 2026-12-03**: seção 9 (observabilidade) implementada (`engine/observability.py`), referência cruzada reconfirmada por teste empírico direto (ver seção 8), tarefas do Windows revalidadas sem alteração adicional.

---

## 1. Como o laboratório recebe os dados hoje

Via `yfinance` (biblioteca pública, sem autenticação), em 2 caminhos:
- **Diário** (`engine/data_source.py::YFinanceSource`): `yf.download(ticker, period="10y", interval="1d")`, cache em parquet.
- **Intraday** (`engine/intraday_data_source.py::YFinanceIntradaySource`): `yf.download(ticker, period="60d", interval="5m")`, sempre busca fresco (sem servir cache como se fosse atual).

## 2. Qual fonte fornece o "WIN"

**Nenhuma fonte real do contrato futuro WIN.** O ticker usado é `^BVSP` (Ibovespa à vista) como substituto (`engine/data_source.py:61`, `TICKERS["win"] = "^BVSP"`). Isso é documentado extensivamente no próprio código desde 2026-11-30.

## 3. Os dados são reais ou atrasados?

São **dados reais de um instrumento diferente** (Ibovespa à vista, não o contrato futuro), classificados estruturalmente como `DataStatus.PROXY` (`engine/data_provenance.py::classificar_fonte_win_atual()` — sempre retorna `PROXY`, nunca `REAL`/`DELAYED`, garantido por teste que inspeciona o próprio código-fonte do módulo). Não há atraso adicional de "delay" proposital — o atraso observado (~20min) é estrutural do próprio yfinance intraday, já documentado em auditoria anterior.

## 4. Como foi feita a "integração" (o que mudou nesta missão)

Nada mudou na fonte de dados em si (continua inacessível uma fonte real, ver seção 8). O que foi fechado/reforçado:
- **Normalização defensiva de ordem/duplicatas** (`engine/price_sanity.py::normalizar_ordem_e_duplicatas`, novo): antes, o sanity-check de salto (`validar_candles_ohlc`, usa `df.tail(janela_salto)`) dependia implicitamente de o yfinance sempre devolver candles ordenados e sem duplicata, sem nenhuma garantia defensiva própria. Agora qualquer candle duplicado é removido (mantendo a ocorrência mais recente) e o índice é reordenado antes de qualquer validação. Aplicado nos 2 loaders (intraday e diário).
- **Pesquisa de referência cruzada independente** (seção 7 do pedido): investigada e **não resolvida** — ver seção 8.

## 5. Arquivos modificados

- `engine/price_sanity.py` — nova função `normalizar_ordem_e_duplicatas`.
- `engine/intraday_data_source.py` — chama a normalização antes de `validar_candles_ohlc`.
- `engine/data_source.py` — idem, nos 2 pontos de carga (cache e fresh download), para os 6 tickers.
- `tests/test_intraday_data_source.py`, `tests/test_data_source.py` — 3 testes novos (dedup/reordenação intraday e diário).
- Commits: `7bf6fa2` (worktree) → merge `a0351bf` em `master`, enviado ao `origin`.

## 6. Testes executados e resultados

- **244 testes passando, 0 falha** (241 pré-existentes + 3 novos), sem regressão.
- Cobertura já validada em missões anteriores (não repetida aqui, só reconfirmada por leitura de código): conexão/reconexão (try/except genérico em `tick()`, `engine/paper_trading_engine.py:566`, cobre qualquer falha de rede/timeout do yfinance, logada como `erro_dados`), interrupção/recuperação (replay candle-a-candle validado no incidente de 2026-12-01 e em `tests/test_paper_trading_engine.py::test_gap_multiplo_com_stop_em_barra_antiga_fecha_na_barra_correta`), dados atrasados/duplicados (ver seção 4 e testes novos), proxy nunca libera operação (`tests/test_paper_trading_engine.py::test_entrada_bloqueada_quando_fonte_de_dados_e_proxy`, e confirmado ao vivo em produção em 2026-12-01/02 — sinais reais bloqueados).
- Validações do pedido NÃO aplicáveis hoje (documentado, não implementado com dado fictício):
  - **Identificação de contrato vigente / mudança de vencimento**: não existe contrato real (é índice à vista, sem código de contrato nem vencimento). Implementar isso exigiria inventar um "contrato simulado" — proibido explicitamente pelo próprio pedido ("não invente dado sintético").
  - **Comparação com segunda referência independente**: pesquisado meia hora, inclusive teste empírico direto (`curl` contra `brapi.dev/api/quote/^BVSP`) — resultado real: **exige token mesmo para o índice** ("sem chave, você pode testar com PETR4, MGLU3, VALE3 e ITUB4" — não com `^BVSP`). Nenhuma fonte gratuita, sem autenticação e confiável foi encontrada para cross-check do Ibovespa. **Não implementado** — ver seção 8.

## 7. Monitoramento visual (seção 6 do pedido)

Já existe, desde a missão de redesign de 2026-12-01 (`dashboard/theme.py`, `dashboard/app.py`):
- Badge de `DataStatus` (REAL/DELAYED/STALE/PROXY/UNAVAILABLE) sempre visível, com aviso explícito quando `PROXY` bloqueia entradas (`dashboard/app.py:261-265`).
- Painel de "Saúde do motor" (`health_check()`): atraso desde o último candle, alerta de atraso, contagem de eventos recentes por tipo (inclui `atualizacao_mercado`="candles processados" e `erro_dados`="desconexões", nos últimos 50 eventos — ver limitação na seção 8).
- Motivo de bloqueio operacional: já exposto via evento `entrada_bloqueada` (texto explícito, ex: "fonte de dados do WIN é PROXY — bloqueado por segurança de dados"), contado no "LIVE QUANT DESK" (`dashboard/live_quant_desk.py:378`).

Não foi necessário implementar nada novo aqui — o que o pedido lista já está coberto, com uma ressalva de granularidade (ver seção 8).

## 9. Observabilidade operacional (implementado em 2026-12-03)

Módulo novo `engine/observability.py`, 100% read-only (nunca chama `tick()`, só lê `ler_eventos()`/`ler_trades()` públicos + `logs/sync_streamlit.log`):

- **`calcular_resumo_operacional()`**: deriva ticks totais/com sucesso/com falha + horário e idade do último tick (via `logs/sync_streamlit.log` — necessário porque nem todo tick real deixa evento em `events.jsonl`, ex: quando o candle mais recente ainda é o mesmo do tick anterior); desconexões vs. dados rejeitados pelo sanity-check (distinguidos pelo texto real da mensagem de erro); reconexões (evento `erro_dados` seguido de qualquer evento normal); candles novos (via `atualizacao_mercado`) e estimativa via gaps (parsing do template fixo de `gap_de_candles_detectado`, documentado como aproximação textual, não contador estruturado); sinais identificados/aprovados/bloqueados com o motivo real preservado (nunca uma categoria inventada); trades simulados, stops executados, alvos atingidos (0 hoje — esperado, a estratégia atual não tem alvo formal, documentado como característica real, não lacuna).
- **`classificar_estado_feed()`**: os 6 estados nominais pedidos (`mercado_fechado`/`motor_parado`/`fonte_desconectada`/`dados_atrasados`/`processando_normalmente`/`sem_informacao`), com ordem de precedência explícita — nunca classifica período sem informação como operacional.
- Exposto no dashboard (aba "Paper Trading Intraday", novo expander "Observabilidade operacional").
- 20 testes novos, 264 passando no total (242 pré-existentes + 3 da missão anterior + 20 novos — números cumulativos de todas as sessões), 0 regressão. `AppTest` confirma que o dashboard carrega sem exceção com a mudança.
- **Métricas deliberadamente NÃO implementadas** (documentado, não estimado): "tempo médio de processamento por ciclo" (o motor não registra timestamp de início/fim de cada tick — instrumentar isso exigiria tocar `tick()`, fora do escopo read-only desta missão) e "candles pendentes em tempo real" (exigiria uma chamada de rede ao vivo só para exibir o dashboard, o que foi deliberadamente evitado).

## 10. Re-validação das tarefas do Windows (2026-12-03, sem alteração adicional)

Confirmado via `Get-ScheduledTask`/`Get-ScheduledTaskInfo`, sem tocar em nada que já estava correto:
- `WinQuantLab-ModoSombra`: `State=Ready`, `LastTaskResult=0`, última execução 02/12 18:30, próxima 03/12 18:30, 0 execuções perdidas.
- `WinQuantLab-PaperTradingIntraday`: `State=Ready`, `LastTaskResult=0`, última execução 03/12 11:40, próxima 03/12 11:45, 0 execuções perdidas.
- Ambas com `WakeToRun=True`, `DisallowStartIfOnBatteries=False`, `StopIfGoingOnBatteries=False` (configuração aplicada em 2026-12-02, confirmada intacta).
- `LIDACTION` (fechar tampa) confirmado ainda em `0` (não fazer nada) em AC e bateria.
- **Ressalva honesta pedida explicitamente pelo Rodrigo**: "não presumir que WakeToRun garante retomada em qualquer condição física ou de energia" — de fato não garante. `WakeToRun` depende de suporte de firmware/BIOS para timer de despertar (a maioria dos notebooks modernos tem, mas não é universal) e não resolve: bateria completamente descarregada, desligamento físico, ou um reinício forçado pelo Windows Update no meio do pregão. Essas situações continuam dependendo do replay candle-a-candle (já validado) para reconciliar o estado na volta — não há proteção adicional contra a falha de energia/hardware em si.

## 8. Limitações que ainda existem

1. **Nenhuma fonte real, gratuita e automatizável de dado intraday do WIN existe hoje** (reconfirmado, não é notícia nova desde 2026-11-30): yfinance/TradingView/Investing.com descartados (sem cobertura ou proibido por termos de uso), B3 oficial só manual, BRAPI.dev só diário e exige cadastro/API key, Nelogica/corretora exigem conexão banida pela regra de segurança.
2. **Comparação com referência independente (seção 7) permanece não resolvida** — reconfirmado em 2026-12-03 com teste empírico direto e fresco (`curl` contra `brapi.dev/api/quote/^BVSP` → exige token; `economia.awesomeapi.com.br/last/IBOV` → índice não suportado, API é focada em moeda/cripto). Nenhuma fonte gratuita, sem autenticação e confiável foi encontrada nas duas tentativas (2026-12-02 e 2026-12-03). Isto é uma limitação externa real, não falta de esforço.
3. ~~Contadores de "candles processados"/"desconexões" eram só uma janela rolante de 50 eventos~~ — **resolvido em 2026-12-03** via `engine/observability.py`, que escaneia o histórico completo de eventos/trades/log do scheduler (não mais limitado a uma janela rolante). Ver seção 9.
4. **Suspensão do notebook (seção 9 da missão original)**: resolvida pelo orquestrador — `LIDACTION` (fechar tampa) ajustado para "não fazer nada" em AC e bateria, e as 2 tarefas agendadas tiveram `DisallowStartIfOnBatteries`/`StopIfGoingOnBatteries` desligados e `WakeToRun` ativado — tudo sem precisar de admin, reconfirmado intacto em 2026-12-03 (ver seção 10). A recuperação sem trade retroativo/sinal duplicado e com reconstrução de histórico antes de voltar a operar já estava validada no incidente de 2026-12-01 (replay candle-a-candle, idempotente). Ressalva real: `WakeToRun` não cobre falta de energia/hardware (ver seção 10).
5. **"Tempo médio de processamento por ciclo" e "candles pendentes em tempo real" não são instrumentados** (ver seção 9) — decisão deliberada de manter o módulo de observabilidade 100% read-only nesta missão, não uma lacuna escondida.

## CRITÉRIO DE CONCLUSÃO (explícito, conforme pedido)

**O WIN continua classificado como `PROXY`, nunca `REAL`.** A trava que bloqueia novas entradas de paper trading enquanto o status não for `REAL`/`DELAYED` continua ativa e funcionando (confirmado ao vivo: 5+ sinais de qualidade bloqueados em 2026-12-01/02). **Isto não é uma falha — é o sistema funcionando exatamente como projetado.** Não foi removida, afrouxada, nem contornada nenhuma trava de segurança para fazer o laboratório "parecer" operando com dado real.

**O laboratório NÃO está apto a operar com WIN real hoje — e essa limitação é externa ao código, não um problema de engenharia pendente.** Para que o status um dia passe a `REAL`, falta uma decisão humana entre as únicas duas vias tecnicamente viáveis encontradas:
- (a) Contratar um provedor comercial de dados de futuros B3 (ex: Nelogica Data Solution, Cedro, Comdinheiro, CQG) — custo e processo comercial fora do alcance deste agente; ou
- (b) Reconsiderar explicitamente a regra de segurança atual que bane qualquer conexão com corretora/MT5, especificamente para uso **só-leitura de cotação** (nunca execução) — hoje vetada por decisão prévia do próprio Rodrigo.

Enquanto nenhuma das duas for decidida e executada, o laboratório permanece exatamente onde deveria estar: 100% paper trading, dados `PROXY` claramente identificados em todo lugar visível, e novas entradas estruturalmente bloqueadas.
