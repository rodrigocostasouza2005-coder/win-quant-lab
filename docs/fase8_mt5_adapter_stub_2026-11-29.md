# Fase 8 — Camada de preparação MT5 (esqueleto, sem conectar)

Data: 2026-11-29
Base: `docs/roadmap_autonomia_2026-11-29.md` (seção 2, item 8; seção 5, "Fase 8").

---

## 1. O que foi construído

- `engine/execution_interface.py`:
  - `OrderExecutionInterface` (Protocol) — contrato comum:
    `abrir_posicao`, `avaliar_e_fechar_se_necessario`, `posicao_aberta`.
  - `SimulationExecutionAdapter` — **único adapter funcional**, encapsula
    `engine.position_manager` + `engine.execution.simular_fechamento`
    (Fases 2-3) atrás do contrato, sem duplicar nenhuma lógica.
  - `MT5ExecutionAdapter` — **esqueleto puro**. Todos os 3 métodos
    levantam `NotImplementedError` explicitamente. Não importa
    `MetaTrader5` nem nenhuma lib de corretora, não abre conexão, não
    tem credencial.
- `tests/test_execution_interface.py` — 6 testes, incluindo verificação
  literal de que o código-fonte de `MT5ExecutionAdapter` não contém
  `import MetaTrader5` nem `mt5.initialize` (prova textual, não só
  comportamental).

105 testes passam no total (99 anteriores + 6 novos).

`MarketDataInterface` (a outra abstração citada no item 8 do roadmap) já
foi construída na Fase 0 (`engine/data_source.py`) — não repetida aqui.

---

## 2. Por que isto é seguro e dentro do permitido

Restrição explícita do Rodrigo: "Não conecte contas reais. Não envie
ordens. Não habilite execução live. Não utilize dinheiro real. Não
exponha credenciais." `MT5ExecutionAdapter` não viola nenhuma dessas —
ele literalmente não faz nada além de levantar uma exceção nomeando a
própria limitação. O único adapter que executa de verdade
(`SimulationExecutionAdapter`) continua 100% em simulação, reusando
exatamente a lógica já auditada das Fases 2-3.

---

## 3. O que falta para uma conexão MT5 real (deliberadamente não feito)

Citado no roadmap (seção 8) e não implementado aqui, de propósito:
reconexão automática, detecção de ordem duplicada, divergência de
posição entre o que o projeto pensa que tem aberto e o que a corretora
realmente tem, perda de conexão, execução parcial, estado desconhecido,
conversão de P&L em pontos de índice para valor financeiro por contrato
real (ver limitação já documentada desde a Fase 0+1 — `CUSTO_FIXO_PONTOS`
está em pontos de `^BVSP`, não em R$/contrato WIN real), rolagem de
contrato futuro. Nenhum desses é código "quase pronto, só falta
conectar" — são decisões de design que exigiriam uma conta demo/real
real para desenvolver e testar com segurança.

---

## 4. Resumo

Camada de preparação para execução (Fase 8) entregue como esqueleto
testado: `OrderExecutionInterface` formaliza o contrato,
`SimulationExecutionAdapter` reusa 100% da lógica já validada em modo
simulação, `MT5ExecutionAdapter` existe só como lembrete estrutural de
quais métodos uma integração real precisaria — garantidamente incapaz
de executar qualquer coisa (testado inclusive por inspeção literal do
código-fonte). Nenhuma conexão real, nenhuma credencial, nenhuma ordem.
