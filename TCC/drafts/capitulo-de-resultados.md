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
| Busca exata sobre um vetor por descrição distinta; BM25 como réplica vetorizada do BM25 Okapi | — | [[../decisões/2026-12-03-execucao-da-bateria]] |
| Réplica do BM25: diferença zero contra o `rank_bm25` em 1 milhão de itens e nas 231 consultas, 20 primeiros idênticos | 1 milhão; 231; 20 | [[../sessões/2026-12-03]], seção "O que foi conferido" (revisão do R1 nacional) |
| Espaço de busca da rodada | 16.407.848 itens; 9.929.067 descrições distintas | V-ajuste, "Configuração" |
| Cosseno mínimo da recodificação em 1.000 descrições | acima de 0,9999999999 | V-ajuste, "Vetores" |
| Sobreposição dos 10 primeiros: 1,0 (E5, Serafim, Gemma); Arctic 0,9998 em média, mínimo 0,9 | 1,0; 0,9998; 0,9 | V-ajuste, "Vetores" |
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
| O Arctic foi escolhido nos mesmos itens; vantagem tende a ser otimista; intervalos largos; medição rodou só Arctic e BM25 | — | V-ajuste, "Limites da leitura" |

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
| Em 10 dos 94 grupos empatados na fronteira, a amostra de 20 foi usada | 10; 94; 20 | [[../sessões/2026-12-05]], item 18 |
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
| Duas consultas, linha de preço como unidade, roda nos dois subconjuntos, só descritiva | — | V-busca, "Configuração"; [[../decisões/2026-12-08-busca-exata-como-linha-de-base]] com a emenda de 14/12 |
| Contraprova: diferença máxima 0,0 contra o Recall\@10 gravado | 0,0 | V-busca, "Configuração" |
| Ajuste: BM25 e quatro modelos; medição: BM25 e Arctic | — | V-busca, "Configuração" |
| Tabela do conjunto: vazios, sem preço escolhido, com algum, fração, cobertura, N, N máximo, Recall\@10 esperado | os da tabela | V-busca, Tabela 1 |
| Recall\@10 dos métodos, para comparar | 0,086; 0,046; 0,040; 0,033; 0,020; 0,064; 0,037 | V-busca, depois da Tabela 1 (e V-ajuste) |
| 68 itens sem preço no ajuste; em 66, nem a descrição do preço escolhido contém todas as palavras; nos outros 2, "Outros Entes Públicos", fora do PNCP | 68; 66; 2 | V-busca, "Observações" |
| Hipótese de que ela busque com menos palavras; sondas de janeiro | — | V-busca, "Observações" (a fonte diz "deve buscar"; o texto rebaixou a hipótese) |
| Tabela de esforço igualado, com contagens acima/abaixo/igual | os da tabela | V-busca, Tabela 2 |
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
| Segunda condição passa sem separar; terceira repete o R1 sobre todos os itens | — | [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]], "Contexto"; `docs/tasks/backlog.md`, C24 |
| Critério mantido; R2 aceito se reduz a R1 aceito, nessa escala | — | [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]], "Decisão" |
| Primeira condição do R2 é o R1 aceito | — | [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]], "R2" |
| R2 na medição não calculado, à espera dos limites de faixa (provisórios) | 0,80; 0,60 | [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]]; `docs/tasks/backlog.md`, C15 |
| G(σ) = Recall\@10 com σ menos Recall\@10 sem âncora; só relato; sistema = 20 primeiros reordenados pelo RF23 | — | [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]], "R2" |
| Antes do vocabulário de unidades 3,5% dos 20 primeiros tinham proximidade definida; depois 61,4% | 3,5%; 61,4% | V-ajuste, "R2 no ajuste"; [[../decisões/2026-12-05-vocabulario-de-unidades]] |
| G(σ): 0,0036; 0,0038; 0,0037; 0,0015; −0,0015 | os da tabela | V-ajuste, tabela de σ; [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]], "Contexto" |
| 200 sorteios, 10.000 reamostras, semente 42; σ = 0 é o limite superior | 200; 10.000; 42 | V-ajuste, "Configuração"; [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]] |
| 0,0037 equivale a um terço de item em 92 | 0,0037; 92 | V-ajuste |
| Ganho do sistema sobre o só-preço em σ = 0,25: 0,0895 [0,048; 0,138] | 0,0895 | V-ajuste |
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
| Latência do FP32 antes da quantização: 1,5 s no servidor na primeira medição; 3,2 s nas 33 da comparação | 1,5 s; 3,2 s | [[../decisões/2026-12-15-armazenamento-da-colecao-nacional]] ("Critério de revisão disparado" e tabela) |
| Mínimo de 0,99 de recall fixado antes; critério de 100 ms | 0,99; 100 ms | mesma seção 12, "Como" e "Leitura" |
| 2 bits: ganho de 0,0013, 0,8 GiB a mais, VM de 8 GiB com o PostgreSQL | 0,0013; 0,8; 8 | mesma decisão, "Por que não o de 2 bits" e "Contexto" |
| Sem *rescore*, p95 de 213 ms | 213 | tabela |
| Processo do Qdrant com 5,9 GiB entre memória e swap; mínimo de 1,98 GiB na reconstrução; disco de 54,4 para 57,1 GiB | 5,9; 1,98; 54,4; 57,1 | `docs/pesquisas/armazenamento-da-colecao-nacional.md`, seção 12, "Memória" |
| Verificação final: Recall\@10 0,9965 e Recall\@20 0,9970; 33 inéditas após cerca de 2,5 h: mediana 71 ms, p95 245 ms; 5 primeiras 184 ms | 0,9965; 0,9970; 71; 245; 184 | seção 12, depois da tabela |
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
  (V-r1 deixa para junto da concordância) e registrar a contagem dos itens com menos de
  dez preços no espaço de busca (a decisão de 05/12 manda relatar; a validação não traz).
- Não há G(σ) nem R2 na partição de medição.

## Backlinks

- [[../validações/2026-12-14-r1-julgado]]
- [[../validações/2026-12-05-rodada-de-ajuste-da-bateria]]
- [[../validações/2026-12-04-auditoria-de-falsos-negativos-c23]]
- [[../validações/2026-12-15-busca-por-palavra-simulada]]
- [[../decisões/2026-12-15-armazenamento-da-colecao-nacional]]
