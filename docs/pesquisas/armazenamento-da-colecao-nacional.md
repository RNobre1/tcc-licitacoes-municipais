---
tipo: pesquisa
titulo: "Como guardar a coleção nacional no Qdrant: FP32 em disco, int8 ou binário (A7)"
status: decidida pelo autor em 15/12, com um ponto por item, e não por descrição como recomendado aqui — ver TCC/decisões/2026-12-15-armazenamento-da-colecao-nacional.md. Critério de revisão disparado na coleção real em 15/12 (seção 11); quantização binária de 1,5 bit com rescore medida e adotada pelo autor na mesma data (seção 12)
criado: 2026-12-15
autor: Rafael Nobre de Souza
relacionado:
  - docs/projeto.md
  - docs/tasks/backlog.md
  - docs/pesquisas/escolha-do-banco-vetorial.md
  - docs/pesquisas/execucao-da-bateria-busca-exata-e-bm25.md
  - docs/pesquisas/r1-na-escala-nacional.md
tags: [pesquisa, qdrant, quantização, armazenamento, a7, a8, medição, arctic]
---

# Como guardar a coleção nacional no Qdrant

> **Como ler.** O que foi **medido** vem com a amostra e o número; o que é **extrapolação** vem com a
> aritmética à vista; o que é **inferência minha** está marcado \[Inf.]. Nenhum texto de descrição
> aparece aqui, só agregados. Siglas na primeira menção: A7 e A8 são itens do backlog; HNSW
> (*Hierarchical Navigable Small World*) é o grafo de vizinhança do Qdrant; FP32 é o ponto flutuante
> de 32 bits; int8 é o inteiro de 8 bits da quantização escalar; R@10 e R@100 são o Recall\@10 e o
> Recall\@100; p50 e p95 são a mediana e o percentil 95 da latência; RAM é a memória principal.

## Resumo

| Pergunta | Resposta |
| --- | --- |
| O que decidir | Como armazenar os vetores do Arctic (768 dimensões) no Qdrant: FP32 em disco com HNSW, int8 com rescore, ou binário com rescore. E o desenho: um ponto por item ou um por descrição distinta |
| Recomendação | **Um ponto por descrição distinta, FP32 em disco com HNSW, sem quantização**, com `hnsw_ef` = 200. Binário de 2 bits com rescore (sobreamostragem 3 a 5) é o plano B se a latência ou o tempo de carga incomodarem. **int8 está descartado**: precisa de mais RAM do que a máquina dá |
| A quantização muda o instrumento do R1? | **Não.** Desde a C20 (03/12) o instrumento é o numpy exato em FP32, fora do Qdrant. O índice do sistema só precisa ficar **perto** dele, e fica: com a configuração recomendada, R@10 de 0,997 a 1,000 em 2 milhões de pontos |
| Cabe em disco hoje? | Descrição distinta: **cabe** (32 GiB em regime, pico de 53 GiB na carga, contra 72 GiB livres). Um ponto por item: **só em regime** (53 GiB); o pico de 88 GiB na carga **não cabe**, a menos que se apaguem os cerca de 84 GB dos três modelos não finalistas (C30) ou que a carga seja feita em lotes (não medido) |
| O que não foi medido | Escala acima de 2 milhões de pontos, payload completo (só 2 dos 5 campos), filtros restritivos do sistema real, o filtro por item dentro de um ponto-descrição, o ONNX (outra nota) |

## 1. O que mudou desde que a A7 foi aberta

A A7 nasceu em 26/11 com duas premissas que já não valem:

1. **"Cerca de 20 milhões de pontos, 61 GB só de vetores."** A coleta terminou com 16.407.848 itens e
   **9.929.067 descrições distintas** (C20). Os vetores do Arctic em FP32 ocupam 3.072 bytes por
   ponto: 46,9 GiB para os itens e 28,4 GiB para as descrições distintas.
2. **"O índice é o instrumento do R1."** A C20 fixou o instrumento como **busca exata em numpy sobre
   os vetores FP32 de cada descrição distinta, fora do Qdrant**. A pergunta "a quantização muda a
   busca exata da avaliação?" tem, portanto, resposta estrutural (seção 5.1), e o que sobra para
   medir é **quão perto** o índice do sistema fica do instrumento.

## 2. O que foi medido e como

* **Amostra:** 1.000.000 e 2.000.000 de itens sorteados ao acaso (os vetores estão ordenados por
  texto, então um trecho contíguo seria viesado), com os vetores reais do Arctic em FP32 e as 231
  consultas da bateria. Os pontos do 1M são os primeiros do 2M.
* **Referência:** top-100 exato em numpy no **mesmo subconjunto**, com e sem filtro. O recall é
  *tie-aware* (um vizinho empatado em pontuação com o k-ésimo conta como acerto, porque há vetores
  duplicados).
