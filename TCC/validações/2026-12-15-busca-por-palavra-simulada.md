---
tipo: validação
data: 2026-12-15
alvo: "C31: a busca por palavra simulada, como a do banco de preços, contra o BM25 e os modelos"
participantes: [autor]
tags: [validação, c31, busca-exata, linha-de-base, bm25, arctic, esforço]
status: concluída
---

# Validação: a busca por palavra simulada, nas duas partições

## Pergunta

Uma busca por palavra como a do banco de preços acha os preços que a servidora
escolheu? Quando acha, quantas linhas ela teria de ler até eles? E, lendo o
mesmo número de linhas, quanto o BM25 e os modelos acham? A comparação é
descritiva, sem teste de aceitação, como decidido em 08/12
([[../decisões/2026-12-08-busca-exata-como-linha-de-base]]).

## Configuração

- **Itens:** os 92 da partição de ajuste e os 139 da de medição, com o resumo
  SHA-256 da partição `2c2e7bd50913b30ad3ab1b4f336178e19a3c0514c2f4acdf2a6007d3606eb6ad`.
- **Espaço de busca:** o mesmo do R1. Por item, as compras públicas dos doze
  meses até a data da pesquisa de preços, contadas em linhas de preço
  (16.407.848 linhas na base inteira).
- **Duas consultas por item:**
  - o nome do item, exigindo todas as palavras;
  - o texto da consulta do C22, nome e especificação.
- **Regra de casamento:** cada palavra precisa aparecer na descrição, mesmo
  dentro de outra palavra, sem distinção de acento e de caixa, em qualquer
  ordem; o hífen separa palavras.
- **Métodos comparados:**
  - **no ajuste,** o BM25 (k1 = 2,0, b = 0,75, lidos do ajuste) e os quatro
    modelos;
  - **na medição,** o BM25 e o Arctic, os dois que a medição nacional rodou.
- **Contraprova:** antes de medir, o comando recalcula o Recall\@10 de cada
  item e de cada método e o compara com o resultado gravado em 05/12. Nas duas
  partições, a diferença máxima foi 0,0, com tolerância de 10⁻¹².
- **Execução:** em 15/12, no Mac M4. O ajuste levou 31,6 min, com pico de
  6,6 GB de memória; a medição, 23,7 min, com pico de 8,0 GB. Os resultados
  ficam em `dados-dominio/`, que não é versionado.

## Como foi medido

Para a busca simulada, o conjunto devolvido tem N linhas, e r delas estão entre
os R preços escolhidos do item. A ordem dentro do conjunto é desconhecida, então
as posições são esperadas sob ordem aleatória:

- primeiro preço escolhido: (N+1)/(r+1);
- último preço escolhido: r(N+1)/(r+1).

O BM25 e os modelos ordenam a lista inteira. Para eles se mede a posição do
primeiro e do último preço escolhido, e o recall no corte igual ao N da busca
simulada do mesmo item, que é o esforço igualado. Linhas com a mesma descrição
formam um grupo empatado.

O gabarito saiu de buscas por palavra no próprio banco. Isso favorece a busca
simulada na cobertura: os números dela são um teto otimista.

## Resultado

**Tabela 1. A busca simulada, item a item.**

| | Ajuste, nome | Ajuste, completa | Medição, nome | Medição, completa |
|---|---|---|---|---|
| Itens | 92 | 92 | 139 | 139 |
| Conjunto vazio (N = 0) | 43 | 62 | 53 | 95 |
| Conjunto sem preço escolhido | 25 | 24 | 45 | 34 |
| Conjunto com algum preço escolhido | 24 | 6 | 41 | 10 |
| Fração sem preço escolhido | 73,9% | 93,5% | 70,5% | 92,8% |
| Cobertura média, r/R | 0,226 | 0,053 | 0,243 | 0,060 |
| N: mediana; quartil superior | 1,5; 107 | 0; 1 | 3; 447 | 0; 2 |
| N máximo | 1.309.179 | 261 | 76.552 | 4.086 |
| Recall\@10 esperado | 0,012 | 0,017 | 0,011 | 0,006 |

Para comparar, o Recall\@10 gravado em 05/12 foi, no ajuste:

- Arctic 0,086;
- E5 0,046;
- EmbeddingGemma 0,040;
- BM25 0,033;
- Serafim 0,020.

Na medição, o Arctic teve 0,064 e o BM25, 0,037.

**Tabela 2. Esforço igualado: recall médio lendo o mesmo número de linhas que a
busca simulada devolveu.** Só entram os itens com N > 0. Entre parênteses, em
quantos itens o método ficou acima, abaixo ou igual à busca simulada.

