---
tipo: validação
data: 2026-12-05
alvo: "Bateria nacional na partição de ajuste: finalista, R1 diagnóstico e efeito da âncora de preço"
participantes: [autor]
tags: [validação, bateria, r1, r2, c24, ajuste, finalista, vetores]
status: concluída
---

# Validação: rodada de ajuste da bateria nacional

## Pergunta

Qual modelo vai à partição de medição como finalista? E o que o ajuste mostra,
antes de tocar a medição, sobre o R1 diagnóstico e sobre a âncora de preço do
R2?

## Configuração

- Versão do sistema: arnês nacional do `master` em 05/12, commit 9d76193.
- Partição: os 92 itens de ajuste, com o resumo SHA-256 da partição
  `2c2e7bd50913b30ad3ab1b4f336178e19a3c0514c2f4acdf2a6007d3606eb6ad`. A
  partição de medição não foi tocada.
- Espaço de busca: o C(q) de cada item, a janela de 12 meses até a data da
  pesquisa nas modalidades 6, 7 e 8, sobre 9.929.067 descrições distintas e
  16.407.848 itens. Os 14.629.509 itens da união dos C(q) têm vetor nos quatro
  modelos.
- Consulta: nome do item seguido da especificação (C22).
- Métodos: multilingual-E5-base, Arctic-embed-M v2.0, Serafim-100m-IR em 128
  tokens e EmbeddingGemma-300m, por busca exata, contra o BM25 com k1 = 2,0,
  b = 0,75 e épsilon = 0,25, escolhidos pela grade
  ([[../decisões/2026-12-05-ajuste-do-bm25-por-grade]]).
- R2: 20 primeiros candidatos, 200 sorteios de ruído, 10.000 reamostras,
  semente 42, com o vocabulário de unidades da D11.
- Ambiente: MacBook M4, 16 GiB. A rodada levou 10 minutos e 13 segundos, com
  3,8 GB de memória residente no pico.
- Dados: reais, em `dados-dominio/`, fora do versionamento. Esta nota traz só
  agregados.

### Vetores

Cada conjunto tem 100 blocos e 9.929.067 linhas, conferidos contra o manifesto
pelo resumo de cada bloco. A contraprova recodifica no Mac 1.000 descrições do
primeiro bloco e compara com o vetor feito no Colab.

| Modelo | Manifesto | Contraprova: cosseno mínimo | Sobreposição dos 10 primeiros |
|---|---|---|---|
| E5 | conferido | acima de 0,9999999999 | 1,0 |
| Arctic | conferido | acima de 0,9999999999 | 0,9998 em média, mínimo 0,9 |
| Serafim | conferido | acima de 0,9999999999 | 1,0 |
| Gemma | conferido | acima de 0,9999999999 | 1,0 |

O Gemma tem proveniência mista. A primeira máquina do Colab expirou no limite
de 24 horas com os blocos 0 a 54 já no Mac, e uma segunda máquina, com as
mesmas versões de biblioteca, o mesmo modelo na mesma revisão e a mesma entrada
conferida pelo resumo, fez os blocos 55 a 99. O manifesto da segunda máquina
trazia o resumo de blocos substitutos no lugar dos 55 primeiros, que foi trocado
pelo resumo dos blocos reais. O manifesto original foi guardado ao lado. Além da
contraprova do primeiro bloco, duas amostras de 200 e 160 linhas, recodificadas
no Mac, cobrem as duas máquinas: os blocos 3, 17, 29, 41 e 54, e os blocos 58,
71, 84 e 99. As duas deram cosseno mínimo de 1,000000.

## Como foi medido

O finalista é o modelo de maior Recall\@10 no ajuste, com desempate pelo
MRR\@20 ([[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]]). O R1 que
decide é a P\@10 julgada, na medição
([[../decisões/2026-12-05-r1-por-precisao-julgada]]). Os números de
Recall\@10 abaixo são diagnóstico do ajuste e não decidem nada.

## Resultado

| Método | Recall\@1 | Recall\@5 | Recall\@10 | Recall\@20 | MRR\@20 | Sucesso\@10 |
|---|---|---|---|---|---|---|
| Arctic | 0,0113 | 0,0388 | **0,0861** | 0,1162 | 0,0579 | 0,1502 |
| E5 | 0,0058 | 0,0183 | 0,0461 | 0,0719 | 0,0297 | 0,0850 |
| Gemma | 0,0058 | 0,0355 | 0,0403 | 0,0733 | 0,0382 | 0,0844 |
| BM25 | 0,0109 | 0,0217 | 0,0326 | 0,0417 | 0,0303 | 0,0543 |
| Serafim | 0,0004 | 0,0074 | 0,0203 | 0,0407 | 0,0088 | 0,0301 |

**Finalista: Arctic.** O Recall\@10 dele é quase o dobro do segundo, e o
desempate não foi preciso. A rodada de ensaio com três modelos, de 04/12, já
dava 0,0861 para o Arctic, e a entrada do Gemma não mudou a ordem.

**R1 diagnóstico no ajuste.** A diferença pareada de Recall\@10 entre o Arctic e
o BM25 é de 0,0535, com intervalo de 95% de 0,013 a 0,099. Pelo critério antigo,
o do limite inferior acima de 0,05, o resultado seria inconclusivo. O número não
decide o R1 e serve só para dimensionar o que a medição vai julgar.

**Estratos de comprimento.** Nos 82 itens curtos, o Arctic fica em 0,0845 e o
BM25 em 0,0244. Nos 10 itens longos, os dois empatam em 0,10, e o Serafim e o
Gemma ficam em zero. Com 10 itens, o estrato longo é só descritivo.

