---
tipo: draft
destino: "texto/tcc1/secoes/04a-resultados-medidos.tex"
status: rascunho
tags: [draft, resultados, r1, r2, bateria, c31, a7]
---

# Resultados medidos: mapa de cada afirmação para a fonte

> **Status:** rascunho. O texto está em `texto/tcc1/secoes/04a-resultados-medidos.tex`,
> incluído depois de `04-desenvolvimento` nos três layouts. Este arquivo guarda só o
> mapa de afirmações e fontes, para a regra de backlink do vault. Todo número do `.tex`
> foi conferido no arquivo citado na coluna da direita. Só entram agregados: nenhum
> documento real, nome ou data de relatório.

Siglas das fontes: **V-ajuste** = [[../validações/2026-12-05-rodada-de-ajuste-da-bateria]];
**V-audit** = [[../validações/2026-12-04-auditoria-de-falsos-negativos-c23]];
**V-r1** = [[../validações/2026-12-14-r1-julgado]];
**V-busca** = [[../validações/2026-12-15-busca-por-palavra-simulada]].

## 1. Abertura da seção

| Afirmação no texto | Fonte |
|---|---|
| R1 verifica se os dez primeiros trazem preços do mesmo produto; R2, se o ganho vem do texto ou só do preço; R3 mede o tempo de decisão por item; R4 a R8 ainda não medidos | `texto/tcc1/secoes/05-resultados-esperados.tex`, Tabela de resultados esperados; [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]]; `docs/tasks/backlog.md`, linhas C11, C32 |

## 2. Modelos de representação: a bateria e o ajuste