* **Cenários:** `all` (sem filtro); `win12` (janela de 12 meses de `published_on` mais modalidade
  6, 7 ou 8); `narrow` (janela de 30 dias, mesma modalidade). Janelas sorteadas por consulta dentro
  do intervalo denso das datas. Todas as consultas têm pelo menos 100 candidatos.
* **Qdrant:** `v1.20.0` num container próprio (`a7-bench-qdrant`, volume `a7_bench_storage`,
  porta 6343), HNSW padrão (m = 16, `ef_construct` = 100), cosseno. Quantização com o vetor original
  em disco (`memory: cold`) e o quantizado fixado na RAM (`pinned`).
* **Latência:** a do servidor (campo `time` da resposta), porque o cliente, via redirecionamento de
  porta do OrbStack, soma ~40 ms de artefato de ACK retardado nas respostas maiores. Três passadas;
  a "1ª passada" é a fria.
* **Payload:** só `published_on` (índice de data) e `modality` (índice inteiro). O sistema real tem
  cinco campos indexados (`unit`, `state`, `published_on`, `item_kind`, `modality`), que a bateria
  não guarda; **o custo de payload aqui é um piso**.
* **Máquina:** Mac de 16 GiB; a VM do OrbStack tem 10 CPUs e no máximo 8 GiB.

## 3. Resultados medidos

### 3.1 Carga, disco e memória (2.000.000 de pontos)

| Config | Envio (s) | Índice (s) | **Carga total (s)** | Disco em regime (B/ponto) | Pico de disco na carga | RAM anônima em regime (B/ponto) |
| --- | --- | --- | --- | --- | --- | --- |
| FP32 em disco | 80 | 1.262 | **1.341** | **3.500** | 10.984 MiB (**1,65×**) | **255** |
| int8, rescore | 89 | 246 | **336** | 4.285 (medido em 1M)\* | 11.306 MiB | **1.035** |
| binário 2 bits, rescore | 77 | 139 | **215** | **3.712** | 10.613 MiB (1,50×) | **448** |

\* O 2M do int8 fechou em 5.402 B/ponto, mas com 2,0 GiB de vetores ainda num segmento mutável não
consolidado quando medi; usei os 4.285 B/ponto do 1M, que é 3.072 + 768 (int8) + ~445 de grafo,
payload e índices. A RAM em regime é a anônima do processo logo após reiniciar o container (a de
logo após a carga é 40 a 70% maior por resíduo da construção).

Decomposição do disco do FP32 em 2M (MiB): vetores 5.859 (exatos 3.072 B/ponto), grafo HNSW 239
(~125 B/ponto), índice de payload 208, armazenamento de payload 275, mapeamento de ids 40, WAL 55.
A RAM anônima segue um modelo simples, **~255 B/ponto + o vetor quantizado fixado**: 255 + 768 =
1.023 (int8, medido 1.035), 255 + 192 = 447 (binário 2 bits, medido 448). Não decompus os 255 B/ponto
(a experiência de payload em disco ficou fora do tempo); tratei-os como medida empírica.

### 3.2 Recall e latência com a máquina folgada (servidor, 2M pontos)

Recall\@10 / Recall\@100 contra o numpy exato do mesmo subconjunto:

| Config e parâmetros | `all` | `win12` | `narrow` | p50 @10 `all` |
| --- | --- | --- | --- | --- |
| FP32, `ef` padrão | 0,9961 / 0,9977 | 0,9961 / 0,9974 | 0,9965 / 0,9899 | 2,0 ms |
| FP32, `ef` = 200 | 0,9974 / 0,9990 | 0,9974 / 0,9991 | 0,9996 / 0,9971 | 3,7 ms |
| FP32, `ef` = 400 | 0,9987 / 0,9994 | 0,9987 / 0,9996 | 1,0000 / 0,9992 | 10,3 ms |
| int8, rescore, sobreamostragem 2 | 0,9961 / 0,9989 | 0,9961 / 0,9988 | 0,9957 / 0,9975 | 0,9 ms |
| int8, rescore, sobreamostragem 3 | 0,9961 / 0,9995 | 0,9961 / 0,9994 | 0,9957 / 0,9989 | 0,9 ms |
| binário 2 bits, rescore, sobreamostragem 3 | 0,9944 / 0,9990 | 0,9948 / 0,9988 | 0,9944 / 0,9978 | 0,3 ms |
| binário 2 bits, rescore, sobreamostragem 5 | 0,9961 / 0,9994 | 0,9957 / 0,9994 | 0,9961 / 0,9994 | 0,3 ms |

