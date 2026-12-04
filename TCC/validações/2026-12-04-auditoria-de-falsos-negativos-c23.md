---
tipo: validação
data: 2026-12-04
alvo: "R1 na escala nacional: quanto do chão do Recall@10 é falso negativo do gabarito"
participantes: [autor, como julgador]
tags: [validação, c23, r1, auditoria, falsos-negativos, julgamento-cego]
status: concluída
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

O julgamento terminou em 04/12/2026, com os 298 pares respondidos. A chave só
foi aberta depois do último. O *pool* teve de 10 a 20 descrições por item,
mediana de 15,5, e nenhuma descrição vazia apareceu no topo.

| Métrica | E5 | BM25 |
|---|---|---|
| Taxa de buracos | 0,68 (96 de 142 decididos) | 0,60 (80 de 133) |
| Itens com falso negativo (de 20) | 19 | 18 |
| Precisão por julgamento no top-10 | 0,68 | 0,60 |
| Concordância com o controle | 3 de 3 decididos | sem rotulado no topo |
| Indecisão | 7,6% | 13,6% |

O controle teve 4 descrições rotuladas no *pool*, todas vindas do E5: três
julgadas "sim", uma "não dá para saber" e nenhuma "não". O BM25 não pôs nenhuma
descrição rotulada entre os seus 10 primeiros nesses 20 itens.

**Sensibilidade.** O julgador deixou observação em 185 dos 298 pares, várias
delas em respostas "sim". Duas leituras extremas cercam o resultado:

| Leitura | E5: itens com falso negativo | BM25: itens com falso negativo |
|---|---|---|
| Estrita: só "sim" sem nenhuma observação | 17 | 15 |
| Leniente: "não dá para saber" conta como "sim" | 19 | 19 |

Pelo critério de leitura, o chão seria do sistema se menos de 2 dos 20 itens
tivessem falso negativo. Nas duas leituras, a contagem passa de 15. O chão do
Recall\@10 vem do gabarito, e o julgamento raso de um *pool* da partição de
medição passa a ser a proposta para o R1 que decide, a levar à orientação com
a C23.

## Observações

Os 20 itens são poucos para estimar uma taxa com precisão. A auditoria serve
para decidir a ordem de grandeza: se o problema existe e se compensa gastar o
tempo da servidora.

As observações do julgador mostram três situações em que a mesma pergunta teve
respostas diferentes. Elas precisam de regra escrita antes do julgamento que
decide:

1. **Quantidade por embalagem.** Pacote com metade das unidades pedidas foi
   julgado "sim" num item e "não" em outro; embalagem em gramas, para item
   pedido em unidades, foi "não". O protocolo deixa a unidade de fora, e a
   embalagem é unidade de fornecimento.
2. **Atributo que a descrição candidata não menciona.** Às vezes "sim", às vezes
   "não dá para saber". Num item, a mesma observação, a falta de dois
   atributos, recebeu as três respostas.
3. **Medida próxima de uma especificação "aproximada".** Uma diferença de 10 mm
   foi aceita num candidato e recusada em outros dois do mesmo item.

Atributo contraditório, como capacidade, cor, ponta ou material diferentes, foi
julgado "não" de forma consistente.

Alguns "sim" parecem deslizes de leitura, como forma do produto diferente da
pedida. As respostas não foram corrigidas: depois de aberta a chave, com pares
apontados um a um, qualquer releitura sai contaminada. O registro fica como foi
respondido, com a faixa estrita e leniente acima.

O julgamento que decide, se vier, precisa de um guia com as três regras, e
quem as fixa é a servidora (C5), porque é dela o critério do que serve para a
pesquisa de preços. As respostas, a chave e as observações ficam em
`dados-dominio/`, fora do versionamento.

## O que muda por causa disto

- O resultado vai à orientação junto com as quatro decisões da C23.
- Se a precisão por julgamento passar a decidir o R1, esta mesma definição de
  "mesmo produto" é a usada no julgamento da partição de medição.

## Backlinks

- [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]]
- [[../decisões/2026-12-04-texto-da-consulta]]
- [[../sessões/2026-12-03]]