| Afirmação no texto | Valor | Fonte |
|---|---|---|
| Os quatro modelos e o BM25 comparados no ajuste, 92 itens | 92 | [[../decisões/2026-12-03-modelos-da-bateria]]; [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]] (partição) |
| E5 foi o modelo provisório da busca | — | `texto/tcc1/secoes/04-desenvolvimento.tex`, subseção das decisões abertas; [[../decisões/2026-11-24-modelo-provisorio-da-busca]] |
| Serafim corta a entrada em 128 tokens | 128 | [[../decisões/2026-12-03-execucao-da-bateria]] |
| IR = recuperação de informação, expandida antes da primeira menção visível de "Serafim-100m-IR" (padrão "extenso (SIGLA)") | — | Nome do modelo em [[../decisões/2026-12-03-modelos-da-bateria]]; a glosa da sigla é de manual |
| Busca exata sobre um vetor por descrição distinta; BM25 como réplica vetorizada do BM25 Okapi | — | [[../decisões/2026-12-03-execucao-da-bateria]] |
| Réplica do BM25: diferença zero contra o `rank_bm25` em 1 milhão de itens e nas 231 consultas, 20 primeiros idênticos | 1 milhão; 231; 20 | [[../sessões/2026-12-03]], seção "O que foi conferido" (revisão do R1 nacional) |
| Base das modalidades consideradas na avaliação (pregão eletrônico, dispensa e pregão presencial; códigos 6, 7 e 8) com 16.407.848 itens e 9.929.067 descrições distintas; o espaço de busca de cada item é a janela de 12 meses até a data da pesquisa; a união dos espaços dos 92 itens do ajuste tem 14.629.509 itens | 16.407.848; 9.929.067; 12; 14.629.509 | V-ajuste, "Configuração"; modalidades 6, 7 e 8 em [[../sessões/2026-12-03]] ("A exportação considera só as modalidades 6, 7 e 8") e `code/evaluation/benchmark.py:23` (`ALLOWED_MODALITIES = (6, 7, 8)`); os nomes vêm do comentário em `code/tests/test_fetch_pncp_command.py:455` e de `03-metodologia.tex`; a janela de 12 meses está em `code/evaluation/benchmark.py:1107` (`survey_date_window`), conferida na revisão de 22/12. O rótulo "ano civil" da nota da busca por palavra era erro e foi corrigido |
| Cosseno mínimo da recodificação em 1.000 descrições | acima de 0,9999999999 | V-ajuste, "Vetores" |
| Sobreposição dos 10 primeiros vizinhos entre a busca com o vetor da placa em nuvem e com o recodificado localmente: 1,0 (E5, Serafim, Gemma); Arctic 0,9998 em média, mínimo 0,9 | 1,0; 0,9998; 0,9 | V-ajuste, "Vetores"; [[../decisões/2026-12-01-vetores-da-bateria-no-colab]], "Equivalência" |
| Proveniência mista do Gemma; duas amostras com cosseno mínimo 1,000000 | 24 h; 1,000000 | V-ajuste, "Vetores" |
| Em 103 das 231 consultas o nome não aparece na especificação | 103; 231 | [[../decisões/2026-12-04-texto-da-consulta]], "Contexto" |
| Consulta com nome e especificação: Recall\@10 do E5 de 0,017 para 0,046; BM25 de 0,016 para 0,027 | 0,017; 0,046; 0,016; 0,027 | [[../decisões/2026-12-04-texto-da-consulta]], "Justificativa"; `docs/tasks/backlog.md`, C22 |
| Grade do BM25: 12 combinações; escolhida k1 = 2,0 e b = 0,75 pelo desempate no MRR\@20; 4 combinações empatam no maior Recall\@10; variação de 0,0054, meio item em 92; BM25 entre 0,027 e 0,033; padrão da biblioteca em 0,0272; k1 na borda | 12; 2,0; 0,75; 4; 0,0054; 0,027 a 0,033; 0,0272 | [[../decisões/2026-12-05-ajuste-do-bm25-por-grade]], "Resultado da execução" |
| Tabela de modelos: Recall\@10, intervalos, MRR\@20, diferença para o BM25 e intervalos | ver tabela do `.tex` | V-ajuste, tabela "Resultado" (Recall\@10 e MRR\@20) e seção "Comparação dos quatro modelos com intervalos" |
| Arctic com quase o dobro do segundo; finalista sem desempate | 0,0861 contra 0,0461 | V-ajuste, "Finalista: Arctic" |
| Arctic menos E5, Gemma, Serafim, com intervalos | +0,0400 (+0,013 a +0,074); +0,0459 (+0,005 a +0,094); +0,0658 (+0,018 a +0,118) | V-ajuste, tabela de comparação |
| Correção de Bonferroni: Gemma de −0,002 a +0,105; E5 de +0,008 a +0,084; Serafim de +0,008 a +0,129; contra o BM25 em quatro comparações de +0,004 a +0,113 | os da coluna | V-ajuste, "Limites da leitura" |
| Estratos: 82 itens curtos (Arctic 0,0845; BM25 0,0244); 10 itens longos (os dois em 0,10; Gemma e Serafim em zero) | 82; 0,0845; 0,0244; 10; 0,10 | V-ajuste, "Estratos de comprimento" |
| Estrato longo = item com algum relevante acima de 128 tokens no tokenizador do Serafim | 128 | [[../decisões/2026-12-04-estrato-do-corte-do-serafim]] |
| O Arctic foi escolhido nos mesmos itens; vantagem tende a ser otimista (texto da fonte); intervalos largos; medição rodou só Arctic e BM25 | — | V-ajuste, "Limites da leitura" |
| Correção de Bonferroni: cada intervalo passa a ter confiança de 1 − 0,05/m, 98,3% para m = 3 e 98,75% para m = 4; token e tokenizador (glosas) | 0,05; 3; 4; 98,3%; 98,75% | m vem de V-ajuste, "Limites da leitura" (três comparações do Arctic contra os outros modelos; quatro contando o BM25). O nível é a conta 1 − 0,05/m: o script que gerou os intervalos não está no repositório, e o texto não confere o nível pelo código. Token e tokenizador são glosas de manual, sem arquivo do repositório |

## 3. Auditoria dos falsos negativos

