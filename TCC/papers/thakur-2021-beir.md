---
tipo: paper
autores: ["Nandan Thakur", "Nils Reimers", "Andreas Rücklé", "Abhishek Srivastava", "Iryna Gurevych"]
ano: 2021
titulo: "BEIR: A Heterogeneous Benchmark for Zero-shot Evaluation of Information Retrieval Models"
venue: "Proceedings of the Neural Information Processing Systems Track on Datasets and Benchmarks, v. 1 (NeurIPS 2021)"
tags: [fundamentacao, avaliacao, recuperacao-de-informacao, bm25, linha-de-base, vies-do-pool]
citacao_abnt: "THAKUR, Nandan; REIMERS, Nils; RÜCKLÉ, Andreas; SRIVASTAVA, Abhishek; GUREVYCH, Iryna. BEIR: a heterogeneous benchmark for zero-shot evaluation of information retrieval models. In: NEURAL INFORMATION PROCESSING SYSTEMS TRACK ON DATASETS AND BENCHMARKS, 1., 2021. Proceedings [...]. 2021. Disponível em: https://datasets-benchmarks-proceedings.neurips.cc/paper/2021/hash/65b9eea6e1cc6bb9f0cd2a47751a186f-Abstract-round2.html. Acesso em: 5 dez. 2026."
arquivo_local: "TCC/papers/thakur-2021-beir.pdf"
verificado: true
---

# BEIR: A Heterogeneous Benchmark for Zero-shot Evaluation of Information Retrieval Models

> **`verificado: true` para a versão publicada nos anais.** Conferido em
> 05/12/2026 contra a página dos anais (cinco autores na ordem, título, volume 1,
> data de 06/12/2021) e contra o PDF publicado (16 páginas, lido inteiro), cujo
> rodapé da primeira página nomeia o evento (35th NeurIPS, Track on Datasets and
> Benchmarks). Os trechos abaixo foram conferidos nesse PDF, e as páginas citadas
> são as dele, porque os anais não numeram as páginas. Editores e local do evento
> não constam no PDF e ficam de fora da citação. Existe preprint
> (arXiv:2104.08663); não é a versão citada.

## Síntese

Os autores reúnem 18 conjuntos públicos de recuperação de informação, de tarefas
e domínios variados, e avaliam dez sistemas sem ajuste para cada conjunto (zero-shot):
busca lexical, busca esparsa aprendida, busca densa, interação tardia e
reordenação. O resultado mais citado é que o BM25, a busca por palavra, continua
sendo uma linha de base robusta, e que modelos mais baratos, baseados em vetores
densos ou esparsos, podem ficar bem abaixo dele. A segunda contribuição é uma
análise de viés de anotação: os julgamentos de vários conjuntos foram feitos
sobre resultados de sistemas lexicais, o que desfavorece quem busca por vetor.

## Contribuições

- O arcabouço BEIR, de código aberto, que integra os 18 conjuntos e os sistemas.
- Comparação em larga escala de cinco famílias de modelos.
- Estudo do viés lexical no conjunto TREC-COVID, com anotação manual dos
  resultados que os sistemas devolveram e ninguém tinha julgado.

## Método

O BM25 é rodado no Anserini com os parâmetros padrão do Lucene, `k = 0,9` e
`b = 0,4`, indexando título e passagem como campos separados. A medida é o
nDCG@10, calculado para todos os conjuntos. Para o viés de anotação, os autores contam, para cada sistema, quantos
dos dez primeiros resultados nunca foram vistos por um anotador (taxa chamada de
Hole@10) e recalculam a medida depois de julgar esses resultados que faltavam.

## Resultados-chave

- **BM25 é linha de base forte.** Segundo o resumo e a introdução, ele é robusto,
  e abordagens mais eficientes, com vetores densos ou esparsos, podem ficar
  substancialmente abaixo dele; os melhores desempenhos médios são de
  reordenação e interação tardia, com custo computacional alto (p. 1-2).
- **Viés lexical dos julgamentos.** No TREC-COVID, o Hole@10 é de 6,4% para o
  BM25 e de 2,8% para o docT5query, e de 14,4% para o ANCE, 30,6% para o DPR e
  31,8% para o TAS-B (Tabela 4, p. 9).
