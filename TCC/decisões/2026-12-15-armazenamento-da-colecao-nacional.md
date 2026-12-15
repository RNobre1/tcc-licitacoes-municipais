---
tipo: decisão
data: 2026-12-15
status: aceita pelo autor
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

## Backlinks

- [[2026-12-15-modelo-do-sistema]]
- [[2026-12-03-execucao-da-bateria]]
- `docs/pesquisas/armazenamento-da-colecao-nacional.md`
- `docs/pesquisas/hospedagem-para-uso-remoto.md`
