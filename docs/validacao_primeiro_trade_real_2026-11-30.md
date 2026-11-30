# Validação completa do primeiro trade real (ciclo de vida, matemática, operação)

Data: 2026-11-30, ~15h00 UTC

Continuação de `docs/bug_registro_trade_incompleto_2026-11-30.md` —
checklist completo pedido pelo Rodrigo após os 2 primeiros bugs
encontrados.

---

## 1-2. Correção finalizada + ciclo de vida completo validado

Além dos 2 campos já corrigidos (`tamanho_fracao_capital`,
`data_entrada` com timestamp completo), auditoria adicional encontrou
e corrigiu um **3º bug da mesma natureza**: `data_saida` usava
`datetime.now()` (o instante em que o *tick* processou o fechamento),
não o timestamp do **candle que efetivamente disparou** o stop/tempo
máximo/fechamento de pregão. Como o yfinance tem ~20min de atraso
estrutural (medido na auditoria anterior), isso deixava `data_saida`
sistematicamente atrasada em relação ao evento real de mercado —
quebrando a quebra "por horário" do analytics para saídas, de forma
simétrica ao bug já corrigido do lado da entrada.

**Corrigido com distinção deliberada**: eventos de MERCADO (stop,
tempo_maximo, fechamento_pregao) agora usam o timestamp do candle que
disparou o fechamento. Eventos OPERACIONAIS (kill_switch_acionado,
encerramento_manual_sessao) continuam usando `datetime.now()` —
corretamente, porque são decididos por quem opera o sistema, não pelo
mercado. 6 testes novos provam os 4 caminhos de saída (stop, tempo
máximo, fechamento de pregão, kill switch, encerramento manual) + que
o analytics consegue usar os horários reais de entrada E saída
(diferentes entre si quando a posição dura mais de 1 candle).

## 3. Reconstrução matemática independente — confirmado, diferença zero

Recalculado o resultado do trade real a partir dos campos brutos
(preço de entrada/saída, direção, custo, slippage) usando
`simular_fechamento` com o tamanho de risco conhecido (1% fixo,
`RiskAgent` não mudou nesta sessão) — **diferença entre o valor
recalculado e o persistido: 0,0**. O trade real está matematicamente
correto.

## 4. Analytics com horário real de entrada E saída — confirmado

`resumo_por_horario` agora recebe `data_entrada`/`data_saida`
completos para qualquer trade a partir deste commit (o trade real já
gravado antes do fix continua incompleto — decisão documentada de não
reescrever dado histórico).

## 5. Persistência, idempotência, recuperação — confirmado com dado real

Estado recarregado do disco 2x (simulando reinício do processo):
posição, capital e contagem de trades idênticos nas 2 leituras.

## 6. Não duplica trade, não reabre indevidamente — confirmado com tick real

Com a sessão pausada (`pausar_novas_entradas`, ativado antes desta
auditoria) e a posição já fechada, rodei **1 tick real** (rede real,
não simulado): processou um candle novo de verdade, mas **não** abriu
posição nova (sessão pausada) e **não** duplicou o trade já registrado
(continua 1 trade no log). Confirma as 2 garantias simultaneamente,
contra o sistema real, não só contra fixture sintética.

## 7. Testes

6 testes novos (44 no total em `test_paper_trading_engine.py`, 206 no
projeto). Todos passam, zero regressão.

## 8. Auditoria de fonte de dados: proxy confirmado, achado em aberto

Confirmado: o ticker usado é `^BVSP` (`TICKERS["win"]`) — o proxy já
documentado extensivamente, nunca o contrato futuro WIN real. O preço
de entrada do trade real (177942,296875) foi lido do fechamento do
candle das 10h45 **no momento em que o tick rodou** (14h00:11 UTC,
log real) — não fabricado.

**Achado em aberto, não escondido**: re-buscando AGORA (horas depois)
o mesmo candle histórico (10h45), o valor de `Close` retornado pelo
yfinance é **diferente** do que foi usado na hora (`High`/`Low`
também mudaram ligeiramente). Isso sugere que o yfinance pode
**revisar/atualizar retroativamente** os valores de candles intraday
recentes conforme mais dados chegam — uma característica adicional da
fonte gratuita, distinta do atraso de ~20min já medido. **Não é um
bug de look-ahead** (o motor só usa o dado disponível no momento do
tick, nunca um valor futuro) — é uma questão de **estabilidade do
dado histórico** para fins de auditoria posterior (reconstruir "o que
a fonte mostrava às 14h00:11" pode não ser mais possível depois).
Registrado como limitação conhecida, não investigado a fundo agora
(fora do escopo imediato) — fica para investigação futura se precisar
reconciliar preços retroativamente.

---

## Resumo

Ciclo de vida completo do primeiro trade real validado: sinal →
aprovação → entrada → execução → gestão → stop → saída → custos → P&L
— cada etapa confirmada matematicamente (recálculo independente,
diferença zero) e operacionalmente (persistência, idempotência,
não-duplicação, todas testadas contra o sistema real, não só
fixtures). 3 bugs reais encontrados e corrigidos nesse processo (2
campos ausentes no registro de trade + 1 inconsistência de
timestamp). 1 achado em aberto, honestamente documentado, não
escondido: possível revisão retroativa de candles intraday pelo
yfinance.
