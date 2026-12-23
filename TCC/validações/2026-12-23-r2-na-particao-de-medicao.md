---
tipo: validação
data: 2026-12-23
alvo: "R2 e ganho da âncora de preço, G(σ), na partição de medição"
participantes: [autor]
tags: [validação, r2, g-sigma, c15, c24, medição, âncora-de-preço, rf23]
status: concluída
---

# Validação: o R2 e o G(σ) na partição de medição

## Pergunta

O preço que a servidora já conhece explica o acerto da busca, ou melhora a ordem
dos candidatos? É a medição que esperava os limites das faixas, fixados em 23/12
(C15).

## Configuração

- Partição: os 139 itens de medição, com o resumo SHA-256 da partição
  `2c2e7bd50913b30ad3ab1b4f336178e19a3c0514c2f4acdf2a6007d3606eb6ad`, o mesmo de
  05/12.
- Versão: `master` no commit d331f5b. O programa é o da rodada de 05/12, com o
  Arctic como finalista e o BM25 ajustado, em busca exata sobre a base nacional.
- Faixas de comparabilidade: 0,80 e 0,60, fixadas antes da medição.
- Ruído: 200 sorteios por item em cada nível, 10.000 reamostras, semente 42.
- O R2 foi medido **uma vez**. Nenhum parâmetro foi mudado depois.

**Contraprova.** A mesma execução recalcula o R1 diagnóstico, e todos os valores
saem iguais aos gravados em 05/12: só o R2 e os carimbos de data são diferentes.
Uma repetição com os mesmos comandos, para guardar o resultado de cada item, deu
os mesmos números. É dela que saem os intervalos do G(σ), que o programa não
calcula.

## Resultado

**R2 não aceito.** Pelo critério pré-registrado:

| Condição | Resultado | Vale? |
|---|---|---|
| R1 aceito | não aceito no Recall\@10, a métrica das três condições; na precisão julgada às cegas em 14/12, inconclusivo | não |
| Sistema acima do só-preço com σ = 0,25 | +0,0701, intervalo de 95% de 0,035 a 0,110 | sim |
| Ganho sobre o BM25 nos itens difíceis | +0,0274, intervalo de 95% de −0,008 a 0,065 | não |

Como no ajuste, o só-preço praticamente não acha preço relevante entre os dez
primeiros, e nenhum item é fácil. Por isso a terceira condição é o próprio
contraste do R1 diagnóstico. O critério não tem cláusula de refutação, então o R2
não se declara refutado.

O critério do R2 é de 24/11, quando o R1 se decidia pelo Recall\@10. Em 05/12 o R1
passou a ser decidido pela precisão julgada (C23), e o pré-registro do R2 não foi
refeito. "O R2 se reduz ao R1" vale, então, para o R1 no Recall\@10, e não para o
julgado. O veredito é o mesmo nas duas leituras, porque o R1 não é aceito em nenhuma.

**O ganho da âncora, G(σ), não se distingue de zero:**

| σ | Ajuste (92 itens) | Medição (139 itens) | IC 95% na medição |
|---|---|---|---|
| 0 | 0,0036 | 0,0071 | −0,016 a 0,031 |
| 0,10 | 0,0038 | 0,0070 | −0,016 a 0,031 |
| 0,25 | 0,0037 | 0,0060 | −0,017 a 0,030 |
| 0,50 | 0,0015 | 0,0063 | −0,016 a 0,030 |
| 1,00 | −0,0015 | 0,0069 | −0,015 a 0,030 |

- 0,0060 equivale a menos de um item em 139.
- Na medição o ganho não cai com o ruído, o que se esperaria se ele viesse da
  precisão do preço informado.
- O teto é baixo: em média sobre os sorteios dos empates, cerca de 7 dos 139 itens
  têm um preço escolhido entre a 11ª e a 20ª posição, que é onde a reordenação
  poderia ajudar. No ajuste, são cerca de 5 dos 92.
- 66,4% dos vinte primeiros candidatos têm a proximidade de preço definida, contra
  61,4% no ajuste.

## Análise exploratória, feita depois de ver o resultado

O ganho não cair com o ruído levou a separar as duas coisas que a âncora faz: pôr
na frente, dentro da faixa, o candidato com preço e com a mesma unidade do item, e
ordenar esses candidatos pela proximidade do preço.

| | Ajuste | Medição |
|---|---|---|
| Só a unidade | 0,0199 (0,004 a 0,042) | 0,0081 (−0,014 a 0,031) |
| O que o preço soma à unidade, σ = 0,25 | −0,0162 (−0,039 a −0,001) | −0,0020 (−0,010 a 0,006) |

Nos dois subconjuntos, a estimativa do ganho está na unidade, e o preço não
acrescenta nada a ela. Na medição, nenhuma das duas parcelas se distingue de zero.
Os números do ajuste foram refeitos sobre os vinte candidatos gravados, sem sortear
de novo os empates da vigésima posição, e reproduzem os cinco valores de G(σ).

**Isto não estava previsto e não decide nada.** O Recall\@10 só conta os preços que
a servidora escolheu, e o preço esperado pode ajudá-la de um jeito que essa medida
não enxerga, como descartar um candidato pelo preço. A pergunta fica aberta no
backlog (D36). O teste de campo pode respondê-la, porque o sistema passou a guardar
a lista mostrada, a ordem e o preço esperado (D33).

## Conferência independente

No mesmo dia, uma revisão separada, feita com ferramenta de IA e sem usar os scripts
de análise da medição, refez as contas a partir dos candidatos gravados, com a
ordenação do RF23 reescrita e sementes próprias. Todos os valores bateram, menos a contagem do teto, que estava na ordem gravada (6 de 139 e 4
de 92) e ignorava o sorteio dos empates. A contagem acima já é a corrigida. A busca
vetorial não foi refeita: os candidatos e as semelhanças vêm dos arquivos da rodada.

## O que muda por causa disto

- A última medição da avaliação automática está feita. O texto relata o R2 e o G(σ)
  nas duas partições.
- Nada muda no sistema: a ordenação do RF23 continua como está durante a sessão do
  R3 e o teste de campo.
- Os arquivos por item ficam fora do repositório, em `dados-dominio/`.

## Backlinks

- [[2026-12-23-limites-das-faixas-no-ajuste]]
- [[2026-12-05-rodada-de-ajuste-da-bateria]]
- [[2026-12-14-r1-julgado]]
- [[../decisões/2026-12-23-limites-das-faixas]]
- [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]]