Leituras: (i) o **teto de cerca de 0,996 em 2M é o do grafo HNSW**, não da quantização; com rescore,
int8 e binário chegam ao mesmo número do FP32. (ii) o recall do HNSW padrão **cai com a escala**:
em 1M o FP32 dava 0,9996 (`all`), 0,9978 (`win12`), 0,9922 (`narrow`); em 2M, 0,9961, 0,9961, 0,9965.
`ef` = 200 recupera quase tudo e custa ~2 ms. (iii) **sem rescore** a quantização perde muito neste
modelo: 0,976 (int8), 0,957 (TurboQuant 4 bits), 0,74 (binário 2 bits), 0,64 (binário 1 bit), em 1M.
O rescore é obrigatório. (iv) tabelas completas de 1M (todas as configurações, três cenários)
ficaram no resultado bruto, que não é versionado.

### 3.3 Com a memória apertada (2M pontos, container com limite)

Para emular a coleção nacional na VM de 8 GiB, o limite do container escala com o tamanho: 8 GiB ×
2M ÷ 16,4M = 1,0 GiB (itens) e ÷ 9,93M = 1,6 GiB (descrições distintas). Testei **1.280 MB** e
**2 GB**, que cercam os dois. O container é reiniciado com o cache de páginas da VM zerado.
p50 do servidor, @10, `all`:

| Config | Folgado (6 GB) | 1.280 MB | 2 GB |
| --- | --- | --- | --- |
| FP32 em disco, `ef` padrão | 2,0 ms | **27 ms** (p95 37) | **19 ms** (p95 27) |
| FP32 em disco, `ef` = 200 | 3,7 ms | **44 ms** (p95 68) | **35 ms** (p95 52) |
| binário 2 bits, sobreamostragem 3 | 0,3 ms | 0,7 ms | 0,4 ms |
| int8, sobreamostragem 2 | 0,9 ms | **morto (OOM, `exit_code` 137)** | 1,1 ms, encostado no teto |

* **FP32 em disco continua usável** sem RAM sobrando: 20 a 45 ms de mediana, recall idêntico.
  É o regime em que o cache de páginas não segura o grafo e os vetores e o disco entra em toda
  consulta. O disco da VM é o SSD do Mac, o que ajuda; num disco mais lento seria pior \[Inf.].
* **int8 não sobe com 1.280 MB**: o Docker devolveu `exit_code` 137 com `OOMKilled` verdadeiro
  (é o 137 que apareceu no `a7-bench-qdrant`; foi esta medição, não um acidente). Com 2 GB subiu
  nas duas vezes que tentei, mas **encostado no teto** (pico de 2.047 MiB, 1.985 MiB anônimos, só
  42 a 54 MiB de cache de arquivo). Com 3 e 4 GB roda folgado.
* **Binário 2 bits cabe com folga** (855 MiB anônimos) e fica abaixo de 1 ms, porque só o rescore
  das ~30 a 50 candidatas lê o disco.

### 3.4 Qdrant exato contra numpy exato

`exact=True` do Qdrant devolve o mesmo conjunto do numpy (recall 1,0 *tie-aware*, 20 consultas, em
1M e 2M). Mas custou, no 2M com 6 GB: **12,3 s por consulta** (`all`) e 8,4 s (`win12`); no 1M
eram 62 ms e 212 ms (a coleção cabia no cache de páginas, \[Inf.]). O numpy fez as 231 consultas do
mesmo subconjunto em cerca de 50 s (0,2 s por consulta). **O Qdrant exato não serve de instrumento
em escala.**

### 3.5 Binário e a documentação do Qdrant (conferida em 14/12)

A página de quantização diz que o binário de 1 bit só é eficiente para vetores de alta
dimensionalidade, lista modelos de 1536 a 4096 dimensões (768 não está na lista) e adverte que 1 bit
"resultou em perda significativa de dados e queda de precisão para vetores menores que mil
dimensões". Pela regra combinada (binário só se a documentação sustentar), **1 bit está fora**. A
própria documentação indica **1,5 e 2 bits** (desde a v1.15) para dimensões menores, e o
**TurboQuant** de 4 bits como padrão recomendado (8× de compressão). Medi o 1 bit só como controle,
em 1M: sem rescore 0,64; com rescore precisa de sobreamostragem 10 para chegar a 0,9991 (a de 2 bits
chega a 0,9996 com 5). Confirma a advertência: **dá para usar com rescore pesado, mas não é o que a
documentação sustenta**. Não há fórmula de dimensionamento de memória na documentação; a de B/ponto
acima é medida.

## 4. Extrapolação, com a conta à vista

Premissa: **custo por ponto constante** (testado só entre 1M e 2M no disco, que bateu; a RAM não foi
testada em duas escalas após reiniciar). Itens: N = 16.407.848. Descrições distintas: N = 9.929.067
(razão 0,605). Disco = B/ponto × N ÷ 2³⁰ GiB. Pico = 1,65 × regime (o pior dos três medidos).

