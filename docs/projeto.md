# TCC — Sistemas inteligentes aplicados à gestão pública

Fonte de verdade do projeto. Leia inteiro antes de trabalhar. Toda decisão que
sobreviver a esta sessão é registrada aqui ou numa nota de decisão no vault.

## Identidade

| | |
|---|---|
| **Título** | Sistemas inteligentes aplicados à gestão pública: automação da fase preparatória e pesquisa de preços em licitações municipais |
| **Autor** | Rafael Nobre de Souza |
| **Orientadora** | Socorro Vânia Lourenço Alves — *titulação a confirmar* |
| **Instituição** | Universidade Federal do Oeste do Pará — Instituto de Engenharia e Geociências, Santarém-PA |
| **Curso** | Bacharelado em Ciência da Computação |
| **Etapas** | TCC I em 2026.2 · TCC II com defesa prevista para 2027.1 |

## Problema

A Lei nº 14.133/2021 exige, na fase preparatória de cada contratação, a
elaboração de Estudo Técnico Preliminar (ETP) e Termo de Referência (TR), além
de pesquisa de preços que fundamente o valor estimado. Em prefeituras de
pequeno porte, essa fase concentra o maior atraso do processo: as secretarias
demandantes não têm modelo padronizado para redigir os documentos, e a cotação
depende de fornecedores que respondem devagar ou não respondem.

O caso de referência é a Prefeitura de Prainha-PA, com acesso direto a servidora
do setor de licitações como fonte de domínio.

## Proposta

Aplicação web de apoio — não substitui nenhum sistema em uso pela prefeitura,
não se integra a sistema legado, e entrega documentos nos formatos que o
processo administrativo já aceita. Dois módulos:

1. **Geração assistida de minutas** de ETP e TR, a partir de formulário guiado,
   com recuperação sobre a legislação e os modelos aprovados.
2. **Composição de pesquisa de preços** a partir da API pública do Portal
   Nacional de Contratações Públicas, com tratamento estatístico dos valores
   obtidos e geração do mapa de cotação.

O recorte de banco de dados, que motiva a orientação: persistência vetorial para
a busca semântica, indexação de dados semiestruturados vindos da API, e trilha
de auditoria que permita reproduzir uma pesquisa de preços exatamente como ela
era na data em que foi realizada.

> **O levantamento de requisitos de 06/09/2026 reformulou o módulo 2.** O
> município já usa um banco de preços comercial que resolve coleta, cálculo e
> registro de procedência. O gargalo medido não é obter preço — é decidir, item
> por item, se um preço candidato é comparável ao item demandado, porque a busca
> desses sistemas é por palavra. Isso reforça o recorte de banco de dados em vez
> de enfraquecê-lo: recuperação semântica com filtro estruturado obrigatório é
> exatamente o cenário medido na iniciação científica. O escopo exato do módulo
> segue em aberto — ver `docs/requisitos/README.md`.

## Estrutura do repositório

```
.
├── docs/
│   ├── projeto.md      # este arquivo
│   ├── normas/         # guia da UFOPA + destilado operacional (gerado)
│   ├── requisitos/     # requisitos funcionais, não funcionais e regras de negócio
│   ├── tasks/          # decomposição de trabalho em andamento
│   └── pesquisas/      # investigações que sustentam decisões
├── TCC/                # vault Obsidian — notas, fichamentos, decisões, logs
├── texto/              # LaTeX
│   ├── comum/          # preâmbulo e bibliografia compartilhados
│   ├── tcc1/           # projeto (2026.2)
│   └── tcc2/           # monografia (2027.1)
├── entregas/           # os três layouts sem marcador de pendência (gerado)
├── code/               # o sistema desenvolvido
├── scripts/            # manifesto de normas e geradores
└── tests/              # testes de conformidade do texto
```

Papéis separados, sem mistura:

- **`TCC/`** é o cérebro. Leitura, decisão, requisito, rascunho e log de sessão
  moram aqui em markdown. Backlinks fazem parte do método — é o que permite
  rastrear, na hora de escrever, qual fonte sustenta cada afirmação.
- **`texto/`** é o entregável. O PDF é gerado; o `.tex` é o fonte.
- **`code/`** é o sistema: Python, Django e HTMX sobre PostgreSQL, com Qdrant
  para o índice semântico. Interface só web, e em português. O código é
  escrito em inglês, e `code/GLOSSARY.md` faz a ponte com o vocabulário do
  domínio.
- **`docs/`** é o que o repositório precisa explicar a quem chega.

