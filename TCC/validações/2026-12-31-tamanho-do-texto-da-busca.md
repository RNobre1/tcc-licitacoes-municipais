---
tipo: validação
data: 2026-12-31
alvo: "O que muda na lista quando a mesma busca é feita com o nome curto ou com o texto inteiro do item"
participantes: [autor]
tags: [validação, busca, consulta, arctic, c22, c63, triagem]
status: concluída
---

# Validação: busca curta e busca longa para o mesmo item

## Pergunta

No treino de 31/12 (C53), a mesma busca trouxe resultados diferentes com um texto curto e com um texto
longo, e um produto de outro tipo apareceu no meio dos certos. O sistema trata os dois textos de forma
diferente?

## Configuração

- Os 32 itens do processo do treino. **Busca longa:** o texto do item, como no C22, com mediana de 405
  letras. **Busca curta:** só o nome, até o primeiro travessão, com mediana de 20 letras.
- O índice do sistema, com 18,4 milhões de itens, os 20 primeiros, sem filtro e só no Pará.
- **Produto errado** foi contado por palavras: a descrição não traz a palavra que define o produto ou o
  tipo. É uma conta automática, sem julgamento de pessoa, e não substitui a precisão do R1.

## Resultado

| | Brasil | Pará |
|---|---|---|
| Preços em comum entre as duas listas de 20, mediana por item | 0 | 1 |
| Preços em comum, média | 1,0 | 2,5 |
| Produto errado na busca longa, em 640 | 4 | 29 |
| Produto errado na busca curta, em 640 | 1 | 16 |
| Semelhança mediana, longa e curta | 0,84 e 0,83 | 0,78 e 0,76 |
| Na faixa baixa, abaixo de 0,60, longa e curta | 0 e 21 | 0 e 27 |

No Brasil, a descrição encontrada tem mediana de 455 letras na busca longa e de 23 na curta.

Nas listas que a servidora viu no treino, com repetição:

| Busca | Linhas de outro produto ou tipo |
|---|---|
| Texto do item, sem filtro | 4 em 800 (0,5%) |
| Texto do item, com filtro | 34 em 1.579 (2,2%) |
| Curta, até 60 letras, com filtro | 37 em 533 (6,9%) |

## Leitura

- **O sistema trata os dois textos do mesmo jeito:** o mesmo modelo e o mesmo índice. A única diferença
  é o corte de 500 letras no que a pessoa digita.
- **O tamanho do texto pesa na semelhança.** Texto longo encontra descrição longa, e curto encontra
  curta. As duas listas acertam o produto quase sempre, mas trazem compras diferentes.
- **O produto errado aparece quando os filtros esgotam os certos.** A lista completa os 20 lugares com o
  que resta na ordem da semelhança. Esses candidatos ficam na faixa baixa. Com o preço esperado, a ordem
  dentro da faixa é a do preço, e um produto errado de valor próximo passa à frente de um certo.

## O que isso não diz

- Não diz qual das duas traz preços melhores para a pesquisa. Isso pede julgamento e comparação dos
  valores estimados.
- São 32 itens de um processo só, de um mesmo tipo de compra, com um nome que se separa bem da
  especificação.
- O R1 e o R2 usam o texto do item (C22) e não mudam.

## Próximo passo

Juntar as duas buscas numa lista só é uma mudança na busca avaliada. Fica aberta no backlog (C63), para
depois dos fins de semana de janeiro.

## Backlinks

- [[../decisões/2026-12-31-unidade-equivalente-e-filtro-de-unidade]]
- [[2026-12-14-r1-julgado]]
- [[2026-12-23-limites-das-faixas-no-ajuste]]
