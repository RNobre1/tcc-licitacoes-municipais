---
tipo: decisão
data: 2026-12-03
status: aceita
tags: [decisão, bateria, c20, avaliação, busca-exata, bm25, serafim]
---

# A bateria usa busca exata em numpy e uma réplica vetorizada do BM25

## Contexto

A coleta nacional terminou em 03/12. Agora cada uma das 231 consultas tem um
conjunto candidato de cerca de 14,5 milhões de itens. Há só três conjuntos,
um por data de pesquisa.

Dois pontos da C20 ficaram abertos, e os dois mudam como o R1 é medido:
- (1) como fazer a busca semântica nesse volume;
- (3) qual BM25 usar.

Também faltava decidir o comprimento de entrada do Serafim, cujo corte em 128
tokens a decisão dos modelos mandou medir antes da rodada.

As medidas e as fontes estão em
`docs/pesquisas/execucao-da-bateria-busca-exata-e-bm25.md`.

## Opções consideradas

| Ponto | Opção | Prós | Contras |
|---|---|---|---|
| (1) | A. Busca exata em numpy, um vetor por descrição distinta | ~1 min por modelo. Os quatro modelos cabem no disco, com ~122 GB de 158 GiB. Deu o mesmo resultado do Qdrant exato, salvo empate na 20ª posição. Isola o modelo da aproximação do índice | Não passa pelo caminho de produção |
| (1) | B. Uma coleção do Qdrant por modelo | Mede pelo caminho do sistema | ~56 GB por coleção, então as quatro não cabem. Um modelo por vez, com ~44 GB varridos por consulta |
| (3) | A. Réplica vetorizada do BM25Okapi atual | Mantém o protocolo da C11. Já tem o `scipy` no ambiente | Código próprio, que pede contraprova contra o `rank_bm25` |
| (3) | B. Biblioteca BM25S | Publicada e testada contra o Lucene | Dependência nova. A variante muda um pouco. A memória em 14,5 milhões não foi medida |
| (3) | C. Pyserini, sobre o Lucene | Referência da área | Java e preparo pesado. O analisador difere do protocolo |
| Serafim | A. Manter 128 tokens | É o modelo como publicado | Corta 7,7% dos itens do gabarito |
| Serafim | B. Subir para 512 | Não corta | Usa o modelo fora da configuração publicada |

## Decisão

**Escolhidas: (1) A, (3) A e Serafim A.** Decididas pelo autor em 03/12/2026.

## Justificativa

O BM25 atual não cabe na memória. O `rank_bm25` usa 1,55 GiB por milhão de
itens; em 14,5 milhões, seriam ~22 GiB, contra 16 GiB no Mac.

A variante do BM25 pesa pouco. O estudo de Kamphuis e colegas (2020), lido em
parte, não achou diferença significativa entre oito variantes. A réplica é a
opção que menos muda e preserva o que já foi registrado.

A busca exata em numpy coincide com a busca exata do sistema até o
desempate. Já a busca aproximada mede pior: no Pyserini (2021), o índice
aproximado perde um pouco de eficácia frente à força bruta. Com a busca
exata, a bateria compara os modelos, e não os índices.

O corte do Serafim é pequeno. Atinge 1 das 231 consultas e 7,7% dos itens
relevantes, e fica declarado, com o R1 estratificado por comprimento.

## Consequência

O arnês ganha um método semântico novo. Ele lê os vetores por descrição
gravados em disco e faz o produto interno com as consultas, aplicando a
máscara de C(q). Os itens herdam a pontuação da descrição. O BM25 vira uma
matriz esparsa, calculada uma vez por data de pesquisa com a mesma fórmula do
`BM25Okapi`.

Duas contraprovas vêm antes de medir:
- as pontuações do BM25 novo contra as do `rank_bm25`, em amostras de até
  1 milhão de itens;
- os vetores do Mac contra os do Colab, por modelo, em 1.000 descrições.

O modelo vencedor entra depois no Qdrant do sistema (A7) e confirma o R1 pelo
caminho de produção. O Serafim roda com 128 tokens, e o texto declara o corte.
Os vetores ganham cópia no Google Drive do autor, para não depender da máquina
do Colab nem do Mac ligado. Isso é operação e não muda a medida.

## Critério de revisão

- BM25: se a contraprova contra o `rank_bm25` falhar, a réplica sai e o BM25S
  entra, com a troca de variante declarada.
- Serafim: se a estratificação mostrar que o corte explica a diferença entre
  os modelos, a configuração dele é reavaliada.
- Busca: se a orientação pedir a medição de todos pelo Qdrant, o ponto (1) é
  reaberto.

## Backlinks

- [[2026-12-03-modelos-da-bateria]]
- [[2026-12-01-vetores-da-bateria-no-colab]]
- [[../sessões/2026-12-03]]