## Decisões firmes

Não revisitar sem motivo técnico novo. Cada uma tem nota em `TCC/decisões/`.

| Decisão | Escolha |
|---|---|
| Norma de formatação | Guia do SIBI/Ufopa, 3ª ed. (2025), internalizado em `docs/normas/` |
| Fonte das medidas | `scripts/normas_ufopa.py` — manifesto único; `.sty` e documentação são gerados |
| Composição do texto | LaTeX, `article` + preâmbulo próprio aderente ao guia |
| Bibliografia | `biblatex` com estilo `abnt` e backend `biber` |
| Caixa nas citações | Caixa e baixa no texto, caixa alta na lista — nunca ligar a opção `accite` |
| Fonte tipográfica | Times New Roman (via `mathptmx`) |
| Documento do texto | Um texto só, o texto final do TCC, sem documento separado para TCC I e TCC II; preâmbulo e bibliografia em `texto/comum/`. Decidido em 16/12/2026 |
| Dados de domínio | Documento real nunca versionado; testes e texto usam versão sintética |
| Classificação da pesquisa | *Design Science Research*, com o estudo na prefeitura como contexto de avaliação dentro dela |
| Contribuição declarada | O protocolo que corrige o viés do gabarito — contribuição do tipo "métodos e métricas de avaliação" |
| Persistência vetorial | Qdrant, por medição própria: sob filtro de 1%, a extensão do relacional recupera 6% dos vizinhos contra 99,96% |
| Linguagem e arcabouço | Python com Django e HTMX — continuidade com o ferramental da avaliação, sem alegação de superioridade |
| Banco relacional | PostgreSQL, por `JSONB` para o retorno da API e intervalo temporal para a trilha de auditoria |
| Idioma do código | Inglês em `code/`, com termos do domínio vindos de `code/GLOSSARY.md`; interface e o resto do projeto em português |
| Ordenação dos candidatos (RF23) | Lexicográfica por faixa de comparabilidade; proximidade de valor como \|ln(preço/esperado)\|, sem fusão num escore único |
| Modelos da bateria (C3) | multilingual-E5-base, como referência, contra Arctic-embed-M v2.0, EmbeddingGemma-300m e Serafim-100m-IR |
| Execução da bateria (C20) | Busca exata em numpy sobre um vetor por descrição distinta; BM25Okapi replicado em matriz esparsa, com contraprova contra o `rank_bm25`; Serafim em 128 tokens |
| Texto da consulta (C22) | Nome do item seguido da especificação, separados por espaço, quando o nome ainda não aparece nela |
| R2 na escala nacional (C21) | Empates da linha de base só-preço por valor esperado exato, dentro de cada sorteio de ruído |
| R2 na escala nacional (C24) | Critério pré-registrado mantido; o R2 se reduz ao R1, e o G(σ) é o resultado que discrimina |
| O que decide o R1 (C23) | Precisão no top-10 julgada às cegas, do finalista contra o BM25, com os limiares do C11; o Recall\@10 fica como diagnóstico |
| Leitura do R1 julgado (C26) | Aceito, refutado por empate ou perda, ou inconclusivo; a cláusula de que empate ou perda não refutam fica só no Recall\@10 diagnóstico |
| Concordância dos julgadores (C27) | Proporção de acordo, tabela de concordância e kappa de Cohen, válido para os pares que os dois julgaram |
| Amostra da concordância (C28) | A amostra julgada pela servidora em 06/12, sem os dois pares em que uma pergunta do autor precedeu a resposta dela |
| Guia de julgamento (C29) | Embalagem diferente é não; atributo omitido é sim, salvo a quantidade da embalagem; "aproximadamente" aceita valor próximo |
| Busca por palavra (C31) | Linha de base descritiva: nome do item com todas as palavras, e a consulta do C22 como extremo; posição esperada do primeiro e do último preço escolhido |
| Limiar do R3 (C32 e C41) | Razão das médias geométricas do tempo por item abaixo de 0,80 no intervalo de 95%, com a regra de três desfechos do R1; o "sem preço" entra com o tempo até a desistência. A margem de 20% foi mantida em 31/12, depois de a servidora responder que uns 10% bastariam |
| Intervalo, blocos e amostra do R3 (C42) | Intervalo t sobre o logaritmo do tempo, com a variância de dentro de cada relatório e condição; blocos de até três itens; 40 itens sorteados em proporção aos relatórios. Decidido em 22/12 |
| Ordem dos blocos do R3 (C43) | Uma moeda só para a sessão inteira: os blocos se alternam sempre, com no máximo três itens seguidos da mesma condição. Decidido em 23/12 |
| Cadastro dos itens no R3 (C48) | Fora do tempo nas duas ferramentas: os itens já estão cadastrados quando a contagem começa; a busca é livre nas duas. Decidido em 29/12, antes da sessão |
| Limites das faixas de comparabilidade (C15) | 0,80 e 0,60, como escolha de projeto: o ajuste não distingue nenhum dos 25 pares testados. Decidido em 23/12 |
| Registro da triagem (D33) | A lista mostrada, na ordem, e o histórico de cada decisão, com quem decidiu e com o preço esperado, só no banco do Mac. Decidido em 23/12 |
| Ajuste do BM25 | Grade de k1 em {0,9; 1,2; 1,5; 2,0} e b em {0,4; 0,75; 0,9}, escolhida pelo Recall\@10 no ajuste |
| Unidade de fornecimento (D11) | Manifesto único de grafias, com as chaves do catálogo do Compras.gov.br; a embalagem é unidade própria; sem conversão de medida. Desde 31/12, quem pesquisa pode confirmar que outra unidade é a mesma embalagem, com justificativa no mapa (C58) |
| Modelo do sistema (A2) | Arctic-embed-M v2.0, o finalista da bateria, com o `transformers` fixado em 4.57.1: é a pilha que calculou os vetores avaliados |
| Coleção nacional no Qdrant (A7) | Um ponto por item, vetores FP32 em disco, HNSW com `hnsw_ef` = 200: filtro exato no próprio índice e a mesma unidade da avaliação. Revista em 15/12: quantização binária de 1,5 bit com rescore, medida na coleção real com Recall\@10 de 0,9957 e 43 ms de mediana na consulta inédita |
| Atualização da base no uso (A3) | Rotina diária no Mac: coleta as compras do dia anterior e indexa só essa fatia; a avaliação usa os vetores gravados e não muda |
| Uso de IA | Declarado no texto, com a ferramenta, as finalidades e o que é do autor (Resolução CNE/CP nº 1/2026, art. 28); o repositório pode mencioná-lo, e os commits seguem com autoria única. Decidido em 21/12 |
| Versão na sessão do R3 e no campo (C38 e C47) | Congelada numa tag de 29/12 até o fim do teste de campo, com as telas definitivas; entram só o defeito que impeça a servidora de trabalhar, e o que a travar no treino (C53), registrados com data e motivo. Ampliada em 27, 29, 30 e 31/12, sempre antes do primeiro item. A versão da sessão é a tag `r3-session-2027-01-01` |
| Importação por planilha e fornecedor no mapa (C49) | Entram antes da sessão do R3 e valem até o fim do campo: não mexem na triagem. O mapa mostra a empresa vencedora com CNPJ, e nunca identifica pessoa física. Decidido em 29/12 |
| Soma de demandas e nome (C51 e C60) | Junta só linhas iguais de secretarias diferentes, com confirmação; o sistema se chama Equipara. Decidido em 29/12. A assinatura do mapa ficou escondida em 31/12, atrás de uma configuração: a servidora assina só o edital, e nenhum documento do sistema pede assinatura |
| Treino antes da sessão do R3 (C53) | Um processo real de cerca de 32 itens, uma vez só, sem cronômetro, da importação ao mapa emitido; pronta depois de cinco itens seguidos sem ajuda; a sessão fica para outro dia. O R3 passa a valer para quem já conhece o sistema. Decidido em 29/12 |
| Páginas e filtro na triagem (C54) | Páginas de 20 candidatos, até 100, e o filtro de só preços homologados. Sem filtro, a primeira página é a mesma busca avaliada no R1 e no R2. Entram antes da sessão do R3. Decidido em 29/12. Desde 31/12, esse filtro e a localidade continuam ligados no item seguinte do mesmo processo, com aviso |
| Métodos e arredondamento do valor estimado (C55 e D14) | Média, mediana, menor valor ou média saneada, com a regra do banco de preços; nenhum vem marcado. Centavo mais próximo. O mapa abre com a explicação do cálculo. Decidido em 29/12 |
| Filtros da busca e opções do mapa (C56 e C57) | Localidade e faixa de preço, desligadas no primeiro item de cada processo, sem mudar a busca avaliada; a pessoa escolhe o que entra no mapa, menos o que a IN 65/2021 exige, e o sistema guarda a última escolha. Entram antes do treino. Decidido em 30/12 |
| Preço de contratação antiga (C46) | Aviso no candidato e na página do processo quando a contratação foi concluída há mais de um ano, sem bloquear: a norma aceita a que ainda está em execução. Decidido em 27/12 |
| Tempo em janeiro (C52) | Dois fins de semana controlados, 20 itens cada, cada item nas duas ferramentas, com metade começando em cada uma; a regra da análise foi fixada antes da sessão do R3, que continua decidindo sozinha. Substitui a C40. Decidido em 29/12 |
| Documento da pesquisa (D27 e D28) | O PDF congela os dados do cálculo na emissão e nunca muda; mudança posterior gera versão nova. Gerado pela WeasyPrint, com os dados anexados. Decidido em 22/12 |
| Hospedagem do teste de campo (A8) | O Mac do autor, a R$ 0, publicado pelo Tailscale Serve só na rede privada, onde entra o notebook da servidora: nenhum endereço público, e o orçamento sigiloso não sai do Mac. O Funnel saiu em 21/12 |

