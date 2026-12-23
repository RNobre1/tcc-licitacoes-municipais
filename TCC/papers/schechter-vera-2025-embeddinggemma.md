---
tipo: paper
autores: ["Henrique Schechter Vera", "Sahil Dua", "equipe EmbeddingGemma, do Google (89 autores no total)"]
ano: 2025
titulo: "EmbeddingGemma: Powerful and Lightweight Text Representations"
venue: "arXiv, preprint arXiv:2509.20354v3 [cs.CL]"
tags: [modelo-de-embedding, embeddinggemma, representacao-de-texto, decisao-a2, c3, preprint]
citacao_abnt: "SCHECHTER VERA, Henrique; DUA, Sahil et al. EmbeddingGemma: powerful and lightweight text representations. arXiv, 1 nov. 2025. Preprint arXiv:2509.20354v3. Disponível em: https://arxiv.org/abs/2509.20354. Acesso em: 23 dez. 2026."
arquivo_local: "TCC/papers/schechter-vera-2025-embeddinggemma.pdf"
verificado: true
---

# EmbeddingGemma: Powerful and Lightweight Text Representations

> **`verificado: true` vale para o preprint.** Conferido em 23/12/2026 contra o
> PDF da versão 3 (18 páginas, lidas inteiras, com os apêndices A e B): título,
> ordem dos autores, identificador e datas (v1 de 24/09/2025, v3 de
> 01/11/2025). A ordem dos autores bate com os metadados do registro no arXiv.
> O sobrenome composto "Schechter Vera" é o do bloco de citação da página
> oficial do modelo (`ai.google.dev`), porque os metadados do arXiv partem o
> nome em "Vera". O arXiv não traz referência de periódico nem de evento.
> **Sem revisão por pares.**

## Síntese

Relatório do Google DeepMind sobre um modelo aberto de representação de texto
com 308 milhões de parâmetros, montado a partir do Gemma 3. O ganho vem da
receita de treino: partida num codificador de um modelo codificador-decodificador,
destilação do Gemini Embedding, um regularizador que espalha os vetores e a
média dos pesos de vários ajustes. No MTEB, é o primeiro entre os modelos de
menos de 500 milhões de parâmetros.

## Contribuições

- Modelo de pesos abertos de 308 milhões de parâmetros, com vetor de 768
  dimensões que pode ser cortado para 512, 256 ou 128.
- Estudos de ablação: a inicialização pelo codificador do modelo
  codificador-decodificador, o tipo de agregação e a mistura de dados de ajuste.
- Variantes quantizadas treinadas para perder pouca qualidade.

## Método

**Arquitetura** (p. 2-3): codificador de 24 camadas, dimensão 768, tirado de um
Gemma 3 de 300 milhões adaptado a codificador-decodificador. A agregação é a
média dos vetores das posições, seguida de duas projeções lineares (768 para
3.072, e 3.072 para 768).

**Treino** (p. 3-5): três perdas somadas (contrastiva com negativos do lote,
regularizador de espalhamento e aproximação dos vetores ao Gemini Embedding).
Pré-ajuste em pares não supervisionados e ajuste em tarefas; cerca de 2,1
trilhões de unidades de texto ao todo. O relatório diz que o modelo herda as
mais de 100 línguas do treino do Gemma 3 (p. 5).

**Formato de entrada** (p. 3): consulta como `task: search result | query:
{content}`; documento como `title: {title | 'none'} | text: {content}`.

**Avaliação** (p. 7-9): MTEB multilíngue, inglês e de código, XOR-Retrieve e
XTREME-UP, com contexto de 512 unidades na maioria das tarefas. Modelos
treinados em mais de 25% do MTEB ficaram fora da comparação.

## Resultados-chave

1. **MTEB multilíngue (v2), média por tarefa: 61,15** (tabela 5, p. 8). Na
   tabela 6 (p. 9), 8º no geral pela contagem de Borda, contra 36º do
   multilingual-E5-base (57,0) e 41º do Arctic-embed-m-v2.0 (53,7).
2. **Recuperação no mesmo conjunto:** 62,5, contra 52,7 do E5-base e 54,8 do
   Arctic-M (tabela 6, p. 9).
3. É o primeiro entre os modelos de menos de 500 milhões de parâmetros nas
   médias agregadas do MTEB multilíngue, inglês e de código (p. 9).

## Limitações

- **Não há resultado em português.** O relatório não traz tabela por língua do
  português; o que se sabe dele nessa língua vem do [[stekel-2026-mteb-br]].
- Preprint da própria empresa que lançou o modelo, sem revisão por pares.
- Os termos de uso do Gemma não são tratados no relatório; foram lidos à parte
  em `docs/pesquisas/modelos-candidatos-bateria.md`.

## Relevância para este TCC

Sustenta a identificação do candidato em `03-metodologia.tex`
(subseção da bateria): o EmbeddingGemma-300m, do Google, de vetor denso.
**Não sustenta** o desempenho em português; essa frase se apoia no
[[stekel-2026-mteb-br]].

Observação para a discussão dos resultados: no MTEB multilíngue, a ordem é
EmbeddingGemma, E5-base e Arctic-M. Na bateria deste trabalho, sobre descrição
de item, o Arctic ficou à frente dos dois.

## Citáveis

> "a novel, 308M parameter embedding model built on the architecture of the
> powerful Gemma 3 language model family" (Schechter Vera et al., 2025, p. 2 do
> preprint)

> "EmbeddingGemma is an encoder-only transformer model adapted from a pretrained
> 300M decoder-only Gemma 3 model." (Schechter Vera et al., 2025, p. 3 do
> preprint)

## Backlinks

- [[stekel-2026-mteb-br]]
- [[wang-2024-multilingual-e5]]
- [[yu-2024-arctic-embed-2]]
- [[../decisões/2026-12-03-modelos-da-bateria]]