| Afirmação no texto | Valor | Fonte |
|---|---|---|
| Recall\@10 abaixo de 0,05 no ajuste | 0,05 | V-audit, "Pergunta"; [[../decisões/2026-12-05-r1-por-precisao-julgada]], "Contexto" |
| 20 itens do ajuste, semente fixa; E5 e BM25 com k1 = 1,5 e b = 0,75, 10 primeiros reduzidos a descrições distintas | 20; 1,5; 0,75; 10 | V-audit, "Configuração"; [[../decisões/2026-12-05-ajuste-do-bm25-por-grade]], "Contexto" (padrão da biblioteca) |
| Conjunto de 10 a 20 descrições por item, mediana 15,5; 298 pares | 10 a 20; 15,5; 298 | V-audit, "Resultado" |
| Julgamento às cegas pelo autor; as três respostas | — | V-audit, "Como foi medido" |
| Critério de leitura: menos de 2 dos 20 itens, chão do sistema | 2; 20 | V-audit, "Resultado" (parágrafo "Pelo critério de leitura"); critério original em "Como foi medido" (menos de 1 em cada 10) |
| Tabela: 0,68 (96 de 142) e 0,60 (80 de 133); 19 e 18 de 20; estrita 17 e 15; leniente 19 e 19; indecisão 7,6% e 13,6% | os da tabela | V-audit, "Resultado" |
| Controle: 4 rotuladas, todas do E5, 3 sim, 1 não dá para saber, 0 não; BM25 nenhuma | 4; 3; 1; 0 | V-audit, "Resultado" |
| 185 de 298 pares com observação; três situações sem regra | 185; 298 | V-audit, "Resultado" e "Observações" |
| Chão do Recall\@10 vem do gabarito | — | V-audit, "Resultado"; [[../decisões/2026-12-05-r1-por-precisao-julgada]], "Justificativa" |
| Vinte itens dão a ordem de grandeza; julgador é o autor | — | V-audit, "Observações" e "Como foi medido" (Julgador) |

## 4. R1 julgado

| Afirmação no texto | Valor | Fonte |
|---|---|---|
| 139 itens; resumo da partição iniciado por 2c2e7bd5 | 139; `2c2e7bd5…` | V-r1, "Configuração" |
| Conjunto julgado: união das descrições distintas dos dez primeiros dos dois métodos, com empatados na fronteira; 2.056 pares | 2.056 | V-r1, "Configuração" |
| Os 94 grupos empatados na fronteira são por item e por método; em 10 deles o grupo tinha mais de 20 linhas de preço, e 20 linhas foram sorteadas, com o julgamento das descrições delas | 10; 94; 20 | [[../sessões/2026-12-05]], item 18; `code/evaluation/battery/judgment_pool.py:305` (um grupo de fronteira por item e por método), `:331-341` (`boundary_rng.sample` de `boundary_cap` = 20 registros quando o grupo passa de 20), `:24` (`DEFAULT_BOUNDARY_CAP = 20`) |
| A amostra de fronteira atingiu 10 dos 139 itens | 10; 139 | Campo agregado `pool_diagnostics.items_with_any_boundary_sampling` do JSON de pontuação do R1, em `dados-dominio/avaliacao/julgamento/` (não versionado). Só esta contagem foi levada ao texto; o campo é calculado em `judgment_score.py` (`items_with_bg_sampled`) |
| Nenhum dos 139 itens tem menos de dez linhas de preço no espaço de busca; denominador de dez para todos | 0; 139 | Campo agregado `pool_diagnostics.corpus_lt_10_count` do mesmo JSON (não versionado), valor 0, sobre `pool_diagnostics.items_count` = 139. O código (`judgment_score.py`, linhas 532-538 e 575, 1175) conta os itens cujo `corpus_size`, o tamanho de C(q) calculado em `judgment_pool.py` (linhas 244-250), fica abaixo de `R1_CUTOFF` = 10, sobre todos os itens do pool; a decisão [[../decisões/2026-12-05-r1-por-precisao-julgada]] manda contá-los |
| Primeira exportação com 2.051 pares; cinco julgados antes da chave; nenhuma resposta mudou | 2.051; 5 | V-r1, "Exportação" |
| 10.000 reamostras de itens, 10.000 permutações, semente 42 | 10.000; 42 | V-r1, "Pontuação" |
| P\@10: Arctic 0,586; BM25 0,501; diferença +0,084; IC 95% [+0,040; +0,128]; IC 90% [+0,047; +0,121]; p = 0,0007; inconclusivo | os da tabela | V-r1, "Resultado" |
| Leitura: aceito exigiria limite inferior acima de 0,05; empate, IC 90% em ±0,08; perda, IC 95% abaixo de zero | 0,05; 0,08 | [[../decisões/2026-12-05-empate-ou-perda-no-r1-julgado]], "Decisão"; V-r1, "Como foi medido" |
| 0,84 candidato a mais entre os dez primeiros | 0,84 | V-r1, "Resultado" |
| Para o limite inferior passar de 0,05 a diferença teria de ser cerca de 0,095 | 0,095 | V-r1, "Observações" |
| Barra prática de cerca de 13 pontos; ganho menor tem desfecho provável inconclusivo | 13 | `texto/tcc1/secoes/03-metodologia.tex`, fim do critério de R1; [[../decisões/2026-12-05-r1-por-precisao-julgada]], "Justificativa" (O poder) |
| Sensibilidade: sem "não dá para saber" +0,055 [+0,010; +0,100], 138 itens; por descrição distinta 0,584 contra 0,493, +0,091 [+0,049; +0,133] | os da tabela | V-r1, "Sensibilidade" |
| "Não dá para saber" em 208 pares, 10%; 12,6% das posições do BM25 e 5,5% das do Arctic; conta principal favorece o Arctic; um item sai da conta | 208; 10%; 12,6%; 5,5% | V-r1, "Sensibilidade" |
| Recall\@10 diagnóstico: 0,064 e 0,037; +0,027 [−0,008; +0,065]; mesma direção | os da frase | V-r1, "Recall\@10, o diagnóstico de 05/12" |
| Regra de chão: maior dos dois abaixo de 0,08 é inconclusivo pelo instrumento | 0,08 | [[../decisões/2026-12-05-r1-por-precisao-julgada]], "O Recall\@10 fica como diagnóstico"; `texto/tcc1/secoes/03-metodologia.tex` |
| 29 pares do gabarito; autor sim 23, não 4, não dá para saber 2; 85% de sim | 29; 23; 4; 2; 85% | V-r1, "Pares do gabarito" |
| O "sem arredondar" da legenda da tabela do R1 | — | **Inferência aritmética**: 0,586 − 0,501 = 0,085, e o arquivo traz +0,084; a diferença sai do cálculo sobre os valores não arredondados. Não está dito em arquivo |

