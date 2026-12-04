---
tipo: pesquisa
titulo: "Como a bateria nacional faz a busca semântica e o BM25 sobre 14,5 milhões de candidatos por consulta (C20)"
status: concluída — decidida pelo autor em 03/12/2026
criado: 2026-12-03
autor: Rafael Nobre de Souza
relacionado:
  - docs/tasks/backlog.md
  - docs/pesquisas/modelos-candidatos-bateria.md
  - TCC/decisões/2026-12-03-execucao-da-bateria.md
  - TCC/decisões/2026-12-03-modelos-da-bateria.md
  - TCC/sessões/2026-12-03.md
tags: [pesquisa, bateria, c20, busca-exata, bm25, avaliação]
---

# Busca exata e BM25 na bateria nacional

> Como ler: **\[Medida n]** é uma medição feita no Mac em 03/12/2026,
> descrita na seção 3. **\[Fonte n]** é um texto consultado pelo Consensus e
> listado na seção 4, com a parte lida indicada. Nenhuma fonte desta nota foi
> lida por inteiro. Para citar uma delas no texto do TCC, é preciso antes ler o
> texto completo.

## 1. A pergunta

A coleta nacional terminou em 03/12, com 16.408.810 itens públicos. A bateria
mede o Recall\@10 e o MRR\@20 de cada modelo contra o BM25 ajustado, nas 231
consultas do gabarito. Ficaram dois pontos abertos na C20:

- (1) a busca semântica da bateria: uma coleção do Qdrant por modelo, ou uma
  busca exata em fluxo, sobre os vetores gravados em disco;
- (3) a implementação do BM25 nesse volume.

Os dois mudam como o R1 é medido, e por isso a decisão foi ao autor.

## 2. Resumo

| Ponto | Recomendação | Por quê |
|---|---|---|
| (1) Busca semântica | Exata, em numpy, sobre vetores por descrição distinta | Cabe no disco e leva cerca de 1 min por modelo \[Medida 3]. Dá o mesmo resultado do Qdrant exato \[Medida 4]. Isola a qualidade do modelo da aproximação do índice \[Fonte 2] |
| (3) BM25 | Réplica vetorizada do BM25Okapi atual, com contraprova contra o `rank_bm25` | O `rank_bm25` não cabe na memória nesse volume \[Medida 2]. A escolha da variante não muda a eficácia de forma estatisticamente significativa \[Fonte 1]. A réplica mantém o protocolo da C11 intacto |
| Serafim | Manter o corte de 128 tokens, o da configuração publicada | O corte atinge 7,7% dos itens do gabarito \[Medida 5]. Fica como limitação declarada, com o R1 estratificado por comprimento |

## 3. Medidas

### \[Medida 1] Tamanho do conjunto candidato

O conjunto candidato C(q) é a janela de 12 meses até a data da pesquisa, nas
modalidades 6, 7 e 8. Há só três datas de pesquisa distintas no gabarito,
todas entre junho e julho de 2026, então só três conjuntos:

| Pesquisa, em ordem de data | Itens em C(q) |
|---|---|
| Primeira | 14.543.444 |
| Segunda | 14.561.487 |
| Terceira | 14.318.917 |

No primeiro conjunto, 8.883.339 descrições são distintas.

### \[Medida 2] Custo do `rank_bm25` atual

Ele é o `BM25Okapi`, reconstruído a cada consulta sobre C(q). Foi medido sobre
amostras do primeiro conjunto:

| Itens | Tokenizar | Construir | Pontuar uma consulta | Memória a mais |
|---|---|---|---|---|
| 250.000 | 0,5 s | 0,9 s | 0,1 s | 0,53 GiB |
| 1.000.000 | 2,3 s | 4,3 s | 0,3 s | 1,55 GiB |

Extrapolando de forma linear para 14,5 milhões de itens, seriam cerca de
22 GiB só para o índice, contra 16 GiB de memória no Mac. Isso não cabe, nem
com um índice por data de pesquisa.

### \[Medida 3] Busca exata

Foram usados vetores aleatórios de 768 dimensões:
- 231 consultas contra 1 milhão de vetores levaram 0,95 s de produto de
  matrizes e 2,08 s para separar os 100 primeiros;
- extrapolado para 9,93 milhões de descrições, são cerca de 30 s por modelo
  com os vetores em memória.

Cada modelo ocupa 30,5 GB em FP32. Os vetores ficam em disco e são lidos em
blocos. Somando a leitura, a ordem de grandeza é de 1 min por modelo.

No disco, o Mac tem 158 GiB livres:
- os quatro conjuntos de vetores somam cerca de 122 GB;
- a coleção atual do Qdrant tem 878.460 pontos em 3,0 GB, ou 3,4 KB por ponto;
- uma coleção por modelo, com 16,4 milhões de pontos, ocuparia cerca de 56 GB;
- quatro coleções não cabem.

### \[Medida 4] Contraprova: numpy contra o Qdrant exato

Os vetores do E5 de 37.901 pontos, os do Pará, foram tirados da coleção atual.
Para as 231 consultas, os 20 primeiros da força bruta em numpy foram
comparados com os da busca do sistema com `exact=True`, sob o mesmo filtro:
- 96,1% das consultas deram conjuntos idênticos;
- a sobreposição média foi de 0,9978;
- a diferença máxima de pontuação foi de 1,9 × 10⁻⁷.

Nas 9 consultas que divergiram, todos os itens diferentes empatam exatamente
com a pontuação da 20ª posição. A divergência é só de desempate.

