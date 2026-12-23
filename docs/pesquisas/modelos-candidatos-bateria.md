---
tipo: pesquisa
titulo: "Que modelos de representação entram na bateria contra o multilingual-E5, e o que a literatura permite esperar deles (C3)"
status: recomendação, pendente de decisão do autor (A2, C3) e do desenho de execução (C20)
criado: 2026-12-01
autor: Rafael Nobre de Souza
relacionado:
  - docs/tasks/backlog.md
  - docs/pesquisas/ampliacao-de-bases-e-escolha-do-modelo-de-representacao.md
  - docs/pesquisas/limiares-de-aceitacao-r1-r2.md
  - TCC/decisões/2026-11-24-modelo-provisorio-da-busca.md
  - TCC/papers/stekel-2026-mteb-br.md
  - TCC/papers/brum-2024-agrupamento-itens-similares.md
  - TCC/papers/rassin-2024-anotacao-parcial-recuperacao.md
tags: [pesquisa, modelo-de-representação, busca-semântica, bateria, c3, a2, c20, português]
---

# Modelos candidatos para a bateria contra o multilingual-E5

> **Como ler.** Cada afirmação traz a origem. **\[Fonte n]** é um texto lido
> por inteiro, listado na seção 13. **\[Dado n]** é uma página pública de
> modelo ou um conjunto público de resultados, consultado como complemento em
> 01/12/2026. **\[Inf.]** é inferência minha, e vale como hipótese até ser
> medida. Nada aqui é decisão: a escolha dos modelos muda o que é medido em R1
> e fecha a A2, e por isso é do autor.
>
> **O limite que atravessa a nota inteira.** Nenhum conjunto de avaliação lido
> tem descrição curta de item ou de produto em português. Toda a evidência de
> qualidade vem de perguntas e respostas, jurisprudência, medicina, tributário
> e páginas da web. Ela serve para escolher **quem entra** na bateria. Quem
> ganha só se sabe medindo nos itens do Portal Nacional de Contratações
> Públicas (PNCP).

> **Correção de 23/12/2026.** A nota dizia que o EmbeddingGemma tinha a melhor
> recuperação em português entre os modelos pequenos. Não tem. O voyage-4-nano
> (pesos abertos, licença Apache-2.0, 346 milhões de parâmetros, vetor denso de
> 2.048 dimensões) marca 0,6540 na média das seis tarefas de recuperação do
> MTEB-BR, e o EmbeddingGemma, 0,6535 \[Dado 1]. Ele não foi considerado na
> seleção, embora o número já estivesse na revisão `84c8fc47`, de 01/12, que a
> própria nota usou. A diferença de 0,0005 é um empate na prática \[Inf.]. A
> escolha do EmbeddingGemma continua defensável como um dos melhores, e não
> como o melhor. As cinco passagens que diziam "o melhor" foram ajustadas.
>
> **O que isto não muda.** A bateria já rodou com os quatro modelos, o que ela
> mediu não depende dessa frase, e o finalista foi o Arctic.

## Resumo

**Lista curta.** O multilingual-E5 base é a linha de base. Os outros cinco
modelos são os candidatos. A coluna "recuperação em português" traz a média de
nDCG\@10 nas seis tarefas nativas de recuperação do MTEB-BR, com a posição do
modelo entre os 156 avaliados \[Dado 1]. A coluna "custo" compara o tempo por
item com o do E5-base, que tem vazão de 1×. Esse custo é estimado, e não
medido, como explica a seção 6.3.

| # | Modelo (organização) | Parâm. | Dim. | Tokens | Recuperação em português | Custo relativo estimado | Papel na bateria |
|---|---|---|---|---|---|---|---|
| 0 | `intfloat/multilingual-e5-base` (Microsoft) | 278 M | 768 | 512 | 0,550 (80º) | 1× (medido: 200 itens/s) | Linha de base, já fixada |
| 1 | `Snowflake/snowflake-arctic-embed-m-v2.0` (Snowflake) | 305 M | 768 (MRL até 256) | 8.192 | 0,626 (46º) | ≈ 0,75 a 1,1× da vazão | Mesmo porte e mesmo tokenizador, com outra receita de treino. O português é língua-alvo dele |
| 2 | `google/embeddinggemma-300m` (Google) | 308 M | 768 (MRL até 128) | 2.048 | **0,654 (24º)** | ≈ 0,65 a 0,85× | Um dos melhores resultados em português nessa faixa de tamanho (ver a correção de 23/12) |
| 3 | `ibm-granite/granite-embedding-311m-multilingual-r2` (IBM) | 311 M | 768 (MRL até 128) | 32.768 | 0,608 (55º) | ≈ 0,75 a 1,4×, conforme a versão da biblioteca | Arquitetura nova, licença Apache e treino sem MS MARCO. Substitui o 2 se a licença dele for recusada |
| 4 | `PORTULAN/serafim-100m-portuguese-pt-sentence-encoder-ir` (Univ. de Lisboa) | 109 M | 768 | 128 | 0,519 (86º) | ≈ 1× | O modelo de português: testa se a língua ajuda com o jargão do domínio |
| 5 | `ibm-granite/granite-embedding-97m-multilingual-r2` (IBM) | 97 M | 384 | 32.768 | 0,557 (79º) | ≈ 1,25 a 3× (mais rápido) | Opção de custo, se o espaço de 16 milhões apertar |

**Recomendação (não vinculante), seção 10.** São três modelos contra o E5, e
cada um responde a uma pergunta diferente:

- o **1**, Arctic-M v2.0: a receita de treino muda o resultado, com o mesmo custo?
- o **2**, EmbeddingGemma: um dos melhores modelos pequenos em português nativo ganha também em descrição de item?
- o **4**, Serafim-100m-IR: um modelo de português ajustado para recuperação ajuda neste domínio?

Há duas trocas previstas. Se a licença do Gemma for inaceitável, o **3** entra
no lugar do 2. Se o custo de 16 milhões de itens apertar (C20), o **5** entra
no lugar do 4.

**Ficaram de fora por custo.** BGE-M3, multilingual-E5-large e large-instruct,
Arctic-L v2.0, Serafim-335m e o bertimbau-large ajustado do MTEB-PT têm cerca
de 300 milhões de parâmetros fora do vocabulário, quase o triplo e meio do
E5-base. O Qwen3-Embedding-0.6B tem cerca de 440 milhões, perto de cinco
vezes. Ficam acima do teto de três vezes \[Fonte 4]\[Inf.].

