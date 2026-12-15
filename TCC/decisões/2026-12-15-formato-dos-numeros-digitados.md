---
tipo: decisão
data: 2026-12-15
status: aceita
tags: [d12, triagem, cadastro, rf42, rf23, preço-esperado, decisão-relevante]
---

# Números digitados no formato brasileiro, com recusa do que for ambíguo

## Contexto

A D12 estava aberta desde 06/11. Ela pergunta como o sistema lê o preço
esperado que a servidora digita na triagem. O leitor atual aceita ponto ou
vírgula como separador decimal e nada mais. Com isso, `1.500` vira 1,5 sem
aviso, e `1.234,50` conta como sem preço. Depois de atualizar a página, o campo
devolve o valor com ponto: quem digitou `27,00` passa a ver `27.00`.

A D12 esperava o roteiro da sessão C5, que diria se o preço esperado seria
digitado no sistema. A tela de cadastro (RF42), decidida em 15/12, antecipou a
pergunta: em janeiro a servidora digita a quantidade de cada item e o preço
esperado na triagem. O preço esperado entra na ordenação dos candidatos (RF23),
então um erro de leitura muda a ordem que ela vê. A revisão independente do
cadastro achou o mesmo defeito na quantidade: `10.000` era lido como 10.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| Formato brasileiro, recusando o ambíguo | Lê como ela escreve: `1.500` é 1500, `1.234,50` é 1234,50 e `1,5` é 1,5. O que não fecha com o formato, como `1.5` ou `27.00`, é recusado com mensagem, em vez de lido errado | Um leitor novo, com testes, antes de janeiro |
| Só vírgula, sem ponto nenhum | Mais simples, sem ambiguidade | Recusa `1.500`, que é como ela escreve milhar |
| Manter como está | Nenhum código | `1.500` continua virando 1,5 em silêncio, no preço e na quantidade |

## Decisão

**Escolhida:** formato brasileiro, com recusa do que for ambíguo. Decidido pelo
autor em 15/12.

## Justificativa

O defeito do leitor atual não é recusar demais, é aceitar errado sem avisar. Um
preço esperado mil vezes menor muda a faixa de comparabilidade de todos os
candidatos, e quem digitou não tem como perceber. A regra escolhida troca esse
erro silencioso por uma mensagem, e só nos casos em que o número não fecha com o
formato brasileiro.

Ponto como milhar e vírgula como decimal é a convenção brasileira. A opção só
com vírgula evitaria a ambiguidade, mas recusaria também o milhar escrito do
jeito comum.

## Consequência

- **Uma só função** lê os números digitados, no preço esperado da triagem e na
  quantidade do cadastro. Ela vive no código do sistema, com testes dos casos
  acima, e a tela devolve o valor com vírgula.
- **Recusa com mensagem**, e não "sem preço" em silêncio. Para o preço
  esperado, o campo vazio continua valendo como sem preço.
- **A avaliação não muda.** Os preços esperados do R2 vêm do gabarito, já
  convertidos, e não passam por este leitor.
- **A implementação entra no trabalho da tela de cadastro (RF42)**, que já mexe
  nos dois campos.

## Critério de revisão

- O ensaio mostrar que ela digita de um jeito que a regra recusa com frequência,
  como o ponto decimal copiado de outro sistema.
- Aparecer um campo numérico novo que precise de outra regra, como percentual.

## Backlinks

- [[2026-12-15-endurecimento-e-cadastro-para-o-teste-de-campo]]
- [[2026-12-15-reescrita-da-busca]]
- `docs/tasks/backlog.md`, D12
