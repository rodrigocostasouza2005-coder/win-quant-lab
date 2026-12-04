# Pesquisa — Histórico intraday mais profundo para validação (Etapa 5)

Missão "Integração do Monte Carlo Intraday v3", 2026-12-04. **Nenhuma fonte foi implementada ou contratada** — isto é só pesquisa comparativa, conforme pedido explicitamente ("Não implementar uma nova fonte sem autorização").

## Por que isso é uma pergunta diferente da pesquisa de ontem

A pesquisa de 2026-12-02/03 (`docs/pesquisa_fornecedores_market_data_win_2026-12-03.md`, `docs/pesquisa_acesso_gratuito_genial_nelogica_2026-12-03.md`) respondeu "como obter dado **em tempo real** do WIN para o paper trading ao vivo" — concluiu que não há opção gratuita, e as pagas (Cedro, Nelogica, B3 UP2DATA) exigem assinatura mensal e/ou conexão de corretora.

Esta pergunta é diferente: "como obter **mais profundidade histórica** (anos, não ~60-90 dias) para validar estratégias em backtest/Monte Carlo" — não precisa ser tempo real, só precisa ser real (não `^BVSP` como proxy) e cobrir vários anos.

## Achado principal: PortaraCQG — compra única, não assinatura

| Item | Detalhe |
|---|---|
| **Cobertura** | 16 de maio de 2008 até hoje (~17 anos) |
| **Granularidade** | 1 minuto (CSV, OHLCV), personalizável para 5/15/30min, horário |
| **Preço** | **US$ 220, compra única** (não mensalidade) — confirmado na página oficial |
| **Licença** | Permite pesquisa, backtest, treino de modelo e trading — **proíbe só** revender/redistribuir o dado como serviço a terceiros |
| **Entrega** | Arquivo CSV, ~24h após pagamento |
| **Fonte** | [portaracqg.com/futures/int/win](https://portaracqg.com/futures/int/win), licença em [portaracqg.com/license](https://portaracqg.com/license/) |

Isso é **ordens de magnitude mais barato** que qualquer opção de tempo real já pesquisada (B3 UP2DATA: R$1.547/mês recorrente; Cedro/Nelogica: preço não público, mas invariavelmente recorrente) — porque é histórico puro, sem feed ao vivo. Resolveria especificamente o gap "validação formal no horizonte intraday" (hoje limitado a ~60-90 dias via yfinance, insuficiente mesmo pros critérios mais básicos de amostra — ver `docs/missao_capital_pequeno_2026-12-03.md`).

**O que isso NÃO resolve**: paper trading ao vivo continua precisando de uma fonte em tempo real separada — essa pesquisa de ontem permanece válida e inalterada.

## Outras opções consideradas

| Fonte | Veredito |
|---|---|
| **B3 oficial (dados.b3.com.br)** | Gratuita, mas só download manual por período — inviável para baixar anos de dado de 1 minuto de forma prática (confirmado ontem). |
| **Corretoras (export de histórico na plataforma)** | Mencionado como possível, mas tipicamente restrito a 2-3 anos e preso à conta daquela corretora — não é um arquivo portável independente. |
| **Kibot, FirstRateData** | Focados em mercado americano — não confirmei cobertura de WIN/B3 especificamente; não investigado a fundo (fora do escopo desta missão, ficaria como pesquisa futura se o Portara não for satisfatório). |

## Recomendação

Se o Rodrigo quiser aumentar a profundidade histórica da validação (backtest diário E intraday, incluindo o Monte Carlo bar-a-barra — mais anos = mais episódios de regime reais, resolvendo diretamente a limitação quantificada na auditoria estatística desta mesma missão), **o Portara é a opção mais barata e menos arriscada encontrada**: compra única de ~US$220, sem compromisso recorrente, licença compatível com o uso pretendido (pesquisa interna, não revenda).

**Pendência explícita**: esta é uma decisão de custo e autorização que cabe ao Rodrigo — nenhuma compra foi feita, nenhum dado foi baixado.