## Política de dados

Documento real de processo licitatório — edital, ETP, TR, certidão, proposta,
mapa de cotação — entra em `dados-dominio/`, que não é versionado. Dele se
deriva à mão uma versão sintética, com a mesma estrutura e nenhum dado
verdadeiro, e é essa que aparece em teste, exemplo, figura e anexo.

A regra vale também para as notas do vault: não colar trecho literal de
documento real, nem "só para ilustrar". O repositório é público, e nome de
servidor, CNPJ de fornecedor e valor contratado não voltam atrás depois de
publicados.

O teste de campo pode receber orçamento sigiloso real (Lei 14.133/2021,
art. 24), decidido em 15/12/2026. Esse valor fica só no banco do Mac do autor:
não aparece em log, não é versionado, não vai para cópia em nuvem e não sai em
exportação de teste.

## Convenções do vault

| Pasta | Conteúdo |
|---|---|
| `papers/` | Um fichamento por trabalho lido, com frontmatter e citação conferida na fonte |
| `referência/` | Notas conceituais reusáveis, linkáveis a partir de fichamentos e rascunhos |
| `decisões/` | Uma nota datada por decisão: contexto, opções, escolha, consequência, critério de revisão |
| `requisitos/` | Sessões com a fonte de domínio: o que foi dito, o que foi inferido, o que ficou em aberto |
| `validações/` | Testes com usuário e medições, com configuração e resultado |
| `drafts/` | Trechos destinados ao texto, com backlink para a fonte de cada afirmação |
| `lições/` | Erros cometidos e a regra que evita repeti-los |
| `sessões/` | Log condensado por sessão: onde paramos, o que foi entregue, próximo passo |