## 5. Concordância

| Afirmação no texto | Valor | Fonte |
|---|---|---|
| 105 pares de 7 itens; 1 em branco; 2 excluídos por pergunta do autor; 102 pares | 105; 7; 1; 2; 102 | V-r1, "Concordância com a servidora"; [[../decisões/2026-12-06-amostra-da-concordancia-mantida]] |
| Autor julgou sem ler a transcrição nem o relato da sessão | — | V-r1, mesma seção; [[../decisões/2026-12-06-amostra-da-concordancia-mantida]], "Consequência" |
| Guia saiu das justificativas dela, depois do julgamento dela e antes do do autor | — | [[../decisões/2026-12-06-regras-do-guia-de-julgamento]], "Consequência"; `texto/tcc1/secoes/03-metodologia.tex` |
| Critério fixado antes da sessão | — | [[../decisões/2026-12-05-relato-da-concordancia]] ("antes de qualquer julgamento") |
| Acordo 0,80 [0,61; 0,96] e 0,83 [0,63; 0,97]; kappa 0,60 [0,32; 0,82] e 0,63 [0,27; 0,92]; 10.000 reamostras, semente 42 | os da tabela | V-r1, tabela de medidas |
| Tabela 3 × 3: 61, 0, 0 / 2, 21, 3 / 15, 0, 0 | os da tabela | V-r1, tabela de concordância |
| 20 discordâncias na mesma direção; 15 são "não dá para saber" do autor contra "sim" dela | 20; 15 | V-r1, "Concordância" |
| Julgamento do autor mais restrito (inferência); efeito sobre a diferença depende dos pares; +0,055 | +0,055 | V-r1, "Leitura para o R1 \[inferência\]" |
| κ vale para os 102 pares e não se estende ao procedimento; intervalos largos; limite inferior de 0,32 | 0,32 | V-r1; [[../decisões/2026-12-05-relato-da-concordancia]] |
| Precisão por julgador nos mesmos itens não entra | — | V-r1, último item de "Concordância" |