### \[Medida 5] Corte do Serafim

O modelo publicado fixa 128 tokens. As posições internas vão até 512.
Contagem com o tokenizador dele:

| Conjunto | Acima de 128 tokens |
|---|---|
| Descrições públicas, amostra de 100.000 | 13,0% (mediana 35, p95 227) |
| Itens do gabarito resolvido | 35 de 452 (7,7%) |
| Consultas | 1 de 231 |

No E5, com 512 tokens, passam do limite 0,39% das descrições públicas e
nenhuma consulta.

## 4. Fontes

Consulta feita pelo Consensus em 03/12/2026, na assinatura paga do autor. O
passo zero foi conferido antes: 20 resultados, sem mensagem de cadastro.

Os metadados abaixo vêm do Consensus e da primeira página de cada texto. Eles
precisam ser conferidos na fonte primária antes de entrar no `refs.bib`.

**\[Fonte 1]** KAMPHUIS, C.; DE VRIES, A. P.; BOYTSOV, L.; LIN, J. Which BM25
do you mean? A large-scale reproducibility study of scoring variants. ECIR
2020, Lecture Notes in Computer Science. DOI 10.1007/978-3-030-45442-5_4.

- Lido: as seções 2 a 4, as variantes, os experimentos e as conclusões.
- Achado: oito variantes de BM25 sobre três coleções de notícias do TREC, com
  tokenização e pré-processamento fixos. Nem a ANOVA nem o teste de Tukey
  mostram diferença significativa entre variantes, em nenhuma coleção.
- Nota dos autores: o IDF da formulação de Robertson fica negativo quando o
  termo aparece em mais da metade dos documentos.
- Recomendação deles: preferir uma variante que evite pontuação negativa,
  embora não tenha havido ganho significativo.
- Sustenta: trocar de variante não deve mudar a conclusão da bateria.
- Não sustenta: nada sobre descrições curtas de item, nem sobre IDF calculado
  num subconjunto filtrado.

**\[Fonte 2]** LIN, J. et al. Pyserini: a Python toolkit for reproducible
information retrieval research with sparse and dense representations. SIGIR
2021. DOI 10.1145/3404835.3463238.

- Lido: a seção de resultados.
- Achado: na passagem do MS MARCO, a força bruta exata no Faiss foi comparada
  com a busca aproximada por HNSW. O HNSW "rende uma pequena perda de
  eficácia".
- Sustenta: a aproximação do índice altera a medida. Por isso, a busca exata
  isola a qualidade do modelo.

**\[Fonte 3]** THAKUR, N. et al. BEIR: a heterogenous benchmark for zero-shot
evaluation of information retrieval models. arXiv 2104.08663, 2021. Precisa de
conferência de onde foi publicado.

- Lido: a configuração experimental e a seção 5.1. O texto foi cortado depois
  disso.
- Achado: na medida de latência, os modelos densos usam busca exata.
- Não confirmado no trecho lido: se a medida de eficácia também é exata.

**\[Fonte 4]** LÙ, X. H. BM25S: orders of magnitude faster lexical search via
eager sparse scoring. arXiv 2407.03618, 2024. É preprint, sem revisão por
pares.

- Lido: só o resumo e trechos devolvidos pela busca.
- Achado: reproduz cinco variantes de BM25 exatamente e é mais de 100 vezes
  mais rápido que o `rank_bm25` na maioria dos conjuntos do BEIR.
- Serve como alternativa, se a réplica própria falhar na contraprova.

## 5. Recomendação e o que a mudaria

### (1) Busca semântica

Busca exata em numpy, com um vetor por descrição distinta. Os itens herdam a
pontuação da descrição, e os empates entre itens de descrição igual são
exatos. A métrica esperada sob empates do arnês já trata isso. O modelo
vencedor entra depois no Qdrant do sistema (A7) e confirma o R1 pelo caminho
de produção.

Mudaria se a orientação exigisse que todos os modelos fossem medidos pelo
Qdrant.

### (3) BM25

Uma réplica vetorizada da fórmula atual, em matriz esparsa do `scipy`, que já
está no ambiente:
- `BM25Okapi`, com o piso epsilon do IDF negativo;
- IDF calculado sobre C(q);
- tokens por espaço, em caixa baixa;
- k1 e b ajustáveis.

A contraprova compara as pontuações com as do `rank_bm25` em amostras de até
1 milhão de itens. Esse é o maior tamanho em que ele ainda roda.

Mudaria se a contraprova falhasse. A alternativa, nesse caso, é o BM25S
\[Fonte 4], aceitando a troca de variante, que a \[Fonte 1] indica não ser
significativa.

### Serafim

Fica com 128 tokens, o que é coerente com dar a cada modelo o formato que ele
recomenda. O corte fica declarado como limitação, e o R1 sai também
estratificado por comprimento da descrição.

Mudaria se a estratificação mostrasse que o corte explica a diferença entre
os modelos.

## 6. Achados no caminho

- O arquivo do gabarito resolvido está desatualizado. Ele é de 24/11 e usa as
  chaves antigas `ano`, `sequencial` e `numero_item`. O `run_benchmark` atual
  lê `year`, `purchase_sequence` e `item_number`, e recusaria o arquivo. Ele
  precisa ser regerado com o `resolve_ground_truth` atual antes da bateria.
- O caminho semântico do arnês não escala. Ele pede ao Qdrant
  `limit = |C(q)| + 20`. Na escala nacional, isso é pedir 14,5 milhões de
  resultados por consulta. A busca exata decidida aqui substitui esse
  caminho.