**Benchmark de recuperação em português existe, e são dois**, ambos de 2026: o
MTEB-BR \[Fonte 1], só com tarefas nativas, e o MTEB-PT \[Fonte 2], que é um
recorte do benchmark multilíngue de referência, o MMTEB. O Quati e o mMARCO-pt
são conjuntos dentro deles; não encontrei nenhum chamado "PTEB". O MIRACL não
tem português.

---

## 1. Contexto

O backlog (C3) pede o E5 contra "mais dois ou três modelos, máximo três", e a
orientação quer a comparação como contribuição do artigo. A C20 mediu, em
01/12, o custo de cada modelo. O espaço de busca chega a cerca de 16 milhões de
itens. O E5-base sozinho faz 200 itens/s, e a indexação completa roda a
68 itens/s, cerca de 65 h por modelo.

A nota anterior sobre o modelo de representação propôs uma bateria por
classes, com oito classes. Ela também registrou o que este desenho herda:

- o viés do gabarito em favor da busca por palavra;
- a busca por palavra como linha de base obrigatória;
- o filtro estruturado fora do vetor.

Esta nota reduz as classes de vetor a nomes concretos que rodam na máquina de
trabalho: MacBook M4, 16 GiB, sem placa de vídeo dedicada, com pesos abertos,
licença acadêmica e carga pela biblioteca sentence-transformers.

**Custo de errar.** Cada modelo custa dezenas de horas de indexação. Escolher
dois modelos quase iguais gasta a bateria numa diferença que 231 itens não
conseguem separar. Escolher um modelo lento demais trava a C20.

## 2. Pergunta central

Dadas as restrições de hardware, licença e tempo, quais quatro a seis modelos
de representação têm evidência suficiente de qualidade em recuperação em
português ou multilíngue para entrar na bateria contra o multilingual-E5 base?
E o que a literatura permite concluir ao comparar modelos de representação
num domínio específico de texto curto?

## 3. Subperguntas

| # | Subpergunta | Onde se buscou |
|---|---|---|
| 3.1 | Há benchmark de recuperação em português, e o que ele mede? | Base de literatura acadêmica; conjunto público de resultados do MTEB-BR |
| 3.2 | Quais modelos abertos têm evidência de recuperação em português e cabem no custo? | Base de literatura; artigos técnicos de cada modelo; páginas públicas dos modelos |
| 3.3 | Quanto cada um custa em relação ao E5-base? | Artigos técnicos com contagem de parâmetros e vazão medida; páginas dos modelos |
| 3.4 | O que a literatura diz sobre comparar modelos em domínio específico e texto curto? | Base de literatura: avaliação fora do domínio, benchmarks de domínio, busca de produto |

## 4. Metodologia aplicada

- **Base de literatura acadêmica.** Foram nove consultas em 01/12/2026, sem filtro, cada uma devolvendo 20 trabalhos:
  - modelos multilíngues em português;
  - Quati;
  - Serafim;
  - EmbeddingGemma;
  - BEIR;
  - benchmarks de domínio específico;
  - números e unidades em recuperação densa;
  - mMARCO;
  - títulos de produto em português;
  - descrição de item em compras públicas.
- **Leitura integral.** Onze textos foram lidos inteiros, apêndices incluídos (seção 13). Os demais resultados viraram fila de leitura (seção 13.3).
- **Complemento.** O complemento é declarado como tal e consultado em 01/12/2026:
  - as páginas públicas de cada modelo, para licença, contagem de parâmetros, configuração, prefixos e revisão;
  - o conjunto público de resultados do MTEB-BR, que tem 156 modelos, é mais amplo que o artigo e foi fixado pela revisão;
  - os termos de uso do Gemma.
- **Separação.** O que está na fonte leva \[Fonte n] ou \[Dado n]. O que é cálculo ou leitura minha leva \[Inf.].
- **Revisão adversarial.** Não foi feita. É seguimento sugerido, na seção 11.

## 5. Fontes consultadas

| # | Fonte | Tipo | Uso |
|---|---|---|---|
| Fonte 1 | MTEB-BR (Stekel, 2026), preprint | Primária | Benchmark nativo; viés do mMARCO; modelo de 308 M perto do topo |
| Fonte 2 | MTEB-PT (Okamura; Alcoforado; Reali Costa, 2026) | Primária, revisada | Recuperação em português; reordenação em relação ao multilíngue |
| Fonte 3 | Relatório técnico do multilingual-E5 (Wang et al., 2024) | Primária, preprint | Arquitetura, dados e MIRACL da linha de base |
| Fonte 4 | Arctic-Embed 2.0 (Yu et al., 2024) | Primária, preprint | Candidato 1; **parâmetros fora do vocabulário** de E5, GTE, BGE-M3; CLEF |
| Fonte 5 | EmbeddingGemma (Schechter Vera et al., 2025) | Primária, preprint | Candidato 2; prompts; MTEB multilíngue |
| Fonte 6 | Granite Embedding Multilingual R2 (IBM, 2026) | Primária, preprint | Candidatos 3 e 5; **vazão medida** de 12 modelos; línguas |
| Fonte 7 | Serafim PT\* (Gomes et al., 2024) | Primária, revisada | Candidato 4; treino e avaliação |
| Fonte 8 | BEIR (Thakur et al., 2021), preprint | Primária | Generalização fora do domínio; viés de anotação |
| Fonte 9 | TREC 2023 Product Search (Campos et al., 2023) | Primária, preprint | Busca de produto: palavra contra vetor |
| Fonte 10 | FinMTEB (Tang; Yang, 2025) | Primária, revisada | Benchmark geral contra benchmark de domínio |
| Fonte 11 | Brum et al. (2024) — já fichado em `TCC/papers/` | Primária, revisada | Descrição de item de compra pública |
| Fonte 12 | Rassin et al. (2024) — já fichado | Primária, preprint | Anotação parcial |
| Dado 1 | Resultados públicos do MTEB-BR, revisão `84c8fc47`, `leaderboard/data.json` gerado em 01/12/2026 | Dado primário | Média e posição de recuperação dos 156 modelos |
| Dado 2 | Páginas públicas de cada modelo (revisões na seção 13.2) | Primária (documentação) | Licença, parâmetros, configuração, prefixos |
| Dado 3 | Termos de uso do Gemma, modificados em 01/04/2026 | Primária (licença) | Restrições do candidato 2 |

## 6. Síntese

### 6.1 Há benchmark de recuperação em português?

**Sim, dois, e nenhum com descrição de item.**