## 6. Busca por palavra

| Afirmação no texto | Valor | Fonte |
|---|---|---|
| Duas consultas, linha de preço como unidade, roda nos dois subconjuntos, só descritiva; mesmo espaço de busca do R1, doze meses até a data da pesquisa | 12 | V-busca, "Configuração" (rótulo corrigido em 22/12); [[../decisões/2026-12-08-busca-exata-como-linha-de-base]] com a emenda de 14/12 |
| Contraprova: diferença máxima 0,0 contra o Recall\@10 gravado | 0,0 | V-busca, "Configuração" |
| Ajuste: BM25 e quatro modelos; medição: BM25 e Arctic | — | V-busca, "Configuração" |
| Tabela do conjunto: vazios, sem preço escolhido, com algum, fração, cobertura, N, N máximo, Recall\@10 esperado | os da tabela | V-busca, Tabela 1 |
| Recall\@10 dos métodos, para comparar | 0,086; 0,046; 0,040; 0,033; 0,020; 0,064; 0,037 | V-busca, depois da Tabela 1 (e V-ajuste) |
| 68 itens sem preço no ajuste; em 66, nem a descrição do preço escolhido contém todas as palavras; nos outros 2, "Outros Entes Públicos", fora do PNCP | 68; 66; 2 | V-busca, "Observações" |
| Hipótese de que ela busque com menos palavras; sondas de janeiro | — | V-busca, "Observações" (a fonte diz "deve buscar"; o texto rebaixou a hipótese) |
| Tabela de esforço igualado: só as médias; traço nos métodos não rodados na medição | os da tabela | V-busca, Tabela 2 |
| Trios acima/abaixo/igual, no texto só as contagens de "acima": Arctic 7 de 49, 4 de 30, 10 de 86, 2 de 44; BM25 5, 2, 5, 1; os outros três modelos, no máximo 6 por coluna do ajuste | 7; 4; 10; 2; 5; 2; 5; 1; 6 | V-busca, Tabela 2 (ordem acima, abaixo, igual dada na legenda da tabela) |
| Busca simulada cobre mais que qualquer método nos itens com conjunto não vazio; Arctic à frente dos outros métodos nas duas partições | — | V-busca, "Observações" |
| Tabela da lista inteira | os da tabela | V-busca, Tabela 3 |
| Arctic: primeiro entre os 100 primeiros em 31 de 92 contra 13 do BM25; 1.000 primeiros em 69 contra 52; medição 40 e 97 contra 21 e 65 | 31; 13; 69; 52; 40; 97; 21; 65 | V-busca, Tabela 3 |
| Menor mediana do último preço nas duas partições; Gemma 328 contra 359 no primeiro | 328; 359 | V-busca, "Observações" |
| Itens em que a busca pelo nome achou preço: medianas do primeiro e do último | ajuste 190/255, 641/1.851, 885/3.167, 350/1.360; medição 665/776, 444/1.122, 1.282/11.976 | V-busca, Tabela 4 |
| Gabarito saiu de buscas por palavra; teto otimista; cobertura só conta preços escolhidos; cobertura contra o *pool* do R1 não calculada; sem teste | — | V-busca, "Como foi medido" e "Observações" |

## 7. R2 e G(σ)