Antes de criar nota nova, verifique se há template em `TCC/_templates/`.

As pastas `requisitos/` e `lições/` existem no vault mas não são versionadas:
a primeira guarda relato de trabalho de terceiros, a segunda registra erros
próprios. As duas são de uso interno.

## Rigor bibliográfico

Regra dura, herdada de erro já cometido: **nunca preencher metadados de citação
a partir de memória.** Venue, ano, volume, páginas, tipo de trabalho e ordem das
iniciais dos autores são conferidos na fonte primária — o PDF do artigo, o
portal oficial da norma. Enquanto não conferida, a entrada em `refs.bib` fica
marcada com `VERIFICAR` e não pode ser citada no texto.

Toda referência usada no trabalho tem o PDF guardado em `TCC/papers/`, com nome
`autor-ano-assunto.pdf`, inclusive lei, instrução normativa e página oficial,
salvas em PDF. Os PDFs não são versionados. Fonte só é citada depois de lida
inteira: resumo e fichamento não substituem o texto. O que falta baixar fica
listado no backlog, na seção de pesquisa.

## Como trabalhar

```bash
# texto
cd texto/tcc1 && make pdf          # compila os três layouts; `make watch` ao salvar
cd texto/tcc2 && make pdf

# versão apresentável, sem os marcadores de pendência
python scripts/gerar_entregas.py   # regera entregas/
python scripts/gerar_figuras.py    # regera as figuras dos diagramas
python scripts/gerar_bpmn.py       # regera a figura do processo em BPMN

# normas e siglas
python scripts/gerar_normas.py     # regera .sty e docs/normas/README.md
python scripts/gerar_siglas.py     # regera texto/comum/siglas-lista.tex

# requisitos
python scripts/gerar_requisitos.py # regera .docx e .pdf a partir do README.md
python scripts/gerar_contagem_requisitos.py # regera as contagens citadas no texto

pytest -m "not lento"              # manifesto e guardas de frescor
pytest                             # inclui conformidade do PDF compilado
```