**MTEB-BR \[Fonte 1].**
- **O que é.** Tem 22 tarefas, todas originalmente em português do Brasil. Exclui por construção as bases traduzidas, como o mMARCO-pt.
- **As seis tarefas de recuperação.** Quati, que é web com consultas de falantes nativos; JurisTCU, jurisprudência do Tribunal de Contas da União; BRTaxQA, tributário; FaQuAD-IR; MedPT, medicina; e FaqBacen, perguntas frequentes do Banco Central.
- **O ponto metodológico.** Relata intervalo por reamostragem e teste pareado. Os seis primeiros dos 93 modelos não se distinguem entre si.
- **A classificação multilíngue como atalho.** Prevê a ordem em português só moderadamente: ρ = 0,75 sobre 55 modelos.
- **O viés da base traduzida.** No apêndice D, uma tarefa extra com o mMARCO-pt mostra que modelos treinados na própria base traduzida sobem, em média, 6,2 posições nela, em relação às tarefas nativas.
- **Situação.** É preprint, sem revisão por pares.

**MTEB-PT \[Fonte 2].**
- **O que é.** Recorte em português do MMTEB, com 14 conjuntos. Três são de recuperação: perguntas frequentes da web, Wikipedia e documentos longos.
- **Rigor de protocolo.** Avalia cada modelo com o formato de entrada que ele recomenda, inclusive os prefixos do E5.
- **A ordem muda com a tarefa.** A reordenação em relação ao multilíngue é maior justamente em recuperação e reranqueamento. A ordem do multilíngue é "informação prévia útil, mas não suficiente".
- **Situação.** Revisado por pares.

**Quati e mMARCO-pt.**
- **O que são.** O Quati tem consultas nativas e julgamentos feitos por modelo de linguagem. O mMARCO é o MS MARCO traduzido por máquina.
- **Como entram aqui.** Os dois aparecem como tarefas ou referências dentro dos benchmarks acima.
- **Leitura.** Os artigos originais **não foram lidos na íntegra** (seção 13.3). A descrição acima vem dos resumos e do que as fontes lidas relatam.

**MIRACL.** O benchmark multilíngue mais citado pelos modelos não tem português
\[Fonte 1]\[Fonte 3]. Por isso, o número de MIRACL que os artigos dos modelos
trazem não informa sobre português.

**O que nenhum dos dois cobre.** O MTEB-BR declara que não tem texto de produto
nem de conversa \[Fonte 1]. O MTEB-PT não tem domínio de compras. **Distância
até o caso daqui:**
- **descrição curta**: mediana de cerca de 51 caracteres;
- **consulta do mesmo tipo**, o que faz uma busca quase simétrica;
- **abreviação, medida e grafia variável.**

Nenhuma tarefa lida tem as três coisas \[Inf.].

### 6.2 Os candidatos, um a um

Números de qualidade, em nDCG\@10:
- **MTEB-BR**: média das seis tarefas nativas de recuperação \[Dado 1];
- **MTEB-PT**: média das três de recuperação \[Fonte 2];
- **MTEB(Multi, v2)**: média de recuperação do benchmark multilíngue, como relatada nos artigos dos modelos \[Fonte 5]\[Fonte 6];
- **CLEF**: notícias em cinco línguas europeias, sem português, usado como teste fora do domínio \[Fonte 4].

#### 0. multilingual-E5 base — a linha de base

| Item | Valor |
|---|---|
| Organização | Microsoft |
| Parâmetros | 278 M no total; **86 M fora do vocabulário** \[Fonte 4] |
| Base | XLM-RoBERTa base \[Fonte 3] |
| Dimensão e tokens | 768; 512 \[Dado 2] |
| Prefixos | `query: ` na consulta e `passage: ` no item \[Dado 2] |
| Licença | MIT \[Dado 2] |
| Línguas | 94 declaradas, com português \[Dado 2] |
| Treino | 1 bilhão de pares multilíngues; ajuste com MS MARCO, NQ, NLI, Mr. TyDi e MIRACL \[Fonte 3] |
| Qualidade | MTEB-BR 0,550 (80º de 156); MTEB-PT 71,7; MTEB(Multi) 52,7; CLEF 0,432 |
| Revisão fixada | `d13f1b27…` continua disponível no repositório público em 01/12/2026 \[Dado 2] |

Observação \[Inf.]: o relatório técnico do E5 não descreve os prefixos. Eles
estão só na página do modelo. Isso basta para fixá-los, desde que a revisão
fique registrada junto.

#### 1. Snowflake Arctic-Embed M v2.0

| Item | Valor |
|---|---|
| Organização | Snowflake |
| Parâmetros | 305 M no total; **113 M fora do vocabulário** \[Fonte 4] |
| Base | gte-multilingual-mlm-base, com tokenizador XLM-R, o mesmo do E5 \[Fonte 4] |
| Dimensão | 768, com Matryoshka (MRL) até 256: em 256 retém 99% do resultado em inglês \[Fonte 4] |
| Tokens | 8.192 \[Dado 2] |
| Prefixos | `query: ` só na consulta; nada no item \[Dado 2] |
| Licença | Apache 2.0 \[Dado 2] |
| Línguas | O pré-treino contrastivo mirou inglês, francês, espanhol, alemão, italiano, **português** e polonês \[Fonte 4] |
| Qualidade | MTEB-BR **0,626** (46º); MTEB(Multi) 54,8; **CLEF 0,534**, contra 0,432 do E5-base e 0,410 do BGE-M3 \[Fonte 4] |

Uma tarefa do MTEB-BR chama atenção. No **JurisTCU**, que tem consultas reais
por palavra-chave sobre jurisprudência de um órgão de controle, o Arctic-M fica
em 6º de 156, com 0,661, contra 0,491 do E5-base \[Dado 1]. É a tarefa nativa
mais parecida com consulta curta do setor público. É indício, e não prova
\[Inf.].

Os próprios autores levantam uma suspeita sobre a concorrência. E5, mGTE e
BGE-M3 vão bem no MIRACL e pior no CLEF, o que sugere sobreajuste ao MIRACL ou
à Wikipedia \[Fonte 4].

- **Atenção.** A carga exige `trust_remote_code=True`, porque o código do modelo vem no próprio repositório \[Dado 2]. Fixar a revisão fixa também o código \[Inf.].
- **Por que entra.** Mantém o porte e o tokenizador do E5, e muda a receita de treino. A diferença que aparecer é da receita, e não do tamanho \[Inf.]. O MRL em 256 dimensões corta o armazenamento por três (seção 6.3), o que conversa com a C20.

#### 2. EmbeddingGemma 300m

