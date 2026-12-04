---
tipo: decisão
data: 2026-12-04
status: aceita
tags: [decisão-relevante, avaliação, r1, consulta, c22]
---

# A consulta da bateria é o nome do item seguido da especificação

## Contexto

O primeiro ensaio do arnês nacional, só com o E5 e o BM25 na partição de
ajuste, deu Recall\@10 perto de zero nos dois métodos. Na investigação da
causa, quatro itens foram inspecionados à mão, sem registro do texto real.
Duas das quatro consultas estavam cortadas: uma começava pela especificação,
sem o nome do produto, e a outra tinha só a cor.

A causa está na montagem da consulta. No relatório de cotação, cada item tem
um nome, no título do bloco, e a especificação, na coluna "Descrição". O
leitor do relatório guarda os dois campos separados, e a avaliação usava só a
especificação. Em 103 das 231 consultas, o nome não aparece nela.

O texto da consulta muda o que o R1 mede, por isso a escolha foi ao autor.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Nome seguido da especificação | É o item como a servidora o lê no relatório | Muda as consultas já codificadas, que precisam ser refeitas |
| B. Só a especificação | Nada muda | Uma consulta em cada duas perde o nome do produto, e há consulta só com a cor |
| C. Só o nome | Consulta curta, parecida com a busca por palavra | Perde capacidade, medida e material, que separam itens parecidos |

## Decisão

**Escolhida: A.** Decidida pelo autor em 04/12/2026, antes da medição.

O nome entra antes da especificação, separado por um espaço, quando ainda não
aparece nela. Se a especificação já contém o nome, a consulta fica como está.

## Justificativa

A consulta tem de ser o item demandado, e o item demandado tem nome e
especificação. Sem o nome, uma consulta como a que ficou só com a cor não
descreve produto nenhum, e nenhum método poderia acertá-la.

A escolha não foi feita pelo número, mas o número mostra o tamanho do efeito.
Na partição de ajuste, com nome e especificação, o Recall\@10 do E5 passou de
0,017 para 0,046, e o do BM25 de 0,016 para 0,027. A partição de medição não
foi tocada.

O espaço é o separador porque o BM25 do protocolo separa palavras por espaço e
não tira pontuação: com dois-pontos, o nome viraria uma palavra diferente da
que aparece nas descrições públicas.

## Consequência

- O carregador da avaliação passa a montar a consulta com os dois campos. Isso
  vale para o arnês atual e para o nacional.
- O arquivo das 231 consultas é regerado, e as consultas de cada modelo são
  codificadas de novo. Os vetores das descrições públicas não mudam.
- O texto da metodologia diz como a consulta é montada.

## Critério de revisão

Reabrir se a sessão com a servidora (C5) mostrar que ela busca por outro texto,
por exemplo só pelo nome.

## Backlinks

- [[2026-12-03-execucao-da-bateria]]
- [[2026-11-24-limiares-de-aceitacao-r1-r2]]
- [[../sessões/2026-12-03]]