| Config | Desenho | Disco em regime | Pico na carga | RAM anônima | Carga (extrapolada) |
| --- | --- | --- | --- | --- | --- |
| FP32 em disco | itens | 3.500 × N = **53,5 GiB** | **88,3 GiB** | 255 × N = **3,9 GiB** | 1.341 s × 8,2 = **3,1 h** |
| FP32 em disco | descrições | **32,4 GiB** | **53,4 GiB** | **2,4 GiB** | 1,9 h |
| binário 2 bits | itens | 3.712 × N = 56,7 GiB | 93,6 GiB | 448 × N = 6,9 GiB | 215 s × 8,2 = 0,5 h |
| binário 2 bits | descrições | 34,3 GiB | 56,6 GiB | 4,2 GiB | 0,3 h |
| int8 | itens | 4.285 × N = 65,5 GiB | 108,0 GiB | 1.035 × N = **15,8 GiB** | 0,8 h |
| int8 | descrições | 39,6 GiB | 65,4 GiB | **9,6 GiB** | 0,5 h |

Conferência dos blocos: vetores FP32 sozinhos = 3.072 × 16.407.848 = 50,4 GB (46,9 GiB) e
3.072 × 9.929.067 = 30,5 GB (28,4 GiB), iguais aos 30,5 GB da bateria. Vetor quantizado fixado:
int8 768 B (11,7 GiB nos itens, 7,1 nas descrições), 2 bits 192 B (2,9 e 1,8), 1 bit 96 B, 1,5 bit
144 B, TurboQuant 4 bits 384 B (5,9 e 3,6).

Dois pontos pesam na leitura da tabela. **Quantizar não encolhe o disco**: o original fica para o
rescore, e o quantizado vai somado. Quantizar compra **latência** e **tempo de carga** (a construção
do grafo sobre vetores quantizados é cerca de 5× mais rápida), e paga em **RAM**. E o **disco livre
hoje é de 72 GiB** (medido na madrugada de 15/12), com a RAM da VM dividida com o Postgres, que não está
no teste \[Inf.: o orçamento real do Qdrant é menor que 8 GiB].

## 5. Respostas às perguntas da A7

### 5.1 A quantização muda o instrumento do R1? O índice precisa ser idêntico ao instrumento?

* **Não muda o instrumento.** O instrumento é o numpy exato sobre FP32 por descrição distinta
  (C20); roda fora do Qdrant e lê os arquivos da bateria. Nada do que o Qdrant guarda o afeta.
* **O índice precisa ficar perto, não ser igual.** Medido em 2M (seção 3.2): na configuração
  recomendada (FP32, `ef` = 200) R@10 de 0,9974 (`all`, `win12`) e 0,9996 (`narrow`), e R@100 de
  0,9990, 0,9991 e 0,9971. Com quantização e rescore, R@10 de 0,991 a 0,996, e o **rescore devolve
  as pontuações exatas em FP32** dos candidatos. A diferença para o instrumento é de uns poucos vizinhos em 1.000, que são
  os que o grafo não alcança, e não depende da quantização.
* **Iguais só com o Qdrant exato, e ele não escala** (seção 3.4). Para a defesa: o relatório do
  sistema declara o R@10 e o R@100 do índice **contra o instrumento**, calculados com este mesmo
  procedimento (script `scripts/a7_storage_bench.py`, subcomandos `truth` e `search`).
* **Cuidado com a escala.** O recall do HNSW padrão caiu de 0,9996 para 0,9961 de 1M a 2M. Em 10 a
  16M deve ficar um pouco abaixo \[Inf.]; a medição final precisa ser refeita na coleção real, com
  `ef` = 200 como ponto de partida.

### 5.2 Cabe em disco hoje, ou só depois de apagar os ~84 GB de vetores locais?

Disco livre **72 GiB** hoje.

* **Descrição distinta, FP32 em disco:** regime 32,4 GiB e pico 53,4 GiB: **cabe hoje**, com 18 GiB
  de sobra no pico. Sobra pouco se a VM do Docker reservar mais do que usa \[Inf.].
* **Um ponto por item, FP32 em disco:** regime 53,5 GiB cabe; **o pico de 88,3 GiB não**. Só cabe
  **depois de apagar os três modelos não finalistas (≈ 78 GiB, a C30)** ou com a carga em lotes
  espaçados para o Qdrant consolidar entre eles (não medi se isso derruba o pico \[Inf.]).
* **int8 e binário não ajudam em disco** (seção 4).

## 6. Um ponto por item ou por descrição distinta

**Hoje o sistema grava um ponto por item**, com `id = PublicItem.pk`, payload `unit`, `state`,
`published_on`, `item_kind`, `modality` (todos indexados), cosseno, HNSW padrão, sem quantização e
sem disco (`code/semantic_index/indexing.py`). A busca pede `max(limit × 2, limit + 20)` pontos e
hidrata com `PublicItem.objects.filter(pk__in=ids)` (`search.py`). O índice de 27/11 estava previsto
para itens.