| Item | Valor |
|---|---|
| Organização | Google |
| Parâmetros | 308 M \[Fonte 5]; cerca de **101 M fora do vocabulário** \[Inf.], descontando a matriz de vocabulário do tokenizador Gemma 3 (~262 mil × 768) |
| Arquitetura | Codificador de 24 camadas, inicializado do Gemma 3 adaptado a codificador-decodificador e destilado do Gemini Embedding \[Fonte 5] |
| Dimensão | 768, com MRL em 512, 256 e 128 \[Fonte 5] |
| Tokens | 2.048 \[Dado 2] |
| Prompts | Consulta: `task: search result \| query: {texto}`; documento: `title: none \| text: {texto}` \[Fonte 5]\[Dado 2] |
| Licença | **Termos próprios do Gemma**, e não licença aberta padrão \[Dado 3] |
| Línguas | Herda "mais de 100 línguas" do Gemma 3 \[Fonte 5]. O artigo não traz tabela por língua com português |
| Qualidade | MTEB-BR **0,654** (24º de 156; no artigo, 13º de 93 na média geral, com 0,649 \[Fonte 1]); MTEB(Multi) **62,5**, contra 52,7 do E5-base \[Fonte 5] |

Sobre a licença \[Dado 3]:
- o uso acadêmico é permitido;
- há uma política de usos proibidos;
- o Google se reserva o direito de "restringir (remotamente ou não)" usos que considere violação;
- em caso de violação, a licença acaba e as cópias têm de ser apagadas;
- quem redistribui repassa as restrições;
- o acesso no repositório exige aceite com login \[Dado 2].

Na página do modelo há ainda uma ressalva técnica: as ativações não suportam
`float16`, e é preciso usar `float32` ou `bfloat16` \[Dado 2].

- **Por que entra.** Tem uma das melhores recuperações em português entre os modelos pequenos com evidência nativa \[Fonte 1]\[Dado 1] (ver a correção de 23/12). É também o "pequeno perto do topo" que a nota anterior já tinha proposto como classe.
- **Riscos.**
  - A licença é uma decisão do autor: ela pesa mais na adoção pelo sistema do que na bateria \[Inf.]. A reconstituição da pesquisa (RN08) depende de o modelo continuar utilizável, e os termos admitem rescisão.
  - O custo deve ser o mais alto da lista. São 24 camadas, e no processador gráfico de referência a vazão é 0,67× a do E5-base \[Fonte 6]. Sem `float16`, a máquina de trabalho perde um atalho de velocidade \[Inf.].

#### 3. Granite Embedding 311M Multilingual R2

| Item | Valor |
|---|---|
| Organização | IBM |
| Arquitetura | 311 M, com cerca de **110 M ativos**; ModernBERT de 22 camadas, dimensão 768 \[Fonte 6] |
| Dimensão | 768, com MRL em 512, 384, 256 e 128 \[Fonte 6] |
| Tokens | 32.768, treinado até 8.192 \[Fonte 6]\[Dado 2] |
| Prefixos | Nenhum \[Dado 2] |
| Licença | Apache 2.0 \[Fonte 6] |
| Línguas | **Português está entre as 52 línguas com suporte reforçado**, que receberam pares de recuperação \[Fonte 6] |
| Qualidade | MTEB-BR 0,608 (55º); MTEB(Multi) **65,2**. No próprio artigo, só o harrier-oss-v1-270m fica acima, com 66,4 \[Fonte 6] |

O treino exclui o MS MARCO por causa da licença dele \[Fonte 6]. Isso tem um
efeito colateral para a avaliação: é o único candidato sem exposição ao mMARCO
\[Inf.].

- **O ponto fraco é a velocidade.** Ela depende da versão da biblioteca. Na versão 5.1 do `transformers`, o ModernBERT perdeu a otimização que pula o preenchimento das sequências, e a vazão caiu 38%, de 2.960 para 1.828 documentos/s. Os modelos XLM-R ficaram estáveis \[Fonte 6]. A atenção acelerada que ele usa é opcional e, até onde li, voltada a placa de vídeo. Na máquina de trabalho, o ganho do ModernBERT pode não aparecer \[Inf.].
- **Por que é substituto, e não titular.** Em português nativo, perde para o Arctic-M e para o EmbeddingGemma \[Dado 1], com custo parecido. O argumento a favor dele é a licença limpa e o treino sem MS MARCO.

#### 4. Serafim 100m IR

| Item | Valor |
|---|---|
| Organização | Universidade de Lisboa (PORTULAN) |
| Parâmetros | 109 M no total, cerca de **86 M fora do vocabulário** \[Inf.] |
| Arquitetura | BERT de 12 camadas, dimensão 768, vocabulário de 29.794 entradas \[Dado 2], o do BERTimbau base \[Inf.]. O artigo diz que as bases são Albertina e BERTimbau, sem dizer qual base deu o 100m \[Fonte 7] |
| Dimensão e tokens | 768; **128** \[Dado 2] |
| Prefixos | Nenhum \[Dado 2] |
| Licença | MIT \[Dado 2] |
| Línguas | Só português, das variantes europeia e brasileira \[Fonte 7] |
| Treino | Quatro estágios: textos portugueses, inferência textual traduzida, similaridade (ASSIN, ASSIN2) e, na variante IR, **uma época sobre cerca de 40 milhões de triplas do mMARCO-pt** \[Fonte 7] |
| Qualidade | MTEB-BR 0,519 (86º), abaixo do E5-base. MRR\@10 de 0,812 no MS MARCO TREC-DL 2019 traduzido \[Fonte 7], mas é avaliação dentro da distribuição do treino, e o artigo não compara com o E5 |

O MTEB-BR põe esse resultado em perspectiva \[Fonte 1]. Como grupo, nas oito
tarefas de recuperação e reranqueamento, os Serafim ajustados para recuperação
**empatam** com os multilíngues: 0,516 contra 0,517. O autor lê isso como ausência de diferença detectável, e não como
equivalência provada. Os Serafim sem ajuste para recuperação ficam em 0,39 a
0,41 \[Dado 1].

- **Por que entra.** É o representante de português com objetivo de treino certo. A nota anterior já mostrou que palavra mascarada pura vai mal \[Fonte 1]. A hipótese que ele testa é estreita: num jargão com abreviações e grafias do português administrativo, o vocabulário monolíngue ajuda?
  - A evidência geral diz que **provavelmente não** \[Fonte 1]\[Dado 1]. Só um indício aponta o outro lado: o Serafim 100 foi o melhor no único conjunto de domínio específico do artigo, de similaridade jurídica. Os autores atribuem isso a melhor adaptação com pouco dado, como hipótese deles \[Fonte 7].
  - Resultado negativo também é contribuição: responde à pergunta que a banca vai fazer, "por que não um modelo de português?" \[Inf.].
