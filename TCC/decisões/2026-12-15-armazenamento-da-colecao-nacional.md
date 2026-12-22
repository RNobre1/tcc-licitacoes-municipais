---
tipo: decisão
data: 2026-12-15
status: aceita pelo autor, revista em 15/12 com quantização binária de 1,5 bit
tags: [decisão-relevante, arquitetura, a7, qdrant, armazenamento, banco-de-dados]
---

# A coleção nacional fica no Qdrant com um ponto por item, em FP32 no disco

## Contexto

A A7 estava aberta desde 26/11, à espera de medição. Ela pergunta como guardar a
coleção nacional no Qdrant numa máquina de 16 GiB. A medição de 15/12 está em
`docs/pesquisas/armazenamento-da-colecao-nacional.md`. Ela usou amostras de 1 e
2 milhões de pontos com os vetores reais do Arctic, o modelo do sistema
([[2026-12-15-modelo-do-sistema]]).

Os números que decidem, extrapolados para a coleção inteira:

| | Um ponto por item | Um ponto por descrição distinta |
|---|---|---|
| Pontos | 16.407.848 | 9.929.067 |
| Disco em regime (FP32 em disco, HNSW) | 53,5 GiB | 32,4 GiB |
| Pico de disco na carga | 88,3 GiB | 53,4 GiB |
| RAM anônima do Qdrant | 3,9 GiB | 2,4 GiB |
| Carga | cerca de 3,1 h | cerca de 1,9 h |

Com `hnsw_ef` = 200, o Recall\@10 contra a busca exata ficou entre 0,997 e
1,000, com e sem filtro. A mediana do servidor ficou entre 35 e 44 ms com a
memória apertada. A quantização int8 foi descartada, porque morreu por falta de
memória dentro do limite de 1.280 MB. O binário de 2 bits com rescore ficou como
plano B.

A forma de guardar os vetores, FP32 em disco com HNSW, era consenso. A dúvida era
o desenho. A nota da medição recomendava um ponto por descrição, que cabia no
disco sem apagar nada.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| Um ponto por item | O filtro por janela, unidade, estado e modalidade é exato, no próprio Qdrant; o código de indexação e de busca já faz isso; a unidade é a linha de preço, a mesma do R1 e da C31 | 53,5 GiB em regime; a carga só cabia apagando antes os vetores dos três modelos não finalistas |
| Um ponto por descrição distinta | 39,5% menos pontos e disco; cabia sem apagar nada; permitiria uma máquina de 8 GB | Um ponto agrupa itens com datas, unidades e modalidades diferentes, e o filtro vira aproximado, refeito no PostgreSQL com sobrebusca. O recall desse caminho nunca foi medido. Exige código novo na indexação, no filtro e na hidratação |

## Decisão

**Escolhida:** um ponto por item, com os vetores em FP32 no disco, HNSW padrão
(m = 16, `ef_construct` = 100) e `hnsw_ef` = 200 na consulta, sem quantização.

## Justificativa

O filtro estruturado obrigatório com busca semântica é o centro do recorte de
banco de dados do trabalho. A medição que escolheu o Qdrant foi justamente sobre
recall sob filtro: com filtro de 1%, a extensão vetorial do relacional recuperava
6% dos vizinhos, contra 99,96%. Fazer esse filtro aproximado e completá-lo
no relacional trocaria um caminho medido por um caminho não medido, no ponto que
o trabalho defende.

A unidade também pesa. A servidora escolhe linhas de preço, não descrições. Duas
linhas com a mesma descrição são compras diferentes, com preço, data e órgão
próprios. O arnês do R1 e o da C31 contam posição por linha, com os empates de
vetores idênticos tratados como grupo. O índice do sistema, com um ponto por
item, fica na mesma unidade da avaliação.

O custo era o disco. Ele foi resolvido na mesma data: os vetores locais dos três
modelos não finalistas foram apagados depois da C31, e as cópias seguem no
Drive, conferidas por MD5 (C30). O disco livre passou de 79 para 164 GiB.

## Consequência

- O índice definitivo é construído com um ponto por item, a partir dos vetores
  do Arctic já calculados na bateria, um por descrição distinta e replicados
  para cada item. Não há recodificação.
- A configuração da coleção passa a ter os vetores em disco e `hnsw_ef` = 200,
  com teste antes da mudança.
- Descrições idênticas podem ocupar várias posições do top-10. Como cada uma é
  uma linha de preço diferente, isso é comportamento esperado, e não defeito.
  Agrupar na tela é decisão de interface, se aparecer.
- A hospedagem (A8) passa a exigir 16 GB de RAM e cerca de 160 GiB de disco,
  segundo o complemento 3 da nota de hospedagem.

## Critério de revisão

- A latência medida na máquina de uso passar de 100 ms de mediana sob filtro:
  passa-se ao binário de 2 bits com rescore, já medido.
- A carga na escala inteira desmentir a extrapolação linear de 2 milhões de
  pontos, em disco ou em memória.
- A hospedagem só ter máquina de 8 GB: o desenho por descrição volta à mesa, e
  então com o recall sob filtro medido antes.

## Revisão de 15/12: quantização binária de 1,5 bit com rescore