Fatos da base (agregados da bateria): **83% das descrições aparecem em um só item**; mediana 1,
p99 = 7, p99,9 = 65, máximo **17.817 itens numa descrição**. 6.723 descrições com mais de 100 itens
somam **17% dos itens**; 484 com mais de mil somam 6,5%.

| | Um ponto por item | Um ponto por descrição distinta |
| --- | --- | --- |
| Pontos | 16.407.848 | 9.929.067 (−39,5%) |
| Código | **o que já existe** | muda a indexação, o filtro e a hidratação |
| Filtro (`C(q)`, estado, unidade, modalidade) | exato, por ponto | **por item**, mas o ponto agrupa vários itens: ou payload em lista aninhada (nested), ou filtro aproximado + refiltragem no PostgreSQL |
| Hidratação | `pk__in` direto | descrição → itens, **pelo PostgreSQL**, com preço, data, unidade; precisa de `description_id` (hoje inexistente na tabela) e índice |
| Unidade de ranqueamento | item: **duplicatas idênticas ocupam o top-10** (17% dos itens estão em descrições com mais de 100 repetições) \[Inf.] | **a mesma do instrumento** (C20): o top-10 são descrições distintas |
| Disco (FP32) | 53,5 GiB / pico 88,3 | 32,4 GiB / pico 53,4 |
| Comparação com o instrumento | o índice tem de agrupar por descrição para ser comparável | ponto a ponto, mesma coleção de vetores |

**O que a descrição distinta exige da hidratação:** o ponto precisa levar uma chave de descrição;
depois da busca, o sistema busca no PostgreSQL os itens daquela descrição que passam em `C(q)`
(janela, modalidade, estado, unidade) e ordena/mostra preço, data e unidade. Pelas caudas
(17.817 itens numa descrição), a consulta tem de **limitar e paginar** no banco; **não** vale
guardar a lista de itens no payload do Qdrant. O filtro pré-busca no Qdrant, então, fica como
aproximação (por exemplo, `modality any` e `published_on` mínimo/máximo da descrição) e o filtro
exato roda depois, no PostgreSQL, com sobrebusca. Isso **não foi medido**: o recall sob filtro da
descrição distinta é o que tem de ser verificado antes de adotar.

## 7. Alternativas

| Opção | Prós | Contras | Custo |
| --- | --- | --- | --- |
| **A. FP32 em disco, HNSW** (recomendada), por descrição distinta | RAM de 2,4 GiB; scores exatos; sem parâmetro de quantização a justificar; 19 a 45 ms de p50 mesmo sem RAM | carga de **1,9 h**; latência dezenas de vezes maior que a quantizada quando a RAM aperta (27 a 44 ms contra 0,7 ms); precisa do desenho por descrição | alteração do indexador, do filtro e da hidratação; carga única |
| **B. Binário 2 bits + rescore** (plano B) | < 1 ms em qualquer regime; carga de 18 min | RAM de 4,2 GiB (descrições) ou 6,9 GiB (itens) fixada; sobreamostragem 3 a 5 a calibrar; disco igual ou maior | mesmo desenho + `quantization_config` |
| C. int8 + rescore | recall igual ao FP32; < 1,2 ms | **RAM de 9,6 GiB (descrições) ou 15,8 GiB (itens): não cabe** na VM de 8 GiB, morre por falta de memória | descartada |
| D. TurboQuant 4 bits | docs o recomendam como padrão; recall com rescore 0,998 a 0,999 em 1M | RAM de ~5,9 GiB (descrições; 255 + 384 B/ponto, do modelo da seção 3.1); recall só medido em 1M | só se o binário falhar |
| E. Um ponto por item, FP32 em disco | **zero código novo** | disco de pico 88 GiB (exige apagar os não finalistas ou lotes); RAM de 3,9 GiB; carga de 3,1 h; duplicatas no top-10 | apagar os 84 GB (C30) antes da carga |
| F. Binário de 1 bit | só 96 B por ponto fixado | **a documentação não sustenta em 768 dimensões**; precisa de sobreamostragem 10 | fora |

## 8. Recomendação e o que a mudaria

**Recomendo A: um ponto por descrição distinta, FP32 em disco com HNSW, `hnsw_ef` = 200, sem
quantização.** Motivos: (1) é o único que cabe na máquina sem apagar nada e sem depender de mais RAM
do que a VM tem; (2) o rescore devolve scores exatos em qualquer opção, então a quantização não traz
ganho de recall, só de latência, e a latência de A (20 a 45 ms sob aperto) é aceitável para uma
busca de uso humano; (3) a unidade do índice passa a ser a do instrumento (C20), o que simplifica
declarar a distância entre índice e instrumento. O preço é o código novo de filtro e hidratação
(seção 6), a carga de ~2 h e o filtro por item **ainda por medir**.

**O que me faria mudar:**