- **Risco.** O teto de 128 tokens corta as descrições longas. Com perto de 4 caracteres por token, as acima de ~500 caracteres seriam truncadas. A mediana e o p90 cabem \[Inf.].

#### 5. Granite Embedding 97M Multilingual R2 — opção de custo

| Item | Valor |
|---|---|
| Arquitetura | 97 M, cerca de **28 M ativos**; 12 camadas, dimensão 384, vocabulário de 180 mil \[Fonte 6] |
| Licença e línguas | Apache 2.0; as mesmas 52 línguas, com português \[Fonte 6] |
| Qualidade | MTEB-BR **0,557**, empatado com o E5-base (0,550); MTEB(Multi) 60,3 \[Fonte 6] |

- **Por que fica na reserva.** Dá a mesma qualidade do E5-base em português nativo com cerca de um terço dos parâmetros ativos. Se a C20 concluir que 65 h por modelo não cabem, ele mostra se dá para baratear sem perder.

#### Ficaram fora, e por quê

| Modelo | Motivo |
|---|---|
| `Alibaba-NLP/gte-multilingual-base` | Mesmo porte e arquitetura do Arctic-M, e é a base dele \[Fonte 4]. Vai melhor no MTEB-PT (76,9 \[Fonte 2]) que no MTEB-BR (0,568 \[Dado 1]). Seria redundante com o 1. Fica como alternativa ao 1 |
| `intfloat/multilingual-e5-small` | Mais barato, mas o MTEB-BR põe ele abaixo do E5-base (0,507) \[Dado 1]. O Granite-97m cumpre o mesmo papel com qualidade melhor |
| BGE-M3, E5-large, E5-large-instruct, Arctic-L v2.0 | Cerca de 303 M fora do vocabulário, ~3,5× o E5-base \[Fonte 4]. Os melhores deles, BGE-M3 (0,635) e Arctic-L (0,636), ganham ~0,01 sobre o Arctic-M (0,626). Os E5 grandes ficam abaixo dele, com 0,575 e 0,600 \[Dado 1] |
| Serafim 335m e 900m IR | ~3,5× e ainda mais. No MTEB-BR, 0,524 e 0,529, quase o mesmo do 100m \[Dado 1] |
| bertimbau-large-matryoshka (MTEB-PT) | Melhor recuperação aberta do MTEB-PT, com 81,1 \[Fonte 2]. Mas tem 24 camadas × 1.024 (~3,5×) e foi treinado com o MLDR, da mesma fonte da tarefa de documento longo do benchmark \[Fonte 2]\[Inf.]. Não está no MTEB-BR. Identificador e licença não conferidos |
| Qwen3-Embedding-0.6B | ~440 M fora do vocabulário, ~5×. MTEB-BR 0,604, abaixo do Arctic-M \[Dado 1] |
| jina-embeddings-v3 e v5 | Licença CC-BY-NC: uso não comercial \[Dado 1]. Atrapalha a adoção pelo município |
| mSlideOn (LightOn) | MTEB-BR 0,676, o 10º \[Dado 1]. Mas é **esparso**, de 32.768 dimensões, com arquitetura própria, sem artigo e lançado em 10/2026 \[Dado 2]. É outro paradigma. Vale registrar para um trabalho futuro com vetor esparso, que o Qdrant suporta |
| pplx-embed-v2-context-0.6b | MTEB-BR 0,704, mas tem ~0,6 bilhão de parâmetros, mesma faixa do Qwen3 \[Dado 1] |

### 6.3 Quanto custa cada um

**Provado.**
- **Medida de custo.** O artigo do Arctic publica os parâmetros **fora da matriz de vocabulário**, que é o que de fato custa computação \[Fonte 4]: E5-base 86 M, GTE e Arctic-M 113 M, E5-large, BGE-M3 e Arctic-L 303 M.
- **Granite.** O artigo do Granite dá 110 M e 28 M ativos \[Fonte 6].
- **Vazão medida.** O mesmo artigo mede 12 modelos num processador gráfico H100, com lote de 512 e textos de 512 tokens \[Fonte 6]. Na versão 5.8 do `transformers`, em documentos/s:

  | Modelo | Docs/s |
  |---|---|
  | E5-base | 2.025 |
  | E5-small | 2.604 |
  | EmbeddingGemma | 1.349 |
  | gte-base | 2.018 |
  | Arctic-M | 2.190 |
  | Granite-311m | 1.828 |
  | Granite-97m | 2.534 |

- **Na máquina de trabalho**, só o E5-base foi medido: 200 itens/s, contando só o modelo (C20).

**Inferência \[Inf.].** Na máquina de trabalho, com textos curtos, o custo por
item deve seguir mais a computação por token do que o comprimento máximo. A
faixa de custo da tabela de resumo cruza duas referências: a razão de
parâmetros fora do vocabulário, que é o limite pessimista, e a vazão medida no
H100, que é o limite otimista. **É estimativa, e não medição.** Quando a
referência é 1× ou mais, o modelo é mais rápido.

| Modelo | Fora do vocabulário | Razão vs. E5 (computação) | Razão vs. E5 (H100) | Leitura |
|---|---|---|---|---|
| Arctic-M v2.0 | 113 M | 0,76 | 1,08 | Custo parecido |
| EmbeddingGemma | ~101 M, 24 camadas | 0,85 | 0,67 | O mais lento da lista |
| Granite-311m-R2 | ~110 M ativos | 0,78 | 0,90 (1,42 na versão antiga) | Depende da biblioteca |
| Serafim-100m-IR | ~86 M | 1,0 | — | Parecido; o tokenizador de português pode dar menos tokens por item, a medir |
| Granite-97m-R2 | ~28 M ativos | 3,1 | 1,25 | Mais rápido |
| Excluídos de ~303 M | 303 M | 0,28 | — | ~3,5× mais lentos |

**O que isso significa em horas \[Inf.].** O cálculo supõe que gerar o vetor e
gravar no índice são etapas sucessivas.

1. A indexação a 68 itens/s gasta ~14,7 ms por item.
2. O modelo gasta ~5,0 ms (200 itens/s). Sobram ~9,7 ms fora do modelo.
3. Um modelo com 0,67× da vazão sobe o item para ~17 ms, ou **~76 h**, contra 65 h.
4. Um de 0,28× vai para ~28 ms, ou **~123 h**.