| Afirmação no texto | Valor | Fonte |
|---|---|---|
| Só-preço sem relevante entre os dez primeiros em nenhum nível, nenhum item fácil | — | V-ajuste, "R2 no ajuste (C24)" |
| As três condições do R2: R1 aceito; sistema supera o só-preço em σ = 0,25 com limite inferior do IC95 acima de zero; ganho do finalista sobre o BM25 persiste nos itens difíceis | 0,25 | [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]], "R2" |
| Segunda condição passa sem separar; terceira repete o R1 sobre todos os itens | — | [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]], "Contexto"; `docs/tasks/backlog.md`, C24 |
| Critério mantido; R2 aceito se reduz a R1 aceito, nessa escala | — | [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]], "Decisão" |
| O R2 não é aceito porque o R1 não foi, e não se declara refutado porque o critério não tem cláusula de refutação | — | Leitura dada pelo coordenador em 22/12 (revisão independente); o critério de 11-24 só define "R2 é aceito se as três condições valerem" |
| R2 na medição não calculado, à espera dos limites de faixa (provisórios) | 0,80; 0,60 | [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]]; `docs/tasks/backlog.md`, C15 |
| G(σ) = Recall\@10 com σ menos Recall\@10 sem âncora; só relato; sistema = 20 primeiros reordenados pelo RF23 | — | [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]], "R2" |
| Antes do vocabulário de unidades 3,5% dos 20 primeiros tinham proximidade definida; depois 61,4% | 3,5%; 61,4% | V-ajuste, "R2 no ajuste"; [[../decisões/2026-12-05-vocabulario-de-unidades]] |
| G(σ): 0,0036; 0,0038; 0,0037; 0,0015; −0,0015 | os da tabela | V-ajuste, tabela de σ; [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]], "Contexto" |
| 200 sorteios, 10.000 reamostras, semente 42; σ = 0 é o limite superior | 200; 10.000; 42 | V-ajuste, "Configuração"; [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]] |
| 0,0037 equivale a um terço de item em 92 | 0,0037; 92 | V-ajuste |
| Ganho do sistema sobre o só-preço em σ = 0,25: 0,0895 [0,048; 0,138], ligado à segunda condição e com aviso de que vem do ajuste, onde o Arctic foi escolhido, e de que a ordenação usou limites provisórios | 0,0895 | V-ajuste; o aviso segue o de V-ajuste, "Limites da leitura" |
| Hipótese não medida: preço só reordena dentro da faixa, limites provisórios 0,80 e 0,60 | 0,80; 0,60 | V-ajuste, "Observações"; [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]], "Consequência" |

**G(σ) na partição de medição: não está medido em arquivo.** O texto diz só que o R2
na medição não foi calculado. O G(σ) da tabela é o do ajuste.

Conferência de 22/12, a pedido do coordenador, depois que a metodologia passou a
dizer que o R2 se reduz ao R1 e que o G(σ) é o resultado que discrimina: os cinco
valores do G(σ) (0,0036; 0,0038; 0,0037; 0,0015; −0,0015), o ganho sobre o
só-preço em σ = 0,25 (0,0895, intervalo de 95% de 0,048 a 0,138), os 61,4% contra
3,5% e as constantes de execução (200 sorteios, 10.000 reamostras, semente 42)
foram relidos no próprio arquivo da validação de 05/12, nas linhas 33 e 94 a 106,
e conferem com a seção 04a.

## 8. Índice da coleção nacional

