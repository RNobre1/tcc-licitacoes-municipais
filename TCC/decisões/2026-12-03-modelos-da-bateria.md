---
tipo: decisão
data: 2026-12-03
status: aceita
tags: [decisão, índice-semântico, bateria, c3, a2, modelos]
---

# A bateria compara o E5 com o Arctic-M, o EmbeddingGemma e o Serafim

## Contexto

Em 01/12, a orientação pediu que o modelo provisório, o multilingual-E5-base,
seja comparado com mais dois ou três modelos, "máximo três" (C3). A pesquisa de
candidatos, em `docs/pesquisas/modelos-candidatos-bateria.md`, recomendou três
e previu duas trocas.

Em 01/12, a vazão de todos foi medida no Colab, numa placa L4. Nesse teste,
apareceu um custo que a pesquisa não previa:

- O Arctic-M v2.0 traz código próprio de modelo, que roda no `transformers` 4.x
  e quebra no 5.x, a versão do sistema.
- No 5.x, ele indexa a tabela de posições com valores de lixo de memória.
- Isso foi provado por troca única: na mesma máquina, com a mesma revisão e a
  mesma entrada, ele roda no 4.57 e falha no 5.23.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Arctic-M, EmbeddingGemma e Serafim | É a escolha da pesquisa. O Arctic-M marca 0,626 no MTEB-BR, contra 0,608 do Granite-311m. Mantém a pergunta "mesmo porte e tokenizador do E5, outra receita de treino" | O Arctic exige um segundo ambiente, com o `transformers` 4.57. Se ele vencer, o sistema em uso terá de fixar a versão 4.x ou corrigir o código do modelo |
| B. Granite-311m no lugar do Arctic | Roda na versão do sistema, sem código de terceiros, com licença Apache. Foi o mais rápido medido, com 705 itens/s | Nota menor no MTEB-BR. Perde a pergunta da receita de treino |
| C. Os quatro | Mede os dois e decide depois | Passa do "máximo três" da orientação. Custa ~4 h de placa a mais |

## Decisão

**Escolhida: A.** Decidida pelo autor em 03/12/2026.

| Papel | Modelo | Revisão medida em 01/12 | Itens/s na L4 |
|---|---|---|---|
| Referência | `intfloat/multilingual-e5-base` | `d13f1b27…`, a fixada no sistema | 525 a 586 |
| Candidato | `Snowflake/snowflake-arctic-embed-m-v2.0` | `95c27414…` | 390, com `transformers` 4.57 |
| Candidato | `google/embeddinggemma-300m` | `57c266a7…` | 234 |
| Candidato | `PORTULAN/serafim-100m-portuguese-pt-sentence-encoder-ir` | `f27c45d1…` | 601 |

## Justificativa

- A comparação é a contribuição que a orientação espera do artigo. Por isso, o
  critério principal é a evidência de qualidade em português, e não a
  conveniência de execução.
- O custo do segundo ambiente é pequeno, e ele já rodou no Colab.
- O problema de produção só existe se o Arctic vencer. A causa é conhecida, e
  a decisão de como colocá-lo em produção pode ser tomada com o resultado na mão.

## Consequência

- **Vetores no Colab** para as 9.929.946 descrições distintas.
  - O Arctic roda num ambiente com `transformers` 4.57.1 e
    `sentence-transformers` 5.1.2.
  - Os demais rodam nas versões do sistema.
- **No Mac**, as consultas do Arctic também usam o ambiente 4.57, separado do
  sistema.
- **Contraprova por modelo.** Para cada modelo, a contraprova de equivalência
  entre o Mac e o Colab, em 1.000 descrições, roda antes de usar os vetores.
- **Formato de entrada.** Cada modelo recebe o formato que recomenda:
  - o prefixo `passage: ` e `query: ` do E5;
  - os prompts de documento e consulta do EmbeddingGemma;
  - o comprimento máximo de cada um. O Serafim corta em 128 tokens, e quantas
    descrições passam disso será medido antes da rodada.
- **Revisões fixadas.** As revisões ficam nas medidas em 01/12. O E5 fica na
  revisão do sistema.
- **Custo.** ~28 h de placa, mais ~7 h de download, e umas 80 unidades de
  computação.

## Critério de revisão

- **Contraprova do Arctic.** Se a contraprova entre o Mac e o Colab falhar para
  o Arctic no ambiente 4.57, ele sai e o Granite-311m entra.
- **Prazo da bateria.** Se ela não couber até meados de dezembro, o modelo mais
  lento, o EmbeddingGemma, é o primeiro a ser reavaliado.

## Backlinks

- [[2026-12-01-vetores-da-bateria-no-colab]]
- [[2026-11-24-modelo-provisorio-da-busca]]
- [[../sessões/2026-12-01]]
- [[../sessões/2026-12-03]]