Contando só o modelo, o E5-base leva ~22 h para 16 milhões de itens. Com as
descrições distintas (~67% dos itens), leva ~15 h. A diferença entre
candidatos da lista pesa menos do que a etapa de gravação. Se a C20 optar por
busca exata em fluxo, sem guardar vetor, o custo do modelo passa a dominar.

**Armazenamento \[Inf.].** Em FP32, 16 milhões de vetores ocupam:

| Dimensão | Tamanho |
|---|---|
| 768 | ~49 GB, o mesmo número da C20 |
| 384 | ~25 GB |
| 256 | ~16 GB |

Arctic-M, EmbeddingGemma e Granite-311m oferecem MRL. E5-base e Serafim não
oferecem.

**A medição que resolve.** Antes de indexar os 16 milhões, medir itens/s de
cada candidato em 10 mil descrições reais, na máquina de trabalho, com a mesma
versão da biblioteca que vai rodar a bateria. Leva minutos por modelo e
substitui toda a tabela acima.

### 6.4 O que a literatura diz sobre comparar modelos num domínio específico com texto curto

**1. Classificação geral é filtro, não veredito.** Cinco fontes, por caminhos
diferentes, convergem nisso:
- **MTEB-BR**: a ordem multilíngue prevê a do português com ρ = 0,75. Um modelo que é 3º lá é 49º aqui \[Fonte 1].
- **MTEB-PT**: a reordenação é maior em recuperação e, mais ainda, em reranqueamento \[Fonte 2].
- **BEIR**: o desempenho no domínio de treino não prediz o desempenho fora dele \[Fonte 8].
- **FinMTEB**: a correlação de ordem entre o benchmark geral e o financeiro não é significativa em nenhuma tarefa. São só 7 modelos, então isso é **falta de evidência de relação**, e não prova de ausência \[Fonte 10].
- **TREC 2023, busca de produtos**: modelo maior não vence o menor sem ajuste, "ao contrário do MTEB" \[Fonte 9].

Um caso dentro desta nota ilustra o ponto. O gte-multilingual-base é 3º em
recuperação no MTEB-PT e 77º de 156 no MTEB-BR \[Fonte 2]\[Dado 1].

**2. Em busca de produto, a palavra é linha de base forte, e a combinação
vence.** Na trilha do TREC 2023:
- o BM25 sem ajuste tem nDCG\@10 de 0,654;
- o melhor vetor sem ajuste chega a 0,661;
- a melhor corrida, que combina representação esparsa aprendida com BM25, chega a 0,751;
- várias corridas de vetor de modelos conhecidos ficam perto de zero \[Fonte 9].

O BEIR chega à mesma conclusão em 18 conjuntos: o BM25 é robusto, e os
modelos de vetor caem quando o domínio ou a tarefa mudam \[Fonte 8].

Isso confirma, para a bateria, a busca por palavra como linha de base
obrigatória e a classe de combinação da nota anterior.

**3. Detalhe de protocolo decide resultado.**
- **Prefixos.** O MTEB-PT aplicou o formato recomendado de cada modelo \[Fonte 2]. No TREC 2023, as corridas de E5 sem ajuste ficaram perto de zero: 0,117 no base e 0,011 no small \[Fonte 9]. O relatório **não diz** se usou os prefixos `query:` e `passage:`. Minha hipótese é que não usou \[Inf.]. Se a bateria errar o prefixo de um candidato, mede o erro de protocolo, e não o modelo.
- **Similaridade.** O BEIR mostra que a escolha entre cosseno e produto interno muda o comprimento do que é recuperado \[Fonte 8].

**4. Gabarito montado por busca de palavra penaliza o vetor**, e a correção
tem tamanho medido \[Fonte 8]\[Fonte 12]. No TREC-COVID, o julgamento deixou
de fora 31,8% dos dez primeiros resultados de um modelo de vetor, contra 6,4%
do BM25. Preenchidas as lacunas, o modelo de vetor passou de 0,654 para 0,735,
e ficou 6,7 pontos acima do BM25 \[Fonte 8]. É o mesmo efeito que a nota
anterior mediu com outra fonte \[Fonte 12], e reforça a validação cega com a
usuária.

**5. Adaptar ao domínio ajuda, quando há pares de treino.**
- **Finanças**: o modelo ajustado ganhou 3,6 pontos em recuperação, com p = 0,049 \[Fonte 10].
- **BEIR**: a adaptação com consultas sintéticas melhorou os domínios especializados e piorou os genéricos \[Fonte 8].
- **Compras públicas brasileiras**: o ajuste num conjunto sintético do domínio melhorou todas as métricas de agrupamento \[Fonte 11].
- **Um detalhe do FinMTEB**: em recuperação, o **modelo** explica mais variância do que o **domínio**, com soma de quadrados de 104 contra 6. Em similaridade, agrupamento e classificação, é o contrário \[Fonte 10]. Para busca, escolher bem o modelo importa mais \[Inf.].

O ajuste fica fora da bateria C3. Exige pares separados dos 231 itens, como a
nota anterior já registrou.

**6. Número e unidade.**
- **No domínio.** Em descrição de item de compra pública, número e unidade definem o item. Sem a heurística da primeira palavra, 43% a 45% dos itens ficam sem grupo \[Fonte 11].
- **Na literatura geral.** A busca trouxe trabalhos sobre a fraqueza dos modelos de vetor com números e com códigos de produto. **Não li nenhum na íntegra** (seção 13.3).

A decisão de manter unidade, quantidade e natureza como filtro estruturado,
fora do vetor, continua sendo a defesa certa \[Inf.].

**7. Texto curto, em si.** No TREC 2023, a ordem dos sistemas foi estável
entre consultas curtas e longas: τ de Kendall de 0,93 e 0,96 \[Fonte 9]. A
literatura lida não trata de **documento** tão curto quanto uma descrição de
item. Esta é a lacuna que a bateria preenche \[Inf.].

**Consequência para o desenho \[Inf.].** Com cerca de 231 itens, só diferenças
grandes se resolvem. A nota de limiares fala em margem de equivalência de ±8 a
±10 pontos. Por isso, a bateria rende mais com candidatos que **diferem em
hipótese** do que com quatro variantes da mesma receita. A lista curta foi
montada assim.

## 7. Afirmações-chave e triangulação