* A hidratação por descrição se mostrar complexa ou lenta (consulta no PostgreSQL sobre 17.817
  itens, filtro refeito, sobrebusca): **E** (um ponto por item), desde que o autor apague os não
  finalistas (C30) para a carga caber.
* A latência de A não servir (meta abaixo de 10 ms sob aperto) ou a carga de 1,9 h incomodar:
  **B**, com sobreamostragem 3 a 5.
* A VM ficar com mais de 12 GiB livres para o Qdrant: int8 volta ao jogo, **sem ganho de disco**.
* O recall de A em 10 M, medido na coleção real, ficar abaixo do aceitável com `ef` = 200: subir o
  `ef` (400 custa ~10 ms em 2M) ou reconstruir com `m` e `ef_construct` maiores (não medido).

**Para a A8 (hospedagem):** quantizar **não reduz** o índice hospedado. Um índice realmente menor
exigiria jogar fora o original (sem rescore o recall cai de 0,999 para 0,976 no int8, 0,74 no
binário de 2 bits) ou truncar o vetor do Arctic a 256 dimensões (recurso do modelo, que muda os
vetores e portanto o instrumento; não medido).

## 9. Limites

* Amostra de **até 2 milhões**, contra 9,9 e 16,4 milhões. Recall do HNSW cai com a escala; RAM
  anônima e disco foram extrapolados linearmente.
* Payload com **2 dos 5 campos**; os outros três acrescentam disco e RAM (a parte de payload é
  253 B de 3.500 por ponto no FP32 \[medido]; dobrar o payload somaria uns 7% ao disco \[Inf.]).
* Filtros **sintéticos** (datas sorteadas, modalidade fixa em 6, 7 ou 8), sem `state`, `unit` nem
  `item_kind`. Filtros muito restritivos do sistema real (estado + unidade + janela de 12 meses) não
  foram exercitados.
* O filtro por item **dentro** de um ponto-descrição não foi medido.
* A emulação de memória escala só o limite do container; não inclui o Postgres e o resto da VM.
* Latência do **servidor**; o cliente, pelo redirecionamento de porta, soma ~40 ms em respostas
  grandes.
* Disco medido numa só execução por configuração (o int8 de 2M duas vezes, com o mesmo resultado).
* TurboQuant 4 bits e binário de 1 e 1,5 bit só em 1M.

## 10. Limpeza e reprodução

Ao fim das medições foram **apagados somente os meus recursos**: as coleções `a7_bench_*`, o
container `a7-bench-qdrant` e o volume `a7_bench_storage`. Os containers e volumes do projeto
(`preparatory-phase-support_*`, `icdebug_*`) **não foram tocados**. Os resultados brutos (só métricas) ficam
fora do repositório, e a amostra de 6 GB de vetores foi apagada do diretório temporário.

Scripts: `code/scripts/vector_bench_metrics.py` (recall *tie-aware*, top-k exato, latência),
`code/scripts/a7_storage_bench.py` (`sample`, `truth`, `build`, `search`, `constrain`, `drop`),
`code/scripts/a7_summarize.py` (tabelas) e `code/tests/test_vector_bench_metrics.py` (12 testes).

## 11. Complemento de 15/12: a latência na coleção real

A coleção do sistema foi construída em 15/12 na configuração decidida: um ponto por item, FP32 em
disco (`memory: cold`), HNSW padrão, `hnsw_ef` = 200, sem quantização. São 16.408.810 pontos, 55 GiB
em disco e 26 segmentos. A latência foi medida logo depois, na máquina de uso, que é a VM de 8 GiB do
OrbStack no Mac.

**Como.** As consultas foram escritas para o teste: descrições genéricas de produto, sem dado de
processo real, codificadas pelo modelo do sistema. A latência é a do servidor (campo `time`), pela API
REST, como na seção 2. Salvo indicação, o limite é de 20 candidatos, o mesmo da tela de pesquisa, e o
filtro é a janela de 12 meses. "Inédita" é a primeira vez que a consulta roda.

| Condição | Mediana do servidor | Pior caso | n |
| --- | --- | --- | --- |
| Inédita, janela de 12 meses, `ef` = 200 | **1.520 ms** | 2.187 ms | 10 |
| As mesmas consultas, repetidas logo depois | 85 ms | 129 ms | 10 |
| Inédita, sem filtro, `ef` = 200 | 3.424 ms | 4.030 ms | 5 |
| Inédita, janela, `ef` = 64 (padrão do Qdrant) | 678 ms | 733 ms | 5 |
| Janela e estado PA, 200 candidatos | 7,1 ms | p95 de 9,2 ms | 40 |

Ponta a ponta, pela função que a tela chama, cinco consultas inéditas levaram de 1,36 a 2,2 s, com
mediana de **1,79 s**. A função inclui a codificação da consulta, a busca e a leitura no PostgreSQL.

