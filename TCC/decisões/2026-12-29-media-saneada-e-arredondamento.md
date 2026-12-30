---
tipo: decisão
data: 2026-12-29
status: aceita
tags: [decisão-relevante, c55, d14, d13, rf25, rn09, valor-estimado, mapa-de-cotação]
---

# Média saneada como quarto método e arredondamento no centavo mais próximo (C55 e D14)

## Contexto

O relatório que a servidora gerou no fim de dezembro usa a média saneada, e os três do conjunto de
avaliação usam a média simples. O autor confirmou com ela na mesma noite: a média saneada passou a
ser o método do setor. A D13 já previa o caso, ao mandar replicar o critério dela se o banco de
preços usasse outro. A D14, sobre o arredondamento, esperava a prática dela.

A regra do banco foi reconstituída em `docs/pesquisas/media-saneada-no-banco-de-precos.md`.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Quarto método, com a regra do banco, antes da sessão do R3 | O mesmo método nas duas ferramentas em janeiro (C52); uma versão só até o fim das medidas | Muda o cálculo na véspera do treino; exige migração e revisão |
| B. Só os três métodos da norma | Nada muda | Ela teria de voltar à média simples para comparar |
| C. Trocar o critério de discrepante (D13) pelo do banco em todos os métodos | Um critério só | A média com desvio-padrão se desloca com o próprio discrepante, o motivo da D13 |

**Arredondamento:** centavo mais próximo, como o banco faz; ou para baixo, a recomendação da
pesquisa de 16/12, que esperava a prática dela.

## Decisão

**Escolhidas:** A, e o centavo mais próximo, pelo autor, em 29/12.

- **A regra.** Até 25% de coeficiente de variação, com o desvio-padrão amostral, o valor é a média
  de todos. Acima, sai o preço mais distante da média, se estiver a mais de um desvio-padrão dela,
  e a conta se repete. Entre dois igualmente distantes, sai o maior.
- **Um critério de cada vez.** Com a média saneada, o MAD da D13 não roda. Nos outros métodos, nada
  muda. Preço que a servidora desconsiderou não entra na conta.
- **Nenhum método vem marcado**, como na decisão de 21/12.
- **Menos de três preços** depois da retirada pedem a justificativa do conjunto (art. 6º, § 5º).
- **O mapa abre com a explicação do cálculo**, a pedido da servidora, como no relatório do banco. A
  memória de cada item traz as etapas, com média, desvio-padrão, coeficiente, limites e o preço
  retirado.
- **O nome** é só "média saneada". O banco escreve "(TCU)", mas a página do TCU consultada recomenda a
  mediana acima de 25%, e o documento não atribui o método ao tribunal.

## Justificativa

- A RN09 já admitia a média saneada, e a norma aceita outros critérios de desconsideração, desde que
  fundamentados e descritos (art. 6º, § 3º).
- A comparação do valor estimado em janeiro só é justa com o mesmo método nos dois lados.
- O arredondamento igual ao do banco evita diferença de centavo entre os dois documentos.

## Conferência

- A função reproduz 34 dos 35 itens dos relatórios públicos; o outro é um empate de meio centavo.
- A revisão independente comparou a função com outra implementação em 60 mil amostras sintéticas, sem
  divergência, e achou erros na tela e no texto do mapa, consertados com teste. O principal: ao
  trocar o método do item, o cartão do preço retirado continuava como aceito.

## Consequência

- A forma dos dados do mapa passa à versão 4. Mapa emitido antes continua válido e não aparece como
  pesquisa alterada.
- Migração 0014, que só acrescenta o método à lista aceita pelo banco.

## Critério de revisão

- A regra não reproduzir os valores dela no relatório completo de dezembro, ainda por vir.
- O jurídico ou o controle interno pedir outro critério.

## Backlinks

- [[2026-12-16-criterio-de-preco-discrepante]]
- [[2026-12-21-metodo-e-justificativa-do-valor-estimado]]
- [[2026-12-29-janeiro-em-dois-fins-de-semana]]