| Afirmação | Fontes | Situação | Força |
|---|---|---|---|
| Classificação geral ou multilíngue prevê mal a ordem num domínio ou língua específica | \[1], \[2], \[8], \[10], \[9] | Triangulada | A |
| Em busca de produto e em domínio novo, o BM25 é linha de base forte | \[8], \[9] | Triangulada | B |
| Gabarito por busca de palavra penaliza modelo de vetor | \[8], \[12] | Triangulada | B |
| EmbeddingGemma é o melhor em português nativo entre os pequenos da lista, mas não entre todos os avaliados (correção de 23/12) | \[1], \[Dado 1]; \[5] e \[6] no multilíngue | Parcial: as duas de português saem do mesmo autor | B |
| Arctic-M supera o E5-base com o mesmo porte | \[Dado 1], \[4] (CLEF), \[5] e \[6] (multilíngue) | Triangulada em benchmarks; nenhum de item | B |
| Serafim-IR não supera multilíngues em recuperação geral em português | \[1], \[Dado 1] | Fonte única (mesmo autor) | C |
| Custo relativo da tabela 6.3 | \[4], \[6], \[Inf.] | Estimativa; **não medida na máquina** | D até medir |
| O resultado em benchmarks transfere para descrição de item | — | **Sem evidência** | D |

## 8. Alternativas consideradas e descartadas

| Alternativa | Por que não |
|---|---|
| Escolher os três primeiros da classificação multilíngue | A seção 6.4, item 1, mostra que não transfere. E daria três variantes parecidas |
| Incluir um modelo grande (>1 bilhão) como teto | Não cabe no custo de 16 milhões de itens. O espaço de busca de cada item é o conjunto nacional dos doze meses anteriores (decisão de 24/11), e todo candidato precisa vetorizar esse conjunto. Um teto medido só numa amostra fica para a C20 decidir |
| Serviço comercial de vetores | Já descartado pela reprodutibilidade: o vetor muda sem aviso \[1] |
| Modelo de palavra mascarada (BERTimbau, HelBERT) sem ajuste | Já previsto como contraste negativo na nota anterior. A evidência de que vai mal em recuperação é forte \[1]\[2]. Não ocupa vaga de candidato |
| Representação esparsa aprendida (mSlideOn) | Outro paradigma, sem artigo. Fica registrado |

## 9. Limitações conhecidas

- **Nenhum benchmark lido tem descrição de item.** A transferência é hipótese.
- **Custo não medido na máquina de trabalho** para nenhum candidato. As faixas da seção 6.3 são inferência.
- **O conjunto de resultados do MTEB-BR muda.** Foi fixado pela revisão `84c8fc47`, de 01/12/2026, com 156 modelos. O artigo tem 93.
- **A média de seis tarefas não tem intervalo nesta nota.** As diferenças de 0,03 entre candidatos podem não ser significativas \[1].
- **Revisão por pares.** MTEB-BR, mE5, Arctic, EmbeddingGemma, Granite, BEIR (na versão lida) e o relatório do TREC são **preprints**.
- **Licença do Gemma.** Li as cláusulas de uso, restrição e rescisão. Não li a política de usos proibidos, e não houve análise jurídica.
- **Base do Serafim-100m.** Que é o BERTimbau base foi inferido do vocabulário, e não lido no artigo.
- **Não lidos na íntegra**: Quati, mMARCO, mGTE, BGE-M3, Qwen3 e MMTEB (seção 13.3). O que digo deles vem dos resumos ou do que outras fontes lidas relatam.

## 10. Decisão sugerida (não vinculante)

**Rodar o E5-base contra Arctic-M v2.0, EmbeddingGemma-300m e
Serafim-100m-IR.** Cada um isola uma pergunta:

| Candidato | Pergunta que isola |
|---|---|
| Arctic-M v2.0 | A receita de treino, com o mesmo porte e tokenizador |
| EmbeddingGemma | Um dos melhores modelos pequenos em português nativo |
| Serafim-100m-IR | A língua, com o objetivo de treino certo |

O resultado, qualquer que seja, vira afirmação defensável no artigo.

**O que faria mudar:**
- **Licença do Gemma inaceitável.** Troca por Granite-311m-R2.
- **Custo de 16 milhões apertar na C20.** Troca o Serafim pelo Granite-97m-R2.
- **A medição de vazão (seção 11) desmentir a tabela 6.3.** Refazer a lista.
- **A orientação preferir duas perguntas a três.** Ficar com Arctic-M e EmbeddingGemma.

## 11. Seguimentos

- [ ] **Medir vazão** dos candidatos em 10 mil descrições reais, na máquina de trabalho, fixando a versão do `transformers` (C20).
- [ ] **Registrar em fonte única, no código,** o formato de entrada de cada modelo. Hoje o prefixo é deduzido do nome do modelo. A ficha teria:
  - nome e revisão;
  - prefixo de consulta e prefixo de item;
  - teto de tokens;
  - tipo numérico;
  - se exige `trust_remote_code`.
- [ ] Decidir sobre a **licença do Gemma** (autor), com a política de usos proibidos lida.
- [ ] **Ler na íntegra** o artigo do Quati e o do mMARCO, se forem citados no texto.
- [ ] Fichar em `TCC/papers/` as fontes 2 a 10, antes de citar qualquer uma.
- [ ] Revisão adversarial desta nota.

## 12. Registro de autocrítica

- Usei a média de recuperação do MTEB-BR como eixo principal, mas são seis tarefas de longa distância do caso. Por isso a lista foi montada por hipótese, e não por posição.
- O argumento do JurisTCU a favor do Arctic-M é uma tarefa só. Está marcado como indício.
- A estimativa de horas supõe etapas sucessivas. Se a indexação já sobrepõe modelo e gravação, a diferença entre candidatos cai ainda mais.

## 13. Referências

### 13.1 Lidas na íntegra (01/12/2026, salvo indicação)

Metadados como constam no texto lido. O veículo vem do identificador. As
páginas não foram conferidas, salvo indicação. Nenhuma está em `refs.bib`.