**Onde vai o tempo.**

- Cada consulta inédita leu, em média, 72,6 mil blocos e 458 MiB do disco da VM. A média vem de cinco
  consultas.
- Durante o teste, o cache de páginas da VM ficou entre 0,2 e 0,3 GiB, com 5,8 GiB livres.
- O processo do Qdrant ocupava 548 MiB. A seção 4 previa 3,9 GiB de RAM anônima para esta
  configuração, com o grafo em memória.

O que está provado: a consulta inédita é limitada pelo disco, e nem os vetores nem o grafo ficam na
memória da VM.

O que não está provado é por que o cache da VM não guarda o que leu. Há duas hipóteses, nenhuma
testada:

- a VM do OrbStack devolve a memória livre ao macOS e descarta o cache;
- o modo `cold` do Qdrant lê sem passar pelo cache.

A repetição rápida sugere que o próprio macOS guarda, por algum tempo, o arquivo do disco da VM
\[Inf.]. Numa rodada com 20 consultas entre uma repetição e outra, e 200 candidatos, a repetição já não
foi rápida: deu 1.451 ms de mediana.

**O critério de revisão disparou.** A nota de decisão fixou esta regra: se a mediana sob filtro, na
máquina de uso, passar de 100 ms, a coleção passa ao binário de 2 bits com rescore. A mediana da
consulta inédita ficou em 15 vezes isso.

Só que o binário de 2 bits, por item, pode não caber nesta máquina:

- a seção 4 prevê 6,9 GiB fixados, numa VM de 8 GiB que também roda o PostgreSQL;
- a parte de 255 B por ponto daquela conta não está residente hoje, então o valor real pode ser menor,
  entre 2,9 GiB (só os vetores quantizados) e 6,9 GiB \[Inf.].

**Opções.**

| Opção | O que se ganha | Custo e risco |
| --- | --- | --- |
| A. Manter como está | Nada muda. Os 1,8 s de cada busca entram no tempo do sistema no R3, o que pesa contra a hipótese, o lado conservador | Lentidão visível para a servidora no teste de campo |
| B. Binário de 2 bits com rescore | Abaixo de 1 ms em 2M, com recall de 0,999 e sobreamostragem de 3 a 5 | De 2,9 a 6,9 GiB fixados numa VM de 8 GiB que também roda o PostgreSQL. Subir a memória da VM tira memória do macOS, que roda o modelo e o navegador |
| C. Binário de 1,5 bit com rescore | 144 B por ponto, cerca de 2,2 GiB fixados | Recall medido só em 1M, não nesta coleção |
| D. Menos segmentos, hoje 26 | Cada consulta percorre 26 grafos; menos segmentos devem significar menos leituras \[Inf.] | Reconstrução do grafo, que leva horas; o ganho não foi medido |

Em B e C, a quantização é acrescentada à coleção existente, sem recarregar os vetores. Os originais em
FP32 ficam para o rescore, e é por eles que se volta atrás. A documentação do Qdrant permite ligar a
quantização numa coleção existente, e isso precisa ser conferido antes de aplicar.

**Recomendação.** Manter A para a sessão do R3. Antes da sessão, e com o ok do autor, medir C na
própria coleção, e B se couber:

1. ligar a quantização;
2. medir a RAM, a latência e o recall contra a busca exata em numpy;
3. desligar, se não servir.

Os motivos são três:

- o remédio que a decisão previa (B) pode não caber na VM;
- 1,8 s é tolerável numa busca de uso humano;
- a mudança é reversível, então medir custa pouco.

**O que mudaria a recomendação:**

- Se C couber, com recall de pelo menos 0,99 contra o exato, adota-se C.
- Se a hospedagem do teste de campo (A8) for para uma máquina com 16 GiB livres, B volta.
- Se a servidora fizer muitas buscas por item na sessão, a espera passa a pesar no tempo medido.

## 12. Complemento de 15/12: a quantização binária medida na coleção real

O autor autorizou medir as opções B e C da seção 11 na própria coleção, de forma reversível. A regra
foi fixada antes da medição: adota-se só se couber na VM e o Recall\@10 der pelo menos 0,99 contra a
busca exata.

**Como.**

- A quantização foi ligada por `PATCH` na coleção existente, sem recarregar vetor, e trocada da mesma
  forma entre as variantes. A cada troca, o otimizador reconstruiu os 26 segmentos. A última
  reconstrução levou 27 min.
- As consultas são as 231 da bateria, com a janela de 12 meses, o limite de 20 e `hnsw_ef` = 200.
- O recall é contra a busca exata em numpy sobre os vetores FP32, dentro da mesma janela, que cobre de
  87,3% a 88,8% dos pontos. Um empate de escore conta como acerto: o candidato acerta se o seu escore
  exato for pelo menos o k-ésimo escore exato, menos 10⁻⁶.
