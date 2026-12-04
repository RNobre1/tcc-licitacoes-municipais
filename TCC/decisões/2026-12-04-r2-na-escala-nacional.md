---
tipo: decisão
data: 2026-12-04
status: aceita
tags: [decisão-relevante, avaliação, r2, empates, c21]
---

# No R2 nacional, os empates da linha de base só-preço entram por valor esperado

## Contexto

Pela C17, a linha de base só-preço do R2 sorteia de novo a ordem dentro de
cada grupo de preço igual, em cada um dos 200 sorteios de ruído de cada item.
Na escala nacional, isso significa reordenar o espaço de busca inteiro, cerca
de 14,5 milhões de itens, 200 vezes por item. Não roda nesse volume.

Qualquer saída muda o estimador, embora não o que se estima. Por isso a
escolha foi ao autor.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Valor esperado exato sobre as ordens empatadas | Igual ao que o R1 já faz desde a C17. Sem semente e sem ruído de amostragem | Troca o sorteio por uma conta, e a conta precisa de conferência |
| B. Sorteio só dentro do grupo empatado na fronteira do 10º lugar | Mais perto do procedimento atual | Mantém o ruído de amostragem e uma semente a mais |

## Decisão

**Escolhida: A.** Decidida pelo autor em 04/12/2026, antes da medição.

Os 200 sorteios de ruído da âncora continuam. Muda só o desempate da linha de
base só-preço: dentro de cada sorteio, o Recall\@10 dela é o valor esperado
sobre todas as ordens dos grupos de distância igual, como no R1.

## Justificativa

O valor esperado já é a regra do R1, e foi conferido por enumeração exaustiva
na revisão da C17. Usá-lo também aqui deixa uma regra só para os empates da
avaliação, sem parâmetro novo.

Sem empate, as duas opções dão o mesmo número. Com empate, o sorteio estima o
que a conta dá exatamente.

## Consequência

- O arnês nacional ganha o R2, com a linha de base só-preço calculada por
  grupos de distância igual a cada sorteio.
- O lado do sistema não muda: o RF23 reordena os 20 primeiros do finalista,
  com o desempate final sorteado, como na C17.
- A partição fácil/difícil já usava o valor esperado e fica como estava.
- O arnês atual passa a usar a mesma conta, para haver uma regra só. O R2 dele
  muda de número para a mesma semente, porque o sorteio da linha de base saiu
  da sequência aleatória. Isso não muda o que se estima, e o R2 ainda não foi
  medido em dado real.
- A equivalência com o arnês atual é conferida em dados pequenos, onde os dois
  rodam, e passa a ser exata.
- Na partição de ajuste, o arnês nacional calcula o R2 de todos os modelos
  candidatos, porque o finalista só se conhece depois do R1. O custo medido é
  de cerca de 18 ms por item e por modelo, com 200 sorteios. Na medição, só o
  finalista roda.

## Critério de revisão

Reabrir se a conferência mostrar diferença entre o valor esperado e a média
dos sorteios maior que o erro de amostragem dos 200 sorteios.

## Backlinks

- [[2026-11-26-empates-na-avaliacao]]
- [[2026-11-24-limiares-de-aceitacao-r1-r2]]
- [[2026-12-03-execucao-da-bateria]]
