---
tipo: decisão
data: 2026-12-05
status: aceita
tags: [decisão-relevante, avaliação, r1, c23, c11, c17, julgamento-cego, precisão]
---

# O R1 passa a ser decidido pela precisão no top-10, julgada às cegas

## Contexto

Na escala nacional, o Recall\@10 dos dois métodos ficou abaixo de 0,05 na
partição de ajuste, menor que a própria margem do C11 (C23). A auditoria de
04/12 mediu de onde vem esse chão: das descrições sem rótulo entre os dez
primeiros, o autor julgou "mesmo produto" 68% no E5 e 60% no BM25, e houve
falso negativo no topo em 19 dos 20 itens no E5 e em 18 no BM25. O critério
fixado antes do julgamento era menos de 2. O chão vem do gabarito: a servidora
escolheu poucos preços entre muitos que serviriam, e o Recall\@10 conta os
outros como erro.

Com esse instrumento, o teste do R1 tende a dar empate ou inconclusivo, qualquer
que seja o sistema. Na noite de 04/12, o autor autorizou mudar o que decide o
R1 sem esperar a reunião com a orientação, para não travar a medição. As cinco
escolhas abaixo foram feitas por ele em 05/12, uma a uma, com a recomendação e
o custo de cada opção à vista.

A investigação está em `docs/pesquisas/r1-na-escala-nacional.md`, e a
auditoria em [[../validações/2026-12-04-auditoria-de-falsos-negativos-c23]].

## Opções consideradas

| Ponto | Opções | Escolha |
|---|---|---|
| O que decide o R1 | Recall\@10 com regra de chão; precisão no top-10 julgada; as duas como co-primárias | Precisão no top-10 julgada |
| Quem julga | A servidora, o *pool* inteiro; o autor, o *pool* inteiro, e a servidora, uma amostra; só o autor | O autor julga o *pool* inteiro e a servidora, uma amostra de cerca de 100 pares |
| *Pool* | Só o finalista; o finalista e o BM25; todos os modelos | O finalista e o BM25 |
| Limiar | Os do C11; limiar novo | Os do C11 |
| "Não dá para saber" | Conta como "não"; fica fora da conta; conta como "sim" | Conta como "não", e a fração sobre os decididos é relatada como sensibilidade |

## Decisão

**A métrica.** Para cada item e método, a precisão no top-10 (P\@10) é a fração
das dez primeiras posições ocupadas por um preço cuja descrição foi julgada o
mesmo produto do item. A posição conta, e não a descrição distinta: cada preço
na tela é uma observação que a servidora pode usar na pesquisa. A precisão por
descrição distinta, a da auditoria, é relatada ao lado.

- **Empates** seguem a regra de 26/11: valor esperado sobre as ordens dentro
  dos grupos de escore igual. Se o grupo que atravessa a décima posição tiver
  mais de 20 preços, julgam-se as descrições de 20 deles, sorteados com semente
  gravada, e a fração de relevantes do grupo é estimada por essa amostra. O
  número de itens em que isso acontece é relatado.
- Quando o espaço de busca do item tem menos de dez preços, o denominador segue
  10. Os dois métodos devolvem, então, o mesmo conjunto, e a diferença do item é
  zero. Esses itens são contados.
- O julgamento é por descrição. Uma descrição julgada vale para todas as
  posições em que aparece, nos dois métodos.

**O contraste.** Um só, como no C11: o finalista contra o BM25 ajustado, em
P\@10, sobre os 139 itens da partição de medição, pela diferença pareada por
item.

- **R1 é aceito** se o limite inferior do intervalo de 95% da diferença passar
  de **0,05**.
- **Empate** só se declara se o intervalo de 90% couber em **±0,08**. Fora disso,
  o resultado é inconclusivo.
- O intervalo é por reamostragem dos itens, 10.000 reamostras e semente fixa. O
  p-valor por permutação pareada entra como conferência, e o resultado por
  relatório de cotação é relatado ao lado.

O finalista segue escolhido no ajuste pelo maior Recall\@10, com desempate pelo
MRR\@20, como o C11 pré-registrou.

**O *pool*.** Para cada item da medição, a união das descrições distintas que o
finalista e o BM25 põem entre os dez primeiros, mais as do grupo empatado na
décima posição. Descrição vazia não é julgada e é contada à parte.

**O julgamento.**

- A pergunta é a da auditoria: *a descrição candidata é o mesmo produto do
  item, com especificação compatível?* As respostas são sim, não e "não dá para
  saber".
- **Cegueira:** o julgador não vê método, posto, preço, unidade, fonte nem
  rótulo. Itens e candidatos aparecem em ordem sorteada. A chave que liga cada
  par ao método fica num arquivo separado, aberto só depois do último
  julgamento dos dois julgadores.
- Os preços que a servidora escolheu e que caem no *pool* entram misturados,
  como controle.
- **"Não dá para saber" conta como "não"** no número que decide. A P\@10 sobre
  as posições decididas é a sensibilidade.
- **Guia.** As três situações que a auditoria deixou sem regra (quantidade por
  embalagem, atributo ausente e medida aproximada) são fixadas com a servidora
  em 06/12, antes de ela julgar. O guia vale para os dois julgadores.

