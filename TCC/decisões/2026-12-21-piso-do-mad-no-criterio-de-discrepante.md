---
tipo: decisão
data: 2026-12-21
status: aceita
tags: [pesquisa-de-preços, rf24, rf25, rn10, d13, c37]
---

# Piso no MAD do critério de preço discrepante

## Contexto

A D13, decidida em 16/12, usa o MAD sobre o logaritmo do preço, com limiar 3.
Com cinco preços ou mais, o preço acima do limiar é descartado
automaticamente; com três ou quatro, o sistema só o sinaliza. A implementação
da primeira fatia do fechamento da pesquisa (C37a) começou em 21/12, e o caso
MAD = 0 ficou de fora dela por ser decisão em aberto.

O MAD dá zero quando metade ou mais dos preços são iguais. Isso é comum em
pesquisa de preços: o mesmo preço de ata de registro aparece em vários órgãos.
Nesse caso, a distância de qualquer preço diferente da mediana é infinita, e a
regra descartaria todos eles, por menor que fosse a diferença. Em
[10; 10; 10; 10; 10; 10,50], o 10,50 sairia do cálculo.

A investigação está em `docs/pesquisas/mad-zero-no-criterio-de-discrepante.md`,
feita no Consensus em 21/12.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Com MAD = 0, só sinalizar | Simples; não descarta nada por um artefato de cálculo | Descontínua: um centavo liga ou desliga o descarte. Não cobre o MAD quase zero: em [10; 10; 10; 10,1; 10,2; 12], o 12 sai com distância de 24 |
| B. Trocar pelo desvio médio, × 1,253314 | Usado como escala quando o IQR zera (Sartore et al., 2024) | Com n − 1 preços iguais, a distância do diferente é sempre a mesma, qualquer que seja a diferença: descarta o 10,50 |
| C. Piso no MAD | Resolve os casos testados; tem precedente em estatística oficial de preços (Hidiroglou e Berthelot, 1986, via D'Orazio, 2025) | Acrescenta um parâmetro, que precisa ser justificado |
| D. Trocar por Sn ou Qn | Estimadores robustos conhecidos | Também dão zero nos exemplos e quase não ganham eficiência em n pequeno |

## Decisão

**Escolhida:** C, decidida pelo autor em 21/12.

- A escala da distância passa a ser `max(MAD; ln(1,25)/3)`, sempre, e não só
  quando o MAD é zero.
- O valor do piso é cerca de 0,0744.
- Com o limiar 3, um preço entre 80% e 125% da mediana nunca é descartado nem
  sinalizado.
- O resto da D13 não muda:
  - o logaritmo do preço;
  - a constante 1,4826;
  - o limiar 3;
  - uma passada só;
  - o descarte automático com cinco preços ou mais;
  - a sinalização com três ou quatro.
- A memória de cálculo registra quando o piso entrou na conta.

## Justificativa

- **É a única alternativa que resolve os exemplos sem criar outro defeito.**
  Com o piso, [10; 10; 10; 12; 15] descarta o 15 e mantém o 12,
  [10; 10; 10; 10; 30] descarta o 30, e [10; 10; 10; 10; 10; 10,50] não
  descarta nada.
- **O piso tem precedente.** O método de Hidiroglou e Berthelot põe uma
  constante no denominador justamente para os valores concentrados na mediana.
  A fonte foi lida em D'Orazio (2025), preprint lido inteiro. O artigo original
  de 1986 ainda não foi lido.
- **O valor do piso vem de uma regra que a D13 já cita.** Os 125% são o limite
  superior da regra do STJ, pela 4ª edição do manual. Isso é escolha de
  calibração, e não medição.
- **O problema está documentado em dado real.** Lach (2018; 2021), lidos
  inteiros, mostram o MAD zerando com muitos valores iguais e marcando como
  discrepante tudo que difere da mediana.

## Consequência

- A C37a implementa o piso antes da integração.
- A memória de cálculo diz, para cada item, se a escala usada foi o MAD ou o
  piso.
- O piso também vale quando os preços são muito concentrados sem empate, isto
  é, com MAD abaixo de 0,0744. Nesse caso ele impede descartar preço que difere
  menos de 25% da mediana. É o efeito pretendido.
- O texto, onde descrever o critério de discrepante, cita o piso e o
  precedente.
- Ficam para baixar pela CAPES:
  - Rousseeuw e Croux (1993);
  - Iglewicz e Hoaglin (1993).
- Fica para procurar: o original de Hidiroglou e Berthelot (1986).

## Critério de revisão

- A servidora dizer, em 24/12, que preço repetido de ata não deve servir de
  régua. Aí o problema passa a ser deduplicar as fontes.
- Uma medição no banco mostrar que o MAD abaixo do piso é raro, menos de 1% das
  pesquisas com cinco preços ou mais.
- Aparecer regra oficial sobre preços iguais na pesquisa.

## Backlinks

- [[2026-12-16-criterio-de-preco-discrepante]]
- [[2026-12-16-fechar-a-pesquisa-antes-do-teste-de-campo]]
