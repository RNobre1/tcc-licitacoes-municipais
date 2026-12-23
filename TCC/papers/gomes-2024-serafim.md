---
tipo: paper
autores: ["Luís Gomes", "António Branco", "João Silva", "João Rodrigues", "Rodrigo Santos"]
ano: 2024
titulo: "Open Sentence Embeddings for Portuguese with the Serafim PT* Encoders Family"
venue: "arXiv, preprint arXiv:2407.19527v1 [cs.CL]"
tags: [modelo-de-embedding, serafim, portugues, representacao-de-texto, c3, decisao-a2, preprint]
citacao_abnt: "GOMES, Luís; BRANCO, António; SILVA, João; RODRIGUES, João; SANTOS, Rodrigo. Open sentence embeddings for Portuguese with the Serafim PT* encoders family. arXiv, 28 jul. 2024. Preprint arXiv:2407.19527v1. Disponível em: https://arxiv.org/abs/2407.19527. Acesso em: 23 dez. 2026."
arquivo_local: "TCC/papers/gomes-2024-serafim.pdf"
verificado: true
---

# Open Sentence Embeddings for Portuguese with the Serafim PT* Encoders Family

> **`verificado: true` vale para o preprint.** Em 23/12/2026 foram lidas as 12
> páginas do arXiv:2407.19527v1 (28/07/2024), com a tabela 5, e conferidos
> título, autores, identificador e data. Os números de página abaixo são os do
> preprint. Ele é o texto citado no TCC. **Sem revisão por pares na versão
> lida.**
>
> **Lista da CAPES, para o autor.** Há versão publicada como capítulo: *Progress
> in Artificial Intelligence* (EPIA 2024), *Lecture Notes in Computer Science*
> 14969, Cham: Springer, 2025, p. 267-279, DOI 10.1007/978-3-031-73503-5_22.
> Os dados foram conferidos na página da Springer e no Crossref. O acesso é pago
> e o capítulo **não foi lido**; o resumo e as 30 referências que a página
> mostra são os do preprint, e o corpo não foi comparado. Depois de lido, a
> citação passa a ser a da versão publicada.

## Síntese

Apresenta o Serafim, família de codificadores de sentenças para o português, em
três tamanhos (100, 335 e 900 milhões de parâmetros), com licença permissiva.
Cada um sai de um codificador já treinado (Albertina ou BERTimbau) e passa por
treino em etapas; a última, de recuperação de informação, gera as variantes
"IR". Os autores relatam o melhor resultado para o português em similaridade de
sentenças e em recuperação, nos conjuntos que usaram.

## Contribuições

- Codificadores de sentenças para o português europeu e o brasileiro (p. 3).
- Estudo das funções de perda e da ordem das etapas de treino (p. 5-6).

## Método

**Quatro etapas em sequência** (p. 6): (1) uma época de perda contrastiva por
tensão em textos portugueses; (2) dez épocas com GISTEmbed em trios tirados de
inferência textual; (3) vinte épocas nos conjuntos de similaridade, com CoSENT
e AnglE; (4) só nas variantes IR, uma época em trios de recuperação.

**Dados** (p. 7): corpora portugueses do OPUS; ASSIN e ASSIN2; traduções
automáticas do STSb, do MNLI, do SNLI e do MS MARCO. O mMARCO, usado na quarta
etapa, é tradução pelo Google Tradutor, com cerca de 40 milhões de trios.

**Modelos de base** (p. 8): Albertina e BERTimbau; o artigo registra que o
BERTimbau foi pré-treinado só em português brasileiro.

**Avaliação:** correlação de Spearman em cinco conjuntos de similaridade (tabela
3, p. 9) e posto recíproco médio nos dez primeiros (MRR@10) no conjunto de teste
do TREC Deep Learning 2019 traduzido (tabela 4, p. 10).

## Resultados-chave

1. Na recuperação, o Serafim-100m-IR marca 0,8118; o 335m, 0,8278; o 900m,
   0,8539. O melhor dos modelos não portugueses comparados, o GTE em inglês,
   marca 0,7414 (tabela 4, p. 10).
2. Na similaridade, os Serafim ficam acima dos codificadores anteriores para o
   português e dos multilíngues testados (tabela 3, p. 9).
3. No único conjunto de domínio específico, o jurídico, o menor é o melhor dos
   três (p. 10).

## Limitações

- **A recuperação é avaliada dentro da distribuição do treino:** treino no MS
  MARCO traduzido e teste no TREC 2019 traduzido.
- **A comparação não inclui um modelo multilíngue de recuperação** como o
  multilingual-E5; os multilíngues e ingleses comparados são os da tabela 1
  (p. 3).
- O artigo **não diz qual modelo de base gerou o de 100 milhões**. A
  configuração do repositório do modelo (revisão `f27c45d1`, consultada em
  23/12/2026, como complemento) registra o caminho
  `bertimbau-100m-...-sts-cosent20-v1`, vocabulário de 29.794 entradas e teto de
  128 unidades.
- O texto da p. 10 atribui ao melhor modelo inglês 109 milhões de parâmetros,
  mas o 0,74 da tabela 4 é o do modelo de 434 milhões.

## Relevância para este TCC

Sustenta, em `03-metodologia.tex` (subseção da bateria), que o Serafim é um
codificador de sentenças feito só para o português, da Universidade de Lisboa, e
que a variante IR é a ajustada para recuperação de informação. "Treinado só em
português" vale para o de 100 milhões: a base é o BERTimbau (configuração do
repositório) e os dados de ajuste estão em português, parte deles traduzida por
máquina.

Para a avaliação em conjunto independente, ver [[stekel-2026-mteb-br]].

## Citáveis

> "In this paper, we present Serafim, a family of open-source sentence encoders
> for Portuguese with various sizes, suited to different hardware/compute
> budgets." (Gomes et al., p. 1 do preprint)

> "The resulting models are the Serafim models for Information Retrieval."
> (Gomes et al., p. 6 do preprint)

## Backlinks

- [[stekel-2026-mteb-br]]
- [[../decisões/2026-12-03-modelos-da-bateria]]
- [[../decisões/2026-12-04-estrato-do-corte-do-serafim]]