**O que disparou.** Na coleção real, construída em 15/12, a consulta inédita
levou 1,5 s de mediana no servidor, limitada pelo disco. O primeiro critério de
revisão, 100 ms, disparou. O remédio que ele previa, o binário de 2 bits, podia
não caber na VM de 8 GiB, que também roda o PostgreSQL. O autor autorizou medir
o binário de 1,5 e o de 2 bits na própria coleção, de forma reversível, com uma
regra fixada antes: adota-se só se couber na VM e o recall der pelo menos 0,99
contra a busca exata.

**Como foi medido.** As 231 consultas da bateria, janela de 12 meses, limite de
20, `hnsw_ef` = 200. O recall é contra a busca exata em numpy sobre os vetores
FP32, com empates de escore contados como acerto. A latência é a do servidor,
num grupo de 33 consultas inéditas. A quantização foi ligada e trocada por
`PATCH` na coleção existente, sem recarregar vetor.

| Configuração | Recall\@10 | Recall\@20 | Latência inédita: mediana, p95 |
|---|---|---|---|
| FP32, como decidido | 0,9957 | 0,9978 | 3.154 ms, 4.082 ms |
| 1,5 bit, sem rescore | 0,9944 | 0,9965 | 42 ms, 213 ms |
| 1,5 bit, rescore, sobreamostragem 3 | 0,9957 | 0,9978 | 43 ms, 70 ms |
| 2 bits, rescore, sobreamostragem 3 | 0,9970 | 0,9991 | 43 ms, 78 ms |

Depois do último `PATCH`, já com 1,5 bit, a verificação deu Recall\@10 de
0,9965 e Recall\@20 de 0,9970. As 33 inéditas, medidas depois de cerca de 2,5 h
de ociosidade, tiveram mediana de 71 ms; as cinco primeiras, que trouxeram a
memória de volta do swap, 184 ms. As 198 consultas restantes tiveram mediana de
29 ms.

**Memória.** O `memory: pinned` do Qdrant não fixa a memória: nenhuma página
ficou travada, e parte dos vetores quantizados vai para o swap da VM. Com 1,5
bit, o processo ocupa cerca de 6,0 GiB somando memória e swap; com 2 bits, 6,8
GiB. O pior momento foi a reconstrução, com 1,98 GiB disponíveis no de 1,5 bit e
1,84 GiB no de 2 bits. Nenhuma das guardas da medição disparou. O disco passou de
54,4 para 57,1 GiB.

**Escolhida pelo autor em 15/12:** binário de 1,5 bit, `memory: pinned`, com
rescore e sobreamostragem 3 na consulta. O recall ficou igual ao do FP32, acima
do limiar de 0,99, e a mediana caiu de 3,2 s para 43 ms, abaixo dos 100 ms do
critério.

**Por que não o de 2 bits.** O recall é um pouco maior, mas ocupa 0,8 GiB a mais
numa VM que já trabalha com swap, e a latência é a mesma.

**Errata de 22/12.** A tabela de memória da pesquisa registra 5,9 GiB no de 1,5 bit e 6,6 GiB no de 2 bits, uma diferença de 0,7 GiB. Os valores de 6,0 e 6,8 GiB e a diferença de 0,8 GiB não têm leitura bruta registrada. O texto do TCC usa os da tabela.

**Consequências da revisão.**

- A busca exata da avaliação não muda: ela é em numpy, fora do Qdrant. Muda o
  índice do sistema, que passa a ser aproximado em duas etapas, a quantizada e o
  rescore com os vetores FP32.
- O código de criação da coleção e os parâmetros da busca passaram a declarar
  a quantização na mesma data, com teste. A guarda do código aceita a
  quantização tanto na configuração do vetor, que é como o código cria a
  coleção, quanto na da coleção, que é como o `PATCH` a aplicou, e a coleção
  real passa por ela.
- A tela pede ao Qdrant o dobro dos candidatos que mostra, 40 para 20, e com a
  sobreamostragem 3 reavalia 120 vetores, contra os 60 da medição. Pelo caminho
  da tela, em 20 consultas inéditas, a mediana do servidor ficou em 74 ms,
  contra 50 ms com 20 candidatos, ainda abaixo do critério.
- A primeira busca depois de horas sem uso pode levar algumas centenas de
  milissegundos, enquanto a memória volta do swap.

**Novo critério de revisão.**

- Se a VM começar a matar processos por falta de memória, a quantização é
  desligada e a coleção volta ao FP32 em disco, que continua guardado e serve
  de volta atrás.
- Se a mediana das consultas inéditas, pelo caminho da tela, passar de 100 ms,
  a decisão é reaberta. Voltar ao FP32 não resolveria, porque ele é mais lento;
  as saídas são pedir menos candidatos ao Qdrant, baixar a sobreamostragem ou
  reduzir os segmentos, cada uma medida antes.

## Backlinks

- [[2026-12-15-modelo-do-sistema]]
- [[2026-12-03-execucao-da-bateria]]
- `docs/pesquisas/armazenamento-da-colecao-nacional.md`
- `docs/pesquisas/hospedagem-para-uso-remoto.md`