**R2 no ajuste (C24).** Com o vocabulário de unidades, 61,4% dos 20 primeiros
candidatos do finalista têm a proximidade de preço definida, contra 3,5% antes.

| σ | 0 | 0,10 | 0,25 | 0,50 | 1,00 |
|---|---|---|---|---|---|
| G(σ) | 0,0036 | 0,0038 | 0,0037 | 0,0015 | −0,0015 |

A âncora agora age, e o ganho cai quando o ruído cresce, como se espera. Mas o
efeito é pequeno: 0,0037 no nível de referência equivale a um terço de item em
92, mesmo com a âncora exata. A linha de base só-preço não põe nenhum relevante
entre os dez primeiros em nenhum nível, então nenhum item é fácil, e a condição
dos itens difíceis repete o contraste do R1. O ganho do sistema sobre o
só-preço, em σ = 0,25, é de 0,0895, com intervalo de 95% de 0,048 a 0,138.

## Observações

- A ordem dos modelos não acompanha o tamanho nem o placar público: o Gemma fica
  abaixo do E5 no Recall\@10, e acima dele no MRR\@20.
- O efeito pequeno da âncora vem, em parte, da ordenação do RF23: o preço só
  reordena dentro da faixa de comparabilidade, e as faixas usaram os limites
  provisórios do protótipo, 0,80 e 0,60 de similaridade, sem ajuste. É
  hipótese, e não medição.
- A saída fica em `dados-dominio/avaliacao/nacional/`, com o resumo SHA-256
  `abc00a76d93f5d7b68ffb555df3db05385b5e5656eb05609f7e36a7c15bd322b`, gravado na
  nota de limiares para a medição conferir.

## O que muda por causa disto

- O Arctic vai à medição, contra o BM25 nos parâmetros da grade, só com o R1.
- A C24 ganha o número que esperava: com a unidade resolvida, a âncora age, mas
  quase não muda o Recall\@10. A decisão continua com o autor.
- O R2 na medição segue suspenso pela C15 e pela C24.

## Comparação dos quatro modelos com intervalos (acrescentada em 14/12/2026)

A tabela do resultado traz só as médias. Para o texto e o artigo, os intervalos
saíram do mesmo arquivo de saída, sem rodar a bateria de novo. Foram calculados
com a função do próprio arnês, a reamostragem por percentil sobre os 92 itens,
com 10.000 reamostras e semente 42. Antes, o cálculo reproduziu exatamente o
R1 diagnóstico gravado: 0,0535, de 0,013 a 0,099.

| Método | Recall\@10 | IC 95% | Diferença para o BM25 | IC 95% da diferença | Arctic menos o método | IC 95% |
|---|---|---|---|---|---|---|
| Arctic | 0,0861 | 0,044 a 0,136 | +0,0535 | +0,013 a +0,099 | — | — |
| E5 | 0,0461 | 0,017 a 0,082 | +0,0135 | −0,022 a +0,052 | +0,0400 | +0,013 a +0,074 |
| Gemma | 0,0403 | 0,015 a 0,069 | +0,0076 | −0,034 a +0,048 | +0,0459 | +0,005 a +0,094 |
| BM25 | 0,0326 | 0,005 a 0,065 | — | — | +0,0535 | +0,013 a +0,099 |
| Serafim | 0,0203 | 0,000 a 0,049 | −0,0123 | −0,049 a +0,024 | +0,0658 | +0,018 a +0,118 |

O que a tabela mostra:

- **Só o Arctic se separa do BM25.** Nos outros três modelos, o intervalo da
  diferença contém o zero. O E5, o Gemma e o Serafim não mostraram, nesta
  partição, ganho sobre a busca por palavra.
- **O Arctic se separa dos outros três modelos.** O intervalo da diferença fica
  acima de zero contra cada um deles. Contra o Gemma, o limite inferior fica
  rente ao zero, em +0,005, e a separação não resiste à correção para
  comparações múltiplas.

Limites da leitura:

- **São várias comparações, e a tabela não as corrige.** Com a correção de
  Bonferroni para as três comparações do Arctic contra os outros modelos,
  calculada com a mesma função e a mesma semente, o intervalo contra o Gemma
  passa a conter o zero, de −0,002 a +0,105. Os intervalos contra o E5 e o
  Serafim continuam acima de zero, de +0,008 a +0,084 e de +0,008 a +0,129.
  Contando também o BM25, são quatro comparações, e o intervalo do Arctic
  contra o BM25 fica de +0,004 a +0,113.
- **O Arctic foi escolhido nestes mesmos itens.** A partição de ajuste serviu
  para escolher o finalista, e a vantagem dele aqui tende a ser otimista. A
  medição, na outra partição, rodou só o Arctic e o BM25, e o resultado que
  decide é o R1 julgado ([[2026-12-14-r1-julgado]]).
- **Os intervalos são largos.** Com 92 itens e Recall\@10 abaixo de 0,1, a
  tabela ordena os modelos com pouca precisão. Ela serve para descrever a
  escolha do finalista, e não para afirmar qual modelo é melhor em geral.

A saída fica em `dados-dominio/avaliacao/nacional/comparacao_quatro_modelos.json`,
com o resumo SHA-256
`0acb860e5e6b04310d58cd46a7bcc3203553f91c6ba996e27dad75bd6e141153`. O script
que a gerou está ao lado, em `tabela_quatro_modelos.py`. A entrada conferida é
a de resumo `abc00a76…`, o mesmo registrado acima.

## Backlinks

- [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]]
- [[../decisões/2026-12-05-ajuste-do-bm25-por-grade]]
- [[../decisões/2026-12-05-vocabulario-de-unidades]]
- [[../decisões/2026-12-05-r1-por-precisao-julgada]]
- [[2026-12-04-auditoria-de-falsos-negativos-c23]]
