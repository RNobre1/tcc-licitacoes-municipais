---
tipo: decisão
data: 2026-12-05
status: aceita
tags: [decisão-relevante, avaliação, r2, c24, âncora-de-preço, g-sigma]
---

# O critério do R2 fica como foi pré-registrado, e o G(σ) é o resultado que discrimina

## Contexto

O R2 pergunta se o ganho do sistema vem do texto ou só de a servidora já
conhecer o preço ([[2026-11-24-limiares-de-aceitacao-r1-r2]]). Na escala
nacional, o ensaio de 04/12 mostrou que a linha de base só-preço não põe nenhum
relevante entre os dez primeiros, e nenhum item sai fácil. A segunda condição
do R2 passa sem separar nada, e a terceira repete o contraste do R1. Nessa
escala, R2 aceito se reduz a R1 aceito.

O G(σ), que mede se a âncora melhora a ordem, só é relatado. No primeiro ensaio
ele saiu igual em todos os níveis de ruído, porque a comparação de unidade
falhava em quase todos os candidatos. Com o vocabulário de unidades
([[2026-12-05-vocabulario-de-unidades]]), a rodada de ajuste com os quatro
modelos ([[../validações/2026-12-05-rodada-de-ajuste-da-bateria]]) deu:

| σ | 0 | 0,10 | 0,25 | 0,50 | 1,00 |
|---|---|---|---|---|---|
| G(σ) | 0,0036 | 0,0038 | 0,0037 | 0,0015 | −0,0015 |

A âncora age, e o ganho cai com o ruído, mas o efeito é de um terço de item em
92, mesmo com a âncora exata. A escolha muda o que o R2 afirma, então foi ao
autor.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Manter o critério pré-registrado e declarar que, nessa escala, o R2 se reduz ao R1 e o G(σ) discrimina | Não muda regra depois de ver o ajuste. A pergunta do R2 segue respondida: o preço sozinho não acha nada | O R2 deixa de testar se a âncora ajuda |
| B. Exigir, antes de medir, G(0,25) com limite inferior acima de zero | O R2 passaria a testar a âncora | É regra criada depois de ver o ajuste. Com 0,004 no ajuste, o R2 sairia quase certamente não aceito |
| C. Levar à orientação junto com a C15 | Mais uma opinião | Adia uma decisão que os dados já informam |

## Decisão

**Escolhida: A.** Decidida pelo autor em 05/12.

- O critério de aceitação do R2 não muda.
- O TCC II declara que, na escala nacional, o R2 se reduz ao R1, e relata o
  G(σ) em todos os níveis como o resultado que discrimina, com o número do
  ajuste e o da medição.
- O R2 na partição de medição continua suspenso pela C15, os limites de faixa
  do RF23.

## Justificativa

- Mudar a regra depois de ver o ajuste abriria espaço para escolher o critério
  pelo resultado.
- A pergunta do R2 tem resposta mesmo assim. Se o preço sozinho não acha nada,
  o ganho não vem só do preço.
- O G(σ) já era pré-registrado como relato, e agora mede a âncora de verdade,
  porque a unidade deixou de bloquear a proximidade.

## Consequência

- A C24 fecha no backlog. O texto do TCC I não muda: ele descreve o critério,
  que ficou igual. A declaração entra no TCC II, com os resultados.
- Fica uma hipótese, não medida, para o TCC II: o efeito pequeno pode vir de o
  preço só reordenar dentro da faixa de comparabilidade, com os limites
  provisórios de 0,80 e 0,60. A C15 decide esses limites.
- Afeta a avaliação, então vai à orientação na reunião seguinte, como
  informação. O autor decidiu sem esperar por ela, para não travar o trabalho.

## Precisão acrescentada em 23/12

"R1 aceito", aqui, é o R1 no Recall\@10, a métrica das três condições do R2, fixada
em 24/11. No mesmo dia desta decisão, o R1 passou a ser decidido pela precisão
julgada às cegas ([[2026-12-05-r1-por-precisao-julgada]]), e o critério do R2 não foi
refeito. A escolha não muda, e o resultado medido também não: o R1 não é aceito em
nenhuma das duas medidas. Ver [[../validações/2026-12-23-r2-na-particao-de-medicao]].

## Critério de revisão

- Se a C15 mudar os limites de faixa e o G(σ) do ajuste passar a ser grande, a
  leitura do R2 continua a mesma, e o número novo é relatado.
- Depois de medir: nada muda.

## Backlinks

- [[2026-11-24-limiares-de-aceitacao-r1-r2]]
- [[2026-12-04-r2-na-escala-nacional]]
- [[2026-12-05-vocabulario-de-unidades]]
- [[../validações/2026-12-05-rodada-de-ajuste-da-bateria]]
