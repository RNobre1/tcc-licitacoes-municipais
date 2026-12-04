---
tipo: validação
data: 2026-12-04
alvo: "R1 na escala nacional: quanto do chão do Recall@10 é falso negativo do gabarito"
participantes: [autor, como julgador]
tags: [validação, c23, r1, auditoria, falsos-negativos, julgamento-cego]
status: protocolo fixado, julgamento pendente
---

# Validação: auditoria de falsos negativos no topo (C23)

## Pergunta

Entre os primeiros resultados do E5 e do BM25 na partição de ajuste, quantos
preços sem rótulo descrevem o mesmo produto do item demandado?

O Recall\@10 dos dois métodos ficou abaixo de 0,05 no ajuste. A pesquisa da C23
mostrou que um gabarito raso, montado a partir de uma ferramenta de busca por
palavra, produz esse chão mesmo quando o sistema acerta. Esta auditoria mede o
tamanho do efeito antes de qualquer decisão sobre a partição de medição.

## Configuração

O protocolo abaixo foi fixado em 04/12/2026, antes do julgamento.

- Versão do sistema: arnês nacional do `master` em 04/12, com a consulta da C22,
  nome seguido da especificação.
- Itens: 20 itens da partição de ajuste, sorteados com a semente 20261204 sobre
  a lista ordenada pelo identificador. A partição de medição não é tocada.
- Métodos: o E5, multilingual-E5-base na revisão fixada, e o BM25 com k1 = 1,5,
  b = 0,75 e epsilon = 0,25.
- Espaço de busca: o C(q) de cada item, a janela de 12 meses até a data da
  pesquisa nas modalidades 6, 7 e 8, o mesmo do R1.
- Profundidade: os 10 primeiros itens de cada método, reduzidos a descrições
  distintas. O par a julgar é (consulta, descrição candidata), e a união dos dois
  métodos forma o *pool* do item.
- Descrição vazia não é julgada. Ela é contada à parte.
- Dados: reais, guardados em `dados-dominio/`, fora do versionamento. Nada desta
  nota traz descrição, valor ou data de pesquisa real.

## Como foi medido

**Julgador.** O autor, por decisão de 04/12. A nota de pesquisa previa a
servidora. A troca tem um motivo de custo: a auditoria só dimensiona o problema,
e o tempo da servidora fica para o julgamento que decide, se ele vier (C5). A
limitação fica declarada: o autor não é a fonte de domínio.

**Cegueira.** O julgador não vê o método, o posto, o preço, a unidade, a fonte
nem o rótulo. Os itens aparecem em ordem aleatória, e os candidatos de cada item
também. A chave que liga cada par ao método e ao rótulo fica num arquivo
separado, que só é aberto depois do último julgamento.

**Pergunta ao julgador**, a mesma para todos os pares: *a descrição candidata é
o mesmo produto do item, com especificação compatível?* Há três respostas: sim,
não e "não dá para saber", esta quando a descrição é pobre demais para decidir.
Preço e unidade ficam de fora de propósito, porque o RF23 e o R2 já tratam deles
à parte, e o R1 mede só a recuperação pela descrição.

**Controle.** Os preços que a servidora escolheu e que aparecem no *pool* entram
misturados, sem marca. Um "não" num deles indica problema na definição ou no
julgamento.

**O que se calcula**, depois de aberta a chave:

| Medida | Definição |
|---|---|
| Taxa de buracos, por método | Das descrições sem rótulo no top-10, a fração julgada "sim" |
| Itens com falso negativo, por método | Quantos dos 20 itens têm ao menos uma descrição sem rótulo julgada "sim" no top-10 |
| Precisão por julgamento, por método | Das descrições do top-10, a fração julgada "sim", com ou sem rótulo |
| Concordância com o controle | Dos rotulados no *pool*, a fração julgada "sim" |
| Indecisão | A fração de "não dá para saber", que fica fora das frações acima e é relatada à parte |

**Critério de leitura.** Vem da nota de pesquisa (§6.7) e vai à orientação
junto com o resultado. Se menos de 1 em cada 10 itens tiver falso negativo no
topo, o chão é do sistema, e não do rótulo. Nesse caso fica o Recall\@10 com a
regra de chão, mais os cortes fundos como diagnóstico. Acima disso, o julgamento
raso de um *pool* da partição de medição passa a ser proposto como o R1 que
decide.

## Resultado

Pendente. O julgamento ainda não começou.

| Métrica | E5 | BM25 |
|---|---|---|
| Taxa de buracos | — | — |
| Itens com falso negativo (de 20) | — | — |
| Precisão por julgamento no top-10 | — | — |
| Concordância com o controle | — | — |
| Indecisão | — | — |

## Observações

Os 20 itens são poucos para estimar uma taxa com precisão. A auditoria serve
para decidir a ordem de grandeza: se o problema existe e se compensa gastar o
tempo da servidora.

## O que muda por causa disto

- O resultado vai à orientação junto com as quatro decisões da C23.
- Se a precisão por julgamento passar a decidir o R1, esta mesma definição de
  "mesmo produto" é a usada no julgamento da partição de medição.

## Backlinks

- [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]]
- [[../decisões/2026-12-04-texto-da-consulta]]
- [[../sessões/2026-12-03]]