1. STEKEL, T. R. C. *MTEB-BR: a text embedding benchmark for Brazilian Portuguese*. Preprint, 2026. arXiv:2607.04581v2. Corpo lido em 06/10/2026; apêndices C a F e tabela V lidos hoje. Fichado em `TCC/papers/stekel-2026-mteb-br.md`.
2. OKAMURA, L. H. T.; ALCOFORADO, A.; REALI COSTA, A. H. *Beyond multilingual averages: MTEB-PT, a benchmark for Portuguese sentence encoders*. Lecture Notes in Computer Science, 2026. doi:10.1007/978-3-032-39892-5_33. Evento e páginas não conferidos.
3. WANG, L. et al. *Multilingual E5 text embeddings: a technical report*. Preprint, 2024. arXiv:2402.05672.
4. YU, P.; MERRICK, L.; NUTI, G.; CAMPOS, D. *Arctic-Embed 2.0: multilingual retrieval without compromise*. Preprint, 2024. arXiv:2412.04506.
5. SCHECHTER VERA, H.; DUA, S. et al. *EmbeddingGemma: powerful and lightweight text representations*. Preprint, 2025. arXiv:2509.20354.
6. GRANITE EMBEDDING TEAM (IBM Research). *Granite Embedding Multilingual R2 models*. Preprint, 2026. arXiv:2605.13521.
7. GOMES, L.; BRANCO, A.; SILVA, J.; RODRIGUES, J.; SANTOS, R. *Open sentence embeddings for Portuguese with the Serafim PT\* encoders family*. Lecture Notes in Computer Science, 2024 (EPIA 2024, segundo a página do modelo). doi:10.1007/978-3-031-73503-5_22.
8. THAKUR, N.; REIMERS, N.; RÜCKLÉ, A.; SRIVASTAVA, A.; GUREVYCH, I. *BEIR: a heterogenous benchmark for zero-shot evaluation of information retrieval models*. Preprint, 2021. arXiv:2104.08663. A versão lida se declara "under review"; a versão publicada não foi conferida.
9. CAMPOS, D.; KALLUMADI, S.; ROSSET, C.; ZHAI, C.; MAGNANI, A. *Overview of the TREC 2023 Product Product Search Track* (sic, título como no PDF). Preprint, 2023. arXiv:2311.07861.
10. TANG, Y.; YANG, Y. *FinMTEB: Finance Massive Text Embedding Benchmark*. In: EMNLP 2025. doi:10.18653/v1/2025.emnlp-main.179.
11. BRUM, P. P. V. et al. *Unsupervised grouping of public procurement similar items: which text representation should I use?* LREC-COLING 2024, p. 17176-17185. Conferido em 06/10/2026; fichado em `TCC/papers/brum-2024-agrupamento-itens-similares.md`.
12. RASSIN, R. et al. *Evaluating D-MERIT of partial-annotation on information retrieval*. Preprint, 2024. arXiv:2406.16048v2. Fichado em `TCC/papers/rassin-2024-anotacao-parcial-recuperacao.md`.

### 13.2 Dados e documentação consultados como complemento (01/12/2026)

- **Dado 1.** Resultados públicos do MTEB-BR.
  - Origem: `huggingface.co/datasets/MTEB-BR/mteb-pt-results`, revisão `84c8fc470fca7f88c48dd2c3ee77ba1217b868dc`, arquivo `leaderboard/data.json`.
  - Versão: gerado em 2026-12-01, com 156 modelos.
  - Licença e identificador: CC-BY 4.0; doi:10.57967/hf/9491.
- **Dado 2.** Páginas públicas dos modelos, com a revisão principal na data da consulta:

  | Modelo | Revisão |
  |---|---|
  | `intfloat/multilingual-e5-base` | `d1287505…`; a revisão fixada `d13f1b27…` responde |
  | `intfloat/multilingual-e5-small` | `614241f6…` |
  | `intfloat/multilingual-e5-large-instruct` | `274baa43…` |
  | `Alibaba-NLP/gte-multilingual-base` | `6dde5e2e…` |
  | `Snowflake/snowflake-arctic-embed-m-v2.0` | `95c27414…` |
  | `ibm-granite/granite-embedding-311m-multilingual-r2` | `44399559…` |
  | `ibm-granite/granite-embedding-97m-multilingual-r2` | `835ad140…` |
  | `google/embeddinggemma-300m` | `57c266a7…`, acesso restrito |
  | `BAAI/bge-m3` | `5617a9f6…` |
  | `Qwen/Qwen3-Embedding-0.6B` | `97b0c614…` |
  | `PORTULAN/serafim-100m-portuguese-pt-sentence-encoder-ir` | `f27c45d1…` |
  | `PORTULAN/serafim-335m-portuguese-pt-sentence-encoder-ir` | `222eaea5…` |
  | `lightonai/mSlideOn` | `ef801602…` |

- **Dado 3.** Gemma Terms of Use, em `ai.google.dev/gemma/terms`, modificados em 01/04/2026. O EmbeddingGemma consta do apêndice dos termos.

### 13.3 Fila de leitura — encontrados, não lidos na íntegra, não citáveis

Metadados como a base devolveu, sem conferência.

| Título | Autoria informada | Ano | Identificador | Por que ler |
|---|---|---|---|---|
| Quati: a Brazilian Portuguese information retrieval dataset from native speakers | Bueno et al. | 2024 | doi:10.5753/stil.2024.245426 | Conjunto nativo citado como benchmark |
| mMARCO: a multilingual version of the MS MARCO passage ranking dataset | Bonifacio et al. | 2021 | arXiv:2108.13897 | Base do treino do Serafim-IR |
| mGTE: generalized long-context text representation and reranking models | Zhang et al. | 2024 | doi:10.18653/v1/2024.emnlp-industry.103 | Base do Arctic-M |
| M3-Embedding (BGE-M3) | Chen et al. | 2024 | doi:10.18653/v1/2024.findings-acl.137 | Excluído por custo; referência de porte grande |
| MMTEB: Massive Multilingual Text Embedding Benchmark | Enevoldsen et al. | 2025 | arXiv:2502.13595 | Origem do MTEB-PT |
| Measuring Brazilian Portuguese product titles similarity using embeddings | Romualdo et al. | 2021 | doi:10.5753/stil.2021.17791 | Título curto de produto em português |
| TPDR: two-step transformer-based product and class description match and retrieval | Cunha et al. | 2023 | arXiv:2310.03491 | Descrição de produto curta e ruidosa; reranqueamento sintático |
| NumColBERT: non-intrusive numeracy injection for late-interaction retrieval | Fujimaki; Kato | 2026 | doi:10.1145/3805712.3809688 | Número em recuperação densa |
| The problem of search recall in B2B DIY product catalogs | Krasnov | 2026 | sem identificador | Número e código em catálogo de 10 milhões de itens |
| A comparative evaluation of embedding models for Brazilian legislative amendments | Martins | 2026 | doi:10.5753/kdmile.2026.32143 | Comparação em domínio brasileiro, com BM25 forte |

---

## Registro de versão

| Data | Versão | Mudança | Autor |
|---|---|---|---|
| 2026-12-01 | 0.1 | Versão inicial | Rafael Nobre de Souza |
| 2026-12-23 | 0.2 | Correção: o EmbeddingGemma é um dos melhores, e não o melhor, entre os modelos pequenos em português (voyage-4-nano) | Rafael Nobre de Souza |
