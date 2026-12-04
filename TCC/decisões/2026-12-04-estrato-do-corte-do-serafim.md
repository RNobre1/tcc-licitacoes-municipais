---
tipo: decisão
data: 2026-12-04
status: aceita
tags: [decisão-relevante, avaliação, r1, serafim, bateria]
---

# O R1 é estratificado por consulta, conforme o corte do Serafim

## Contexto

O Serafim corta a entrada em 128 tokens. A decisão de 03/12 manteve o corte e
mandou declará-lo com o R1 estratificado por comprimento, mas não definiu o
estrato. O corte atinge 7,7% dos itens relevantes e 1 das 231 consultas.

O estrato muda o que se relata sobre o R1, por isso a escolha foi ao autor.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Por consulta: itens com algum relevante acima de 128 tokens contra os demais | Usa a métrica do R1 como está, só repartida | O item com vários relevantes entra inteiro num estrato, mesmo que só um deles seja cortado |
| B. Por item relevante: acerto de cada relevante, separado pelo comprimento dele | Isola melhor o efeito do corte | Pede uma métrica nova, por relevante, com tratamento próprio de empates |

## Decisão

**Escolhida: A.** Decidida pelo autor em 04/12/2026, antes da medição.

O comprimento é contado com o tokenizador do Serafim, sobre a descrição de
cada relevante, sem o limite de 128. O Recall\@10 de todos os modelos é
relatado nos dois estratos.

## Justificativa

A opção A não cria métrica nova e reaproveita os valores por item que o R1 já
calcula. Se o corte pesar, o Serafim cai no estrato longo e os outros modelos
não caem.

## Consequência

- O arnês nacional grava o Recall\@10 de cada item e o estrato dele, e relata
  os dois estratos por modelo.
- A estratificação é descritiva. O critério de aceite do R1 continua o da C11.

## Critério de revisão

A decisão de 03/12 já prevê: se a estratificação mostrar que o corte explica a
diferença entre os modelos, a configuração do Serafim é reavaliada.

## Backlinks

- [[2026-12-03-execucao-da-bateria]]
- [[2026-12-03-modelos-da-bateria]]
