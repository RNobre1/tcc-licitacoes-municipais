---
tipo: paper
autores: ["Puxuan Yu", "Luke Merrick", "Gaurav Nuti", "Daniel Campos"]
ano: 2024
titulo: "Arctic-Embed 2.0: Multilingual Retrieval Without Compromise"
venue: "arXiv:2412.04506 (preprint)"
tags: [modelo-de-embedding, arctic-embed, multilingue, recuperacao-de-informacao, a2]
citacao_abnt: "YU, Puxuan; MERRICK, Luke; NUTI, Gaurav; CAMPOS, Daniel. Arctic-Embed 2.0: multilingual retrieval without compromise. arXiv, 2024. arXiv:2412.04506. DOI: 10.48550/arXiv.2412.04506. [VERIFICAR: se há versão publicada em evento; página do arXiv]"
arquivo_local: ""
verificado: false
---

# Arctic-Embed 2.0: Multilingual Retrieval Without Compromise

> **`verificado: false`.** Texto integral lido (32.169 caracteres, de ponta a ponta). Autores, na ordem, e título conferem entre o cabeçalho do texto e a interface do arXiv (consulta de 15/12/2026: Puxuan Yu, Luke Merrick, Gaurav Nuti, Daniel Campos; publicado em 03/12/2024, atualizado em 14/12/2024; comentário do arquivo: "10 pages, 5 figures, 3 tables"). **O registro do arXiv não traz referência de periódico nem DOI de publicação**; o DOI 10.48550/arXiv.2412.04506 é o do próprio arXiv. Falta conferir, na página do arXiv e em busca de edição publicada, se existe versão em evento antes de citar como "preprint" definitivo. Preprint não passou por revisão por pares.

## Síntese
Descreve o treino dos modelos Arctic-Embed 2.0, de pesos abertos, nos tamanhos médio e grande (`snowflake-arctic-embed-m-v2.0` e `-l-v2.0`). O treino tem três etapas: pré-treino por modelagem de linguagem mascarada, pré-treino contrastivo e ajuste fino contrastivo com negativos difíceis. Os autores afirmam que o modelo mantém a qualidade em inglês, que os multilíngues anteriores perdiam, e que a compressão por truncamento Matryoshka degrada pouco.

## Contribuições
- Modelos de recuperação de vetor único, multilíngues, sem perda de qualidade em inglês (nDCG@10 no MTEB Retrieval).
- Pré-treino com cerca de 1,41 bilhão de pares consulta–documento filtrados por consistência de recuperação.
- Aprendizado Matryoshka aplicado também no pré-treino contrastivo, não só no ajuste fino, a 256 dimensões.
- Duas perguntas abertas: transferência entre línguas e a diferença em inglês.

## Método
Base do modelo médio: `gte-multilingual-mlm-base`; do grande: `bge-m3-retromae`. Pré-treino contrastivo com perda InfoNCE, lote de 32.768, 32 GPUs H100. Ajuste fino com negativos difíceis minerados por um modelo professor. Avaliação em nDCG@10 no MTEB Retrieval, no MIRACL e em um subconjunto do CLEF (inglês, francês, espanhol, italiano e alemão), este último usado como teste fora do domínio da Wikipédia (seção 3.1).

## Resultados-chave
- **Modelo médio (Arctic-Embed 2.0-M): 113 M de parâmetros sem contar os de embedding, 768 dimensões; MTEB-R 0,554; CLEF 0,534; MIRACL 0,592** (tabela 1).
- Com truncamento a 256 dimensões: MTEB-R 0,549, ou seja, 99% do original, com compressão de 3 vezes no modelo médio (seção 2.5 e seção 3.2).
- Os autores dizem que o modelo vence os de mesmo tamanho no MTEB-R e no CLEF, e que modelos como mE5, mGTE e BGE-M3 vão melhor no MIRACL, o que sugere sobreajuste a ele (seção 3.2). Isso é leitura dos autores, não achado independente.
- Pesos sob licença Apache 2.0 (nota de rodapé 1).

## Limitações
- **Não avalia português.** As línguas do CLEF são inglês, francês, italiano, alemão e espanhol (apêndice D, tabela 2). O português só entra nos dados de pré-treino, entre as línguas europeias escolhidas (apêndice B).
- Mede recuperação de texto em geral (notícias, Wikipédia, MTEB), não descrições curtas de itens de compra pública, e não mede busca sob filtro estruturado.
- Os números são dos autores, em benchmarks públicos; os de outros sistemas vêm em parte de Lee et al. (2024), segundo a tabela 1.
- É relatório de treino. As perguntas de pesquisa (RQ1 e RQ2) ficam, nas palavras dos autores, abertas.

## Relevância para este TCC
Em `texto/tcc1/secoes/04-desenvolvimento.tex`, subseção das decisões já tomadas sobre o modelo (a frase "O sistema adota o Arctic-embed-M v2.0"), este é o artigo que apresenta o modelo. Sustenta: o que é o modelo, o tamanho (113 M sem embedding, 768 dimensões), os pesos abertos (Apache 2.0) e que existe truncamento Matryoshka. **Não sustenta** que o modelo é bom em português nem que foi o finalista; essa afirmação é da bateria do próprio projeto, que continua a ser a evidência do TCC, e o texto deve dizê-lo.

## Citáveis
> "Arctic-Embed 2.0 delivers competitive retrieval quality on multilingual and English-only benchmarks, and supports Matryoshka Representation Learning (MRL) for efficient embedding storage with significantly lower compressed quality degradation compared to alternatives." (Yu et al., 2024, resumo; página a conferir no PDF)

> "The open-source model weights are available under the Apache 2.0 License: snowflake-arctic-embed-m-v2.0 and snowflake-arctic-embed-l-v2.0." (Yu et al., 2024, nota de rodapé 1 da introdução; página a conferir)

## Backlinks
- [[../../docs/pesquisas/fontes-pendentes-do-tcc1]]
- [[stekel-2026-mteb-br]]