O `.sty` gerado e a tabela de normas **não** são editados à mão: mude o
manifesto e regere. O teste falha se o disco divergir.

## Cronograma

| Etapa | Período | Entrega |
|---|---|---|
| 1 — Definição do tema e do problema | 2026.2 | Tema aceito pela orientadora |
| 2 — Revisão bibliográfica | 2026.2 | Fichamentos e fundamentação |
| 3 — Levantamento de requisitos | 2026.2 | Registro das sessões com a fonte de domínio |
| 4 — Modelagem de dados e arquitetura | 2026.2 | Modelo e decisões registradas |
| ▶ **TCC I** | fim de 2026.2 | Projeto qualificado |
| 5 — Implementação | 2027.1 | Sistema funcionando |
| 6 — Avaliação | 2027.1 | Resultados medidos |
| ▶ **TCC II** | fim de 2027.1 | Monografia e defesa |

A tabela do documento LaTeX é a versão canônica; esta espelha. Datas reais de
execução ficam em `TCC/sessões/` — cronograma de planejamento e log de execução
são coisas diferentes e não devem ser confundidos.

## Hardware

Máquina de trabalho desde 18/08/2026: MacBook com Apple M4, 10 núcleos, 16 GiB
de memória unificada, SSD de 460 GiB.

Antes: notebook Dell G15 5530 com Fedora Linux — Intel i5-13450HX (10c/16t),
16 GiB DDR5, NVMe 1 TB, NVIDIA RTX 3050 6 GB. Continua disponível, e é a única
das duas com GPU dedicada: se algum experimento exigir treinar ou rodar modelo
localmente, é nela.

A troca importa para o texto: o `README.md` traz o preparo do ambiente nas duas
plataformas, com as duas dependências que só o macOS exige (`libthai` para o
`biber` iniciar, `cm-super` para o PDF não sair com fonte rasterizada).

## Pendências abertas

A lista vive em **`docs/tasks/backlog.md`**, que é a fonte única. Cada item diz
quem resolve — autor, fonte de domínio, orientação, instituição ou terceiro —,
porque é isso que separa o que pode andar agora do que está bloqueado em alguém.

Esta seção não repete a lista de propósito. Pendência copiada em dois lugares
envelhece num deles, e quem lê não descobre qual.

O caminho crítico em 01/01/2027, só para orientar a leitura:

1. Fazer a sessão do R3, em 02 ou 03/01/2027, sem ensaio do autor, dispensado por ele em 29/12.
   O treino com um processo real (C53) foi feito em 31/12, e o que travou nele foi consertado em 01/01
   (C58). As telas definitivas já entraram, e a
   versão congela até o fim do campo (C47). A página de cronômetro, o sorteio
   dos palpites (C33) e a tela de cadastro dos itens (RF42), com a reescrita da busca (RF43), estão prontos. O intervalo t, os
   blocos de três itens, a ordem deles (C43) e o sorteio dos 40 itens
   cronometrados (C42) também. A margem ficou em 20% (C41).
2. Preparar o teste de campo no Mac (A8): o endurecimento e as decisões da
   triagem no banco (RF40) estão integrados e migrados no Mac, e a auditoria
   de segurança não achou falha explorável. A servidora entra pela rede
   privada da Tailscale, no notebook dela (C35), já configurado. Faltam instalar no Mac a rotina diária de
   atualização da base (A3), que está pronta, e o ensaio da rede da servidora. O
   sistema já fecha a pesquisa de preços, com valor estimado, memória de cálculo
   e mapa de cotação (C37), desde 22/12.
3. Escrever no texto os resultados já medidos. O texto em andamento é o texto
   final do TCC, decidido em 16/12, e os resultados entram por inteiro.

O modelo do sistema passou a ser o Arctic (A2), e o índice definitivo, com um
ponto por item (A7), foi construído em 15/12: são 16,4 milhões de pontos, com
quantização binária de 1,5 bit, e a tela de pesquisa já busca nele.

O Arctic saiu finalista na rodada de ajuste de 05/12/2026. O R1, julgado às
cegas e com a chave aberta em 14/12, saiu inconclusivo, com sinal a favor do
Arctic. As duas validações estão em `TCC/validações/`.

As decisões de escopo dos dois módulos e do desenho da avaliação foram fechadas
em 06/09/2026 e estão registradas em `TCC/decisões/`.