- A latência é a do servidor, num grupo de 33 consultas inéditas por variante.
- Uma guarda acompanhou a memória da VM a cada 5 s, pronta para desligar a quantização se a memória
  disponível ou o swap livre caíssem abaixo de 1 GiB. Ela não disparou.

**Resultados.**

| Configuração | Recall\@10 | Recall\@20 | Mediana | p95 | Máximo |
| --- | --- | --- | --- | --- | --- |
| FP32 em disco | 0,9957 | 0,9978 | 3.154 ms | 4.082 ms | 5.542 ms |
| 1,5 bit, sem rescore | 0,9944 | 0,9965 | 42 ms | 213 ms | 756 ms |
| 1,5 bit, rescore, sobreamostragem 3 | 0,9957 | 0,9978 | 43 ms | 70 ms | 87 ms |
| 1,5 bit, rescore, sobreamostragem 5 | 0,9957 | 0,9978 | 47 ms | 69 ms | 104 ms |
| 2 bits, sem rescore | 0,9970 | 0,9987 | 60 ms | 225 ms | 602 ms |
| 2 bits, rescore, sobreamostragem 3 | 0,9970 | 0,9991 | 43 ms | 78 ms | 83 ms |
| 2 bits, rescore, sobreamostragem 5 | 0,9970 | 0,9991 | 52 ms | 74 ms | 113 ms |

Depois do último `PATCH`, com 1,5 bit, rescore e sobreamostragem 3, a verificação deu Recall\@10 de
0,9965 e Recall\@20 de 0,9970. Quatro consultas ficaram abaixo de 1 no top-10, a pior com 0,5. A
latência das 33 inéditas, medida depois de cerca de 2,5 h sem uso, foi de 71 ms de mediana e 245 ms
de p95. As cinco primeiras tiveram mediana de 184 ms, e as outras 28, de 63 ms. As 198 consultas
restantes tiveram mediana de 29 ms.

**Memória.**

| Momento | Memória disponível na VM | Memória e swap do Qdrant |
| --- | --- | --- |
| FP32, em repouso | 5,8 GiB | cerca de 3,8 GiB \[Inf.] |
| 1,5 bit, sob consulta | 2,6 GiB | 5,9 GiB |
| 2 bits, sob consulta | 2,5 a 2,8 GiB | 6,6 GiB |
| 1,5 bit final, sob consulta | 3,1 GiB | 5,9 GiB |

- O `memory: pinned` do Qdrant não trava a memória: em todas as leituras, nenhuma página estava
  travada, e de 2,7 a 4,9 GiB do processo ficaram no swap da VM, que tem 8,8 GiB.
- O pior momento é a reconstrução dos segmentos, e não a consulta. A memória disponível caiu a 1,98 GiB
  na reconstrução de 1,5 bit e a 1,84 GiB na de 2 bits.
- O disco passou de 54,4 para 57,1 GiB.

**Leitura.** As duas variantes com rescore passam na regra: o recall fica igual ou acima do FP32, e a
latência da consulta inédita cai de 3,2 s para 43 ms, abaixo do critério de 100 ms. Sem rescore, a
cauda da latência piora, e o recall do 1,5 bit cai um pouco. Subir a sobreamostragem de 3 para 5 não
muda o recall. O 2 bits ganha 0,0013 de Recall\@10 e custa 0,8 GiB a mais, numa VM que já trabalha com
swap.

**Errata de 22/12.** Pela tabela acima, o custo do 2 bits é de 0,7 GiB (6,6 contra 5,9 GiB), e não de 0,8. O texto do TCC usa o da tabela.

**Decisão.** O autor adotou em 15/12 a variante C: 1,5 bit, `memory: pinned`, com rescore e
sobreamostragem 3. Ver a revisão em `TCC/decisões/2026-12-15-armazenamento-da-colecao-nacional.md`.

**Limites.**

- A primeira consulta depois de horas sem uso traz memória de volta do swap e pode levar algumas
  centenas de milissegundos.
- A guarda de memória foi um processo externo, durante a medição. Em uso, quem protege a VM é o próprio
  kernel, e uma falta de memória mataria um processo do Qdrant ou do PostgreSQL.
- A quantização foi aplicada na configuração da coleção, e o código de criação a aplica na configuração
  do vetor. A guarda do código, atualizada em 15/12, aceita as duas formas, com teste num Qdrant real.
- A tela pede ao Qdrant 40 candidatos para mostrar 20. Em 20 consultas inéditas por braço, sorteadas e
  intercaladas, a mediana do servidor foi de 74 ms com 40 candidatos (p90 de 130 ms) e de 50 ms com 20
  (p90 de 72 ms). A busca completa pela tela, com a codificação da consulta e a leitura no PostgreSQL,
  levou cerca de 140 ms de mediana.

Os resultados brutos, só métricas e sem dado de processo, ficam fora do repositório.