- **Efeito do julgamento que faltava.** Julgados os buracos, o nDCG@10 do BM25
  sobe de 0,656 para 0,668 (+0,012); o do ANCE, de 0,654 para 0,735 (+0,081); o do
  TAS-B, de 0,481 para 0,555 (+0,074) (Tabela 4, p. 9).
- A conclusão dos autores é que é preciso criar conjuntos com *pools* mais
  diversos para que a comparação seja justa com todos os tipos de sistema (p. 10).

## Limitações

Declarada: todos os conjuntos do benchmark são em inglês, por falta de conjuntos
multilíngues (p. 10, seção de limitações).

Da leitura: o estudo do viés de anotação é feito em um só conjunto, o TREC-COVID.
A afirmação "BM25 é robusto" é sobre generalização sem ajuste, em
inglês e em coleções de domínios amplos. Não é uma afirmação de que o BM25 seja o
melhor sistema, nem uma medição sobre descrições curtas de itens de compra em
português.

## Relevância para este TCC

**Pendência 1 do método** (BM25 como linha de base). O trabalho sustenta duas
coisas: que o BM25 é a linha de base lexical usual em avaliação de recuperação
(p. 1, 2 e 5) e que os parâmetros padrão do Lucene são `k = 0,9` e `b = 0,4`
(p. 5). Esses dois valores estão dentro da grade de 12 combinações do TCC, o que
permite dizer que o ajuste parte do ponto que a literatura adota como padrão.

**Pendência 2 do método** (julgamento sobre o *pool*), como fonte complementar,
para o viés contra sistemas que não contribuíram: "A new retrieval system might
retrieve vastly different results than the system used for the annotation. These
hits are automatically assumed to be irrelevant" (p. 9). A Tabela 4 põe número
nisso: o efeito é grande para as buscas densas e pequeno para as lexicais, a
mesma estrutura do gabarito deste trabalho, montado por quem buscou por palavra
(ver o fichamento de Rassin et al.).

Para o TCC, o contraste confirmatório é entre o finalista e o BM25, e **os dois
contribuem para o conjunto julgado**; por isso o viés descrito aqui não o atinge.
Ele atinge os demais modelos da bateria, que não contribuem, e vale como motivo
para o texto não comparar esses modelos pelo conjunto julgado (inferência minha).

## Citáveis

> "Our results show BM25 is a robust baseline and re-ranking and late-interaction based models on average achieve the best zero-shot performances, however, at high computational costs." (Thakur et al., 2021, p. 1)

> "Overall, BM25 remains a strong baseline for zero-shot text retrieval." (Thakur et al., 2021, p. 2)

> "BM25 [53] is a commonly-used bag-of-words retrieval function based on token-matching between two high-dimensional sparse vectors with TF-IDF token weights. We use Anserini [34] with the default Lucene parameters (k=0.9 and b=0.4)." (Thakur et al., 2021, p. 5)

> "Instead, existing retrieval methods are used to get a pool of candidate documents which are then marked for their relevance. All other unseen documents are assumed to be irrelevant. This is a source for selection bias [36]: A new retrieval system might retrieve vastly different results than the system used for the annotation." (Thakur et al., 2021, p. 9)

> "Lexical approaches like BM25 and docT5query have a rather low Hole@10 value of 6.4% and 2.8%, indicating that the annotation pool contained the top-hits from lexical retrieval systems. In contrast, dense retrieval systems like ANCE and TAS-B have a much higher Hole@10 of 14.4% and 31.8%, indicating that a large fraction of hits found by these systems have not been judged by annotators." (Thakur et al., 2021, p. 9)

> "Better datasets that use diverse pooling strategies are needed for a fair evaluation of retrieval approaches." (Thakur et al., 2021, p. 10)

## Backlinks

- [[robertson-2009-bm25]]
- [[rassin-2024-anotacao-parcial-recuperacao]]
- [[zobel-1998-confiabilidade-do-pooling]]
- [[buckley-2007-vies-do-pooling]]
- [[../decisões/2026-12-05-ajuste-do-bm25-por-grade]]