**Os julgadores.**

- O autor julga o *pool* inteiro, depois de 06/12, com o guia.
- A servidora julga, em 06/12, uma amostra de itens inteiros, sorteados até
  somar ao menos 100 pares. O item inteiro, porque ela lê a especificação uma
  vez e julga os candidatos em seguida. O autor não acompanha as respostas dela.
- Relata-se a concordância nos pares que os dois julgaram: a proporção de
  acordo e o kappa de Cohen, com três categorias e com duas (sim contra o
  resto), cada um com intervalo de 95% por reamostragem de itens. Relata-se
  também a P\@10 dos dois métodos na amostra, com o julgamento de cada um.

**O Recall\@10** fica como diagnóstico, com a regra de chão proposta na C23: se o
maior dos dois Recall\@10 ficar abaixo de 0,08, ele é lido como "inconclusivo
pelo instrumento", e não como empate.

## Justificativa

- **O chão é do gabarito.** Com falso negativo no topo em quase todos os itens,
  o Recall\@10 mede mais a escolha da servidora do que o sistema. O julgamento
  do que os dois métodos devolvem não depende de quais preços ela escolheu.
- **O autor julga o *pool* inteiro por custo.** São cerca de 139 itens com 15
  descrições cada, na mediana da auditoria: perto de 2.150 pares. A servidora não
  tem esse tempo. A cegueira protege do viés mais direto, que é favorecer o
  próprio sistema, porque o julgador não sabe de que método veio cada
  descrição. A amostra dela mede quanto o "sim" do autor vale como o "sim" de
  quem faz a pesquisa de preços.
- **Dois métodos no *pool*** bastam ao contraste do C11. Cada método a mais
  multiplica o julgamento.
- **Os limiares do C11** foram fixados antes de qualquer medição. Trocá-los agora,
  depois de ver o ajuste, seria escolher a régua olhando o resultado.
- **"Não dá para saber" como "não"** é a leitura conservadora: descrição que não
  permite decidir também não serve para a pesquisa de preços.
- **O poder.** Na auditoria, o desvio-padrão da diferença pareada de precisão
  entre o E5 e o BM25 foi de cerca de 0,34, em 20 itens do ajuste, contando por
  descrição distinta. Com 139 itens, a diferença mínima detectável, a 95% e com
  80% de poder, fica perto de 0,08. Somada à margem de 0,05, a barra prática para
  aceitar o R1 com 80% de chance fica perto de 0,13. O critério de revisão do
  C11, diferença mínima detectável acima de cerca de treze pontos, não é
  atingido. A estimativa vem de 20 itens e pode mudar na medição.

## Consequência

- **Ferramental** (ticket da precisão julgada):
  - a execução da medição roda só o R1, sem calcular o R2, porque o vocabulário de
    unidades (D11) e os limites das faixas (C15) seguem abertos;
  - comandos de exportação do *pool* cego e da página de julgamento, com a chave
    separada;
  - o cálculo da P\@10, do contraste e da concordância.
- **A partição de medição roda** depois que o finalista sair do ajuste com os
  quatro modelos, e depois do ajuste do BM25 por grade
  ([[2026-12-05-ajuste-do-bm25-por-grade]]).
- **A C18**, descrição idêntica à de um preço escolhido que a servidora não
  escolheu, deixa de pesar no R1 que decide: o julgamento é por descrição, e a
  descrição idêntica recebe o mesmo julgamento. Segue valendo para o Recall\@10
  diagnóstico.
- **A C5** é antecipada em parte: o julgamento às cegas da servidora, que era do
  TCC II, começa com a amostra de 06/12. A observação de uso segue no TCC II.
- O texto do TCC I muda no critério de aceitação de R1, no capítulo de
  metodologia, e na linha do R1 da tabela de resultados esperados.

**Ponto que dependia do autor.** O C11 diz que empate ou perda não refutam o
R1, por causa do viés do gabarito a favor da busca por palavra. Com o
julgamento, esse viés sai do instrumento, e um empate ou uma perda passam a ser
evidência contra o R1. O autor decidiu em 05/12, antes de qualquer julgamento,
que a cláusula cai para a P\@10 julgada e fica só no Recall\@10 diagnóstico
([[2026-12-05-empate-ou-perda-no-r1-julgado]]). O relato da concordância também
foi fixado ([[2026-12-05-relato-da-concordancia]]).

## Critério de revisão

- **Antes de abrir a chave:** se a regra fixada com a servidora exigir o que o
  par não mostra, como o preço ou a unidade, a pergunta muda e o *pool* é julgado
  de novo, do zero.
- **Depois de abrir a chave:** nada muda. Uma nova escolha exige um novo
  conjunto de medição.

## Backlinks

- [[2026-11-24-limiares-de-aceitacao-r1-r2]]
- [[2026-11-26-empates-na-avaliacao]]
- [[2026-12-04-texto-da-consulta]]
- [[2026-12-05-ajuste-do-bm25-por-grade]]
- [[../validações/2026-12-04-auditoria-de-falsos-negativos-c23]]