| Afirmação no texto | Valor | Fonte |
|---|---|---|
| 16.408.810 pontos, o mesmo total do banco, vetor em precisão simples em disco | 16.408.810 | `docs/tasks/backlog.md`, A7 ("Construído em 15/12"); [[../decisões/2026-12-15-armazenamento-da-colecao-nacional]] |
| Recall contra a busca exata em numpy, 231 consultas, janela de 12 meses, limite 20, empate como acerto; 33 consultas inéditas por configuração | 231; 20; 33 | `docs/pesquisas/armazenamento-da-colecao-nacional.md`, seção 12, "Como" |
| Tabela das quatro configurações | os da tabela | [[../decisões/2026-12-15-armazenamento-da-colecao-nacional]], tabela da revisão; `docs/pesquisas/armazenamento-da-colecao-nacional.md`, seção 12 "Resultados" |
| Latência do FP32 antes da quantização: 1,5 s de mediana do servidor em 10 consultas escritas para o teste, logo depois da construção; 3,2 s de mediana do servidor em 33 consultas inéditas (3.154 ms da tabela) | 1,5 s; 10; 3,2 s; 33 | `docs/pesquisas/armazenamento-da-colecao-nacional.md`, seção 11 (1.520 ms, n = 10, consultas escritas) e seção 12 "Resultados"; [[../decisões/2026-12-15-armazenamento-da-colecao-nacional]]. O 1,8 s do backlog é ponta a ponta pela tela e não entra |
| 962 pontos a mais que a base de 16.407.848: 16.407.644 itens herdaram o vetor da descrição, 204 vazios (somam 16.407.848) e 962 itens de duas modalidades fora do espaço de busca da avaliação, codificados na carga | 962; 16.407.644; 204 | `docs/tasks/backlog.md`, A7 ("Construído em 15/12"; ali as duas são as modalidades 9 e 12); 16.407.848 + 962 = 16.408.810. O texto não nomeia as duas: nenhum arquivo de `code/` ou `docs/` define os códigos 9 e 12 por escrito |
| Mínimo de 0,99 de recall fixado antes; critério de 100 ms | 0,99; 100 ms | mesma seção 12, "Como" e "Leitura" |
| 2 bits: ganho de 0,0013 no Recall\@10; cerca de 0,7 GiB a mais, pela diferença entre 6,6 e 5,9 GiB de memória e swap do processo; VM de 8 GiB com o PostgreSQL | 0,0013; 0,7; 6,6; 5,9; 8 | seção 12, tabela "Memória" (6,6 − 5,9 = 0,7). A mesma seção, em "Leitura", arredonda para 0,8 GiB; o texto usa o que a tabela dá |
| Sem *rescore*, p95 de 213 ms | 213 | tabela |
| Processo do Qdrant com 5,9 GiB entre memória e swap; menor memória disponível na reconstrução dos segmentos, 1,98 GiB com 1,5 bit e 1,84 GiB com 2 bits; disco de 54,4 para 57,1 GiB | 5,9; 1,98; 1,84; 54,4; 57,1 | `docs/pesquisas/armazenamento-da-colecao-nacional.md`, seção 12, "Memória" |
| Verificação final, mesma configuração da terceira linha da tabela (0,9957 e 0,9978): Recall\@10 0,9965 e Recall\@20 0,9970; o valor mudou depois da reconstrução dos segmentos, sem causa estabelecida; 33 inéditas após cerca de 2,5 h: mediana 71 ms, p95 245 ms; 5 primeiras 184 ms | 0,9965; 0,9970; 0,9957; 0,9978; 71; 245; 184 | seção 12, depois da tabela; a observação sem causa é leitura da revisão de 22/12 |
| Caminho da tela: 40 candidatos para 20; mediana 74 ms, p90 130 ms em 20 inéditas; busca completa cerca de 140 ms | 74; 130; 140 | seção 12, "Limites" |

## Citações usadas

| Chave | Onde | Motivo |
|---|---|---|
| `wang2024multilingual` | modelo E5 | já citada em `04-desenvolvimento`, sem VERIFICAR |
| `yu2024arctic` | modelo Arctic | já citada em `04-desenvolvimento`, sem VERIFICAR |
| `robertson2009bm25` | BM25 Okapi | já citada em `03-metodologia`, sem VERIFICAR |

Não foi citada `artstein2008intercoder` (comentário `VERIFICAR` sobre o mês na entrada),
embora a concordância dependa dela. O texto remete à subseção da avaliação, que a cita.
Nenhuma entrada foi acrescentada ao `refs.bib`.

## Pontos abertos

- \pendente no texto: citar o EmbeddingGemma-300m e o Serafim-100m-IR depois de ler a
  fonte de cada um por inteiro. Não há entrada em `refs.bib`.
- \pendente no texto: examinar os 4 pares do gabarito que o autor julgou "não"
  (V-r1 deixa para junto da concordância).
- \pendente no texto, na citação do EmbeddingGemma e do Serafim: a descrição do Serafim
  como codificador de sentenças da variante IR espera a mesma leitura da fonte.
- Não há G(σ) nem R2 na partição de medição.

## Backlinks

- [[../validações/2026-12-14-r1-julgado]]
- [[../validações/2026-12-05-rodada-de-ajuste-da-bateria]]
- [[../validações/2026-12-04-auditoria-de-falsos-negativos-c23]]
- [[../validações/2026-12-15-busca-por-palavra-simulada]]
- [[../decisões/2026-12-15-armazenamento-da-colecao-nacional]]
