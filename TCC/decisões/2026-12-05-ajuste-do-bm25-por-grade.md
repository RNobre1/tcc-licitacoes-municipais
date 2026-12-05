---
tipo: decisão
data: 2026-12-05
status: aceita
tags: [decisão-relevante, avaliação, r1, bm25, c11, linha-de-base]
---

# O BM25 é ajustado por grade, pelo Recall\@10 no ajuste

## Contexto

O C11 compara o finalista com o "BM25 ajustado" e reserva, no ajuste, dois dos
quatro parâmetros que podem ser fixados: o k1 e o b do BM25. Até aqui, o arnês
usava os valores padrão da biblioteca de referência, k1 = 1,5 e b = 0,75. A
mudança do R1 para a precisão julgada
([[2026-12-05-r1-por-precisao-julgada]]) exigiu fixar, antes da medição, como
esse ajuste acontece. A escolha muda a linha de base do único contraste do R1,
então foi ao autor, que decidiu em 05/12.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Grade de 12 combinações, escolhida pelo Recall\@10 no ajuste | Cumpre o "BM25 ajustado" do C11 com o mesmo critério que escolhe o finalista. Custo baixo: o BM25 é a parte barata da bateria | O Recall\@10 tem chão de gabarito, e a grade pode escolher por ruído |
| B. Valores padrão, k1 = 1,5 e b = 0,75 | Nada a fazer | Contraria o "BM25 ajustado" pré-registrado, e deixa a linha de base mais fraca do que poderia ser, o que infla o ganho do finalista |
| C. Grade escolhida pela precisão julgada | Usa a mesma régua que decide o R1 | Pede julgar um *pool* de ajuste para cada combinação, doze vezes o trabalho |

## Decisão

**Escolhida: A.**

- A grade é k1 em {0,9; 1,2; 1,5; 2,0} e b em {0,4; 0,75; 0,9}: 12 combinações. O
  épsilon fica em 0,25.
- Roda só na partição de ajuste, com o mesmo espaço de busca, a mesma consulta e
  a mesma regra de empate do R1.
- Escolhe-se a combinação de maior Recall\@10. Empate exato se desfaz pelo maior
  MRR\@20, como na escolha do finalista. Persistindo, vence a combinação mais
  próxima do padrão: menor |k1 − 1,5| e, depois, menor |b − 0,75|.
- A combinação escolhida é a usada na partição de medição, e a saída de cada
  execução grava a grade, o critério e a combinação que ele escolheu.

## Justificativa

- O critério é o mesmo da escolha do finalista. Os dois lados do contraste são
  ajustados pela mesma régua, na mesma partição.
- O chão do Recall\@10 afeta as 12 combinações da mesma forma, então presume-se
  que a ordem entre elas ainda carregue informação. É suposição, e não medição.
- Escolher o maior de 12 valores com ruído favorece o BM25 no ajuste, mas a
  medição é feita em outra partição, e o efeito não passa para ela. Se a grade
  escolher por ruído, o custo é uma linha de base um pouco pior do que poderia
  ser, sem favorecer o finalista de forma sistemática.
- A grade cerca os valores padrão da biblioteca de referência, com valores
  abaixo e acima em cada parâmetro. Nenhuma fonte foi consultada para a faixa: é
  escolha de projeto, declarada como tal.

## Consequência

- Um comando novo roda a grade só no ajuste e recusa a medição. Os valores da
  grade são uma constante única no código, lida pelo comando e gravada na saída.
- O R1 diagnóstico, em Recall\@10, e o R1 que decide, em P\@10, usam a mesma
  combinação.

## Resultado da execução (05/12)

A grade rodou na partição de ajuste, com 92 itens, sobre o mesmo espaço de busca
de 9.929.067 descrições distintas. Levou 18 minutos e 3,7 GB de memória.

| Recall\@10 / MRR\@20 | b = 0,4 | b = 0,75 | b = 0,9 |
|---|---|---|---|
| k1 = 0,9 | 0,0290 / 0,0241 | 0,0272 / 0,0294 | 0,0272 / 0,0301 |
| k1 = 1,2 | 0,0290 / 0,0240 | 0,0272 / 0,0293 | 0,0326 / 0,0302 |
| k1 = 1,5 | 0,0290 / 0,0241 | 0,0272 / 0,0295 | 0,0326 / 0,0298 |
| k1 = 2,0 | 0,0290 / 0,0234 | **0,0326 / 0,0303** | 0,0326 / 0,0296 |

**Escolhida: k1 = 2,0 e b = 0,75**, pelo desempate do MRR\@20. Quatro
combinações empatam no maior Recall\@10, e o MRR\@20 separa a escolhida da
segunda por 0,0001. O padrão da biblioteca, k1 = 1,5 e b = 0,75, ficou em 0,0272.

O que isso diz, e o que não diz:

- **A grade é quase plana.** Entre a pior e a melhor combinação, o Recall\@10
  varia 0,0054, o que equivale a meio item em 92. O desempate pelo MRR\@20 é
  menor que a sensibilidade do próprio MRR\@20 à ordem dos empates do BM25, que
  na combinação escolhida chega a 0,0326. A escolha cumpre a regra
  pré-registrada, mas não aponta uma combinação melhor que as outras.
- **k1 ficou na borda da grade.** Com b fixo, o Recall\@10 nunca cai quando k1
  sobe, então o melhor valor pode estar acima de 2,0. A grade foi fixada antes
  de rodar e não é estendida depois de ver o resultado. Como os degraus são de
  meio item, o custo de não estender é pequeno, e fica declarado como limitação.
- Nenhum dos 12 valores muda a leitura do R1: o BM25 fica entre 0,027 e 0,033
  em qualquer combinação, contra 0,086 do Arctic no ensaio de três modelos.

O arquivo de saída fica em `dados-dominio/`, fora do repositório, com o resumo
SHA-256 `69d8336c164c94d4ae4af16f99c672086a9159f25601664087920de75ad6e92d`.

## Critério de revisão

- Antes de medir: se as 12 combinações empatarem em Recall\@10 e em MRR\@20, a
  escolha cai no padrão, e isso é relatado. Não aconteceu: o empate se desfez
  pelo MRR\@20.
- Depois de medir: nada muda.

## Backlinks

- [[2026-11-24-limiares-de-aceitacao-r1-r2]]
- [[2026-12-03-execucao-da-bateria]]
- [[2026-12-05-r1-por-precisao-julgada]]