| | Ajuste, nome (49 itens) | Ajuste, completa (30) | Medição, nome (86) | Medição, completa (44) |
|---|---|---|---|---|
| Busca simulada | 0,425 | 0,161 | 0,393 | 0,189 |
| Arctic | 0,371 (7 / 10 / 32) | 0,128 (4 / 4 / 22) | 0,288 (10 / 20 / 56) | 0,086 (2 / 7 / 35) |
| EmbeddingGemma | 0,327 (5 / 11 / 33) | 0,050 (1 / 5 / 24) | | |
| E5 | 0,299 (6 / 14 / 29) | 0,100 (2 / 4 / 24) | | |
| BM25 | 0,272 (5 / 14 / 30) | 0,061 (2 / 4 / 24) | 0,197 (5 / 28 / 53) | 0,072 (1 / 9 / 34) |
| Serafim | 0,241 (5 / 16 / 28) | 0,033 (0 / 5 / 25) | | |

**Tabela 3. Lista inteira: posição esperada do primeiro e do último preço
escolhido, em todos os itens com algum preço escolhido no espaço de busca (92 no
ajuste, 138 na medição).**

| Método | 1º, mediana | Último, mediana | 1º até a posição 10 | até 100 | até 1.000 |
|---|---|---|---|---|---|
| **Ajuste** | | | | | |
| Arctic | 359 | 1.562 | 14 | 31 | 69 |
| EmbeddingGemma | 328 | 1.598 | 8 | 27 | 64 |
| E5 | 594 | 4.328 | 8 | 26 | 54 |
| Serafim | 671 | 10.622 | 3 | 22 | 52 |
| BM25 | 713 | 6.474 | 5 | 13 | 52 |
| **Medição** | | | | | |
| Arctic | 400 | 1.323 | 13 | 40 | 97 |
| BM25 | 1.132 | 6.449 | 9 | 21 | 65 |

**Tabela 4. Só nos itens em que a busca pelo nome achou algum preço escolhido:
mediana das posições esperadas.**

| | Ajuste (24 itens): 1º | Último | Medição (41 itens): 1º | Último |
|---|---|---|---|---|
| Busca simulada | 190 | 255 | 665 | 776 |
| Arctic | 641 | 1.851 | 444 | 1.122 |
| BM25 | 885 | 3.167 | 1.282 | 11.976 |
| EmbeddingGemma | 350 | 1.360 | | |

## Observações

- **Os conjuntos sem preço escolhido não vêm de defeito no casamento.** No
  ajuste, a busca pelo nome não achou preço escolhido em 68 itens. Em 66
  deles, nem a descrição do preço escolhido, como está no próprio relatório da
  cotação, contém todas as palavras do nome. Nos outros dois, a única descrição
  que as contém é de um preço da categoria "Outros Entes Públicos", que está
  fora do Portal Nacional de Contratações Públicas (PNCP) e, por isso, fora do
  gabarito.
- **Exigir todas as palavras do nome não reproduz como a servidora achou esses
  preços.** O gabarito saiu de buscas por palavra, e mesmo assim essa consulta
  acha algum preço escolhido em só um quarto dos itens. Ela deve buscar com
  menos palavras, ou com outras. As sondas da sessão de janeiro
  ([[../decisões/2026-12-15-desenho-da-observacao-do-banco-de-precos]])
  respondem a isso, e o critério de revisão da C31 já prevê trocar a consulta
  simulada se a busca do banco se mostrar diferente.
- **Quando a busca simulada devolve algo, ela é um filtro preciso.** Lendo o
  mesmo número de linhas, ela cobre mais do que qualquer método em média, nas
  quatro colunas da Tabela 2. A vantagem dos métodos ordenados é outra: todo item
  tem resposta. No ajuste, o Arctic põe o primeiro preço escolhido entre os 100
  primeiros em 31 dos 92 itens, contra 13 do BM25. Põe entre os 1.000 primeiros
  em 69, contra 52.
- **O Arctic fica à frente dos outros métodos nas duas partições** no recall com
  esforço igualado e na posição do último preço. O EmbeddingGemma tem mediana
  um pouco menor para o primeiro preço no ajuste (328 contra 359).
- **Limites.** A comparação é descritiva e não tem teste de significância. A
  cobertura conta só os preços escolhidos do gabarito. Uma linha comparável que
  a servidora não escolheu conta como não relevante, e isso pesa contra todos
  os métodos por igual. A cobertura contra os preços julgados comparáveis no
  *pool* do R1, prevista na decisão de 08/12, não foi calculada. O *pool* só
  cobre os dez primeiros do Arctic e do BM25.

## O que muda por causa disto

- O texto do TCC II ganha a comparação, com as quatro tabelas e o viés do
  gabarito declarado junto.
- As sondas da sessão de janeiro sobem de prioridade. A pergunta que importa é
  com quais palavras ela busca no banco, porque a simulação reproduz só um
  quarto do que ela achou.
- Nada muda no R1 nem na escolha do modelo.

## Backlinks

- [[../decisões/2026-12-08-busca-exata-como-linha-de-base]]
- [[2026-12-05-rodada-de-ajuste-da-bateria]]
- [[2026-12-14-r1-julgado]]
