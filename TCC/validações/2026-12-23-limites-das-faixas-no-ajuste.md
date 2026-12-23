---
tipo: validação
data: 2026-12-23
alvo: "Limites das faixas de comparabilidade do RF23 (C15), no subconjunto de ajuste"
participantes: [autor]
tags: [validação, rf23, c15, r2, g-sigma, ajuste, âncora-de-preço]
status: concluída
---

# Validação: os limites das faixas mudam o ganho do preço esperado?

## Pergunta

Os limites de 0,80 e 0,60 do RF23 são provisórios. Algum outro par, escolhido no
subconjunto de ajuste, faz o preço esperado ajudar mais? E o efeito pequeno do
preço, visto em 05/12, vem das faixas?

## Configuração

- Partição: os 92 itens de ajuste, com o mesmo resumo da partição de 05/12. **A
  partição de medição não foi tocada.**
- Candidatos: os vinte primeiros do Arctic gravados na rodada de 05/12. A
  semelhança é o cosseno exato entre o vetor da consulta e o do candidato, lido
  do índice. Preço e unidade vêm do banco.
- Cálculo: a função do próprio arnês, com semente 42. O par em uso foi calculado
  com 200 sorteios de ruído, e os outros, com 100.
- Limites testados: 25 pares, com o limite da faixa alta em 0,70, 0,75, 0,80,
  0,85 e 0,90 e o da média entre 0,50 e 0,85. Entrou também a ordenação sem
  faixa nenhuma, em que o preço reordena os vinte livremente.

**Contraprova.** Com 0,80 e 0,60, o cálculo reproduz os cinco valores de G(σ)
publicados em 05/12: 0,0036, 0,0038, 0,0037, 0,0015 e −0,0015. O Recall\@10 sem
âncora sai 0,0922, e não 0,0859, porque aqui os empates que atravessam a vigésima
posição ficam fixos no que foi gravado. Isso não altera a diferença que o G(σ)
mede.

## Resultado

| Limites (alta / média) | G(0,25) | IC 95% |
|---|---|---|
| 0,80 / 0,60, em uso | 0,0037 | −0,021 a 0,026 |
| 0,85 / 0,75, o maior | 0,0138 | −0,018 a 0,048 |
| 0,90 / 0,80, o menor | −0,0015 | −0,028 a 0,023 |
| Sem faixa | 0,0026 | −0,032 a 0,039 |

- **Nenhum dos 25 pares tem intervalo fora do zero.**
- O melhor par supera o atual em 0,0102, com intervalo de 95% de −0,004 a 0,034.
  É um item em 92.
- Na reamostragem dos itens, o par vencedor muda: 0,85/0,75 ganha em 38% das
  vezes, 0,75/0,50 em 22%, 0,80/0,75 em 18% e o par em uso em 12%, junto com os
  que dão a mesma ordem. Os 92 itens não estabilizam os limites.
- **O teto é baixo.** Em média sobre os sorteios dos empates, só cerca de 5 dos 92
  itens têm um preço relevante entre a 11ª e a 20ª posição, que é onde a reordenação
  poderia agir a favor. Na ordem gravada, são 4.

**A hipótese das faixas não se sustenta no ajuste.** Em 05/12, supôs-se que o
efeito era pequeno porque o preço só reordena dentro da faixa. Sem faixa nenhuma,
o ganho fica igual ou menor.

### Onde caem as semelhanças do Arctic

| | 10% | mediana | 90% |
|---|---|---|---|
| 1º candidato | 0,761 | 0,825 | 0,894 |
| 10º candidato | 0,712 | 0,782 | 0,837 |
| 20º candidato | 0,700 | 0,772 | 0,830 |
| Preços que a servidora escolheu | 0,547 | 0,654 | 0,770 |

Nos vinte primeiros, 38% estão na faixa alta, 61% na média e 1% na baixa. Em 49
dos 92 itens, os vinte ficam numa faixa só.

## Observações

- Escolher 0,85/0,75 por ter o maior número seria escolher ruído, com cara de
  ajuste.
- Os preços escolhidos pela servidora têm semelhança menor que os primeiros
  candidatos. Eles vieram de busca por palavra com termo curto, então a tabela não
  mede se as faixas correspondem à comparabilidade que ela julga.
- Os pares julgados às cegas no R1 responderiam a essa outra pergunta, mas são da
  partição de medição. Usá-los para escolher o limite contaminaria a medição do
  R2, e por isso não foram abertos aqui.

## O que muda por causa disto

- A C15 tem o que precisava para ser decidida pelo autor. **Recomendação: fixar
  0,80 e 0,60**, os limites em uso, declarando que o ajuste não distingue nenhum
  par testado. Mudaria a recomendação uma razão de uso, como a servidora não
  entender por que quase tudo aparece numa faixa só.
- Decidida a C15, o R2 e o G(σ) podem ser medidos, uma vez, na partição de
  medição. Pelo critério pré-registrado, o R2 continua não aceito, porque o R1
  saiu inconclusivo.
- O texto muda em dois pontos depois da decisão: a hipótese das faixas passa a
  resultado, e os limites deixam de ser chamados de provisórios.

## Backlinks

- [[2026-12-05-rodada-de-ajuste-da-bateria]]
- [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]]
- [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]]
