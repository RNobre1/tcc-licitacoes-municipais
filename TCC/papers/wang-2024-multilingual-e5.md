---
tipo: paper
autores: ["Liang Wang", "Nan Yang", "Xiaolong Huang", "Linjun Yang", "Rangan Majumder", "Furu Wei"]
ano: 2024
titulo: "Multilingual E5 Text Embeddings: A Technical Report"
venue: "arXiv:2402.05672v1 (relatório técnico)"
tags: [modelo-de-embedding, multilingual-e5, recuperacao-de-informacao, c3]
citacao_abnt: "WANG, Liang; YANG, Nan; HUANG, Xiaolong; YANG, Linjun; MAJUMDER, Rangan; WEI, Furu. Multilingual E5 text embeddings: a technical report. arXiv, 2024. Preprint arXiv:2402.05672v1. Disponível em: https://arxiv.org/abs/2402.05672."
arquivo_local: "TCC/papers/wang-2024-multilingual-e5.pdf"
verificado: true
---

# Multilingual E5 Text Embeddings: A Technical Report

> **`verificado: true`** — conferido em 01/12/2026 contra o PDF do relatório
> (arXiv v1, 6 páginas), com os seis autores, o título, o identificador e a
> data. Corpo lido inteiro em 16/12/2026. Relatório técnico, sem revisão por
> pares.

## Síntese
Descreve os modelos multilingual-E5 nos tamanhos pequeno, base e grande, e uma
variante grande ajustada por instruções. O treino segue as duas etapas do E5 em
inglês: pré-treino contrastivo com supervisão fraca sobre cerca de um bilhão de
pares de textos multilíngues, e ajuste fino supervisionado sobre cerca de 1,6
milhão de exemplos rotulados.

## Contribuições
- Modelos de pesos abertos para mais de cem línguas.
- A variante com instruções usa dados sintéticos gerados por modelo de
  linguagem.

## Método
- Pré-treino: mistura de fontes (Wikipedia, mC4, CC News multilíngue, NLLB,
  Reddit, S2ORC, Stack Exchange, xP3 e outras) somando cerca de 1 bilhão de
  pares (tabela 1); lote de 32 mil, 30 mil passos, perda InfoNCE com negativos
  do próprio lote.
- Ajuste fino: cerca de 1,6 milhão de exemplos rotulados de MS MARCO, NQ,
  TriviaQA, SQuAD, NLI, Mr. TyDi, MIRACL e outros (tabela 2), com negativos
  difíceis minerados e destilação de um modelo de reordenação.
- Avaliação na parte em inglês do MTEB, no MIRACL (16 línguas) e em mineração
  de bitextos.

## Resultados-chave
- Desempenho competitivo no MTEB em inglês; a variante com instruções supera
  modelos só de inglês de tamanho parecido.
- No MIRACL, melhor que as linhas de base comparadas em nDCG@10 e em revocação.

## Limitações
- Relatório curto, sem estudo de ablação nem análise por domínio.
- Sem avaliação em português de domínio administrativo.

## Relevância para este TCC
Sustenta, em `texto/tcc1/secoes/04-desenvolvimento.tex`, a descrição do modelo
provisório da busca e da referência da bateria (C3): "treinado por contraste em
cerca de um bilhão de pares de textos" e ajustado em conjuntos rotulados.

## Citáveis
> "The models are trained with a large batch size 32k for a total of 30k steps, which approximately goes over ∼ 1 billion text pairs." (Wang et al., 2024, p. 1)

## Backlinks
- [[yu-2024-arctic-embed-2]]
- [[../decisões/2026-12-03-modelos-da-bateria]]
- [[../decisões/2026-11-24-modelo-provisorio-da-busca]]
