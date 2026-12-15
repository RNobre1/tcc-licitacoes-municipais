---
tipo: paper
autores: ["Harvey J. Motulsky", "Trajen Head", "Paul B. S. Clarke"]
ano: 2025
titulo: "Analyzing lognormal data: A nonmathematical practical guide"
venue: "Pharmacological Reviews, 2025"
tags: [estatistica, media-geometrica, razao, lognormal, protocolo-r3]
citacao_abnt: "MOTULSKY, Harvey J.; HEAD, Trajen; CLARKE, Paul B. S. Analyzing lognormal data: a nonmathematical practical guide. Pharmacological Reviews, 2025. DOI: 10.1016/j.pharmr.2025.100049. [VERIFICAR: volume, número e artigo na página da editora]"
arquivo_local: ""
verificado: false
---

# Analyzing lognormal data: A nonmathematical practical guide

> **`verificado: false`.** Texto integral lido nesta data (116.104 caracteres, três blocos). Autores e título conferem com o cabeçalho; ano e DOI vêm do registro do Consensus (publicado em 25/02/2025). **Falta conferir na página da editora** (Elsevier/Pharmacological Reviews): volume, número e número do artigo. A nota `docs/pesquisas/limiar-do-r3.md` ainda diz "só trechos" para esta fonte; a leitura completa é de agora.

## Síntese
Guia sem matemática pesada para quem analisa dados lognormais, comuns em farmacologia. Argumenta que variáveis que são produto de fatores multiplicativos devem ser tratadas como lognormais pela natureza da variável, e não por teste de normalidade. Recomenda resumir pela média geométrica, descrever o efeito como razão e usar o teste t de Welch sobre os logaritmos (ou, para dados pareados, o teste t da razão pareada).

## Contribuições
- Explica por que testes de normalidade são pouco confiáveis com amostras pequenas: muitos conjuntos passam nos testes de normalidade e de lognormalidade ao mesmo tempo.
- Mostra por simulação que tratar dado lognormal como normal reduz o poder (por exemplo, 69% contra 35% em um caso com razão verdadeira 3 e n = 20 por grupo) e infla o tamanho de amostra (64 contra 41 por grupo).
- Mostra que testes de outlier que supõem normalidade acusam falsos outliers em dado lognormal (12 de 20 conjuntos simulados).

## Método
Revisão com exemplos simulados e simulações de Monte Carlo (2.000 experimentos por combinação), com código no material suplementar.

## Resultados-chave
- A média geométrica de uma amostra lognormal é, em média, uma estimativa mais exata da mediana populacional do que a mediana da própria amostra (trecho que cita Parkin, 1993, e Vogel, 2022).
- **O efeito se expressa melhor como razão de médias geométricas, com intervalo de confiança da razão obtido pelo teste t sobre os logaritmos**; o intervalo não é simétrico.
- Para comparação pareada: calcular a razão antes/depois por unidade, tirar o logaritmo e fazer um teste t de uma amostra (teste da razão pareada).
- A média geométrica é a única forma consistente de tirar a média de razões; a média aritmética das razões depende de qual condição é a referência.
- Recomenda evitar "porcentagem de aumento ou redução" e "vezes de aumento", por ambíguas (Cole e Altman citados; "fold" criticado), e dizer a razão.
- Valores abaixo do limite de detecção (censura à esquerda): substituir por limite/√2 é a recomendação citada (Verbošek, 2011).

## Limitações
- **Não trata de tempo de tarefa.** Os exemplos são farmacológicos. **O próprio texto diz que "é incomum que tempos ou durações tenham distribuição lognormal"** e aponta a distribuição gama para tempos de espera, que se parece com a lognormal (seção sobre outras distribuições). Quem usa a razão de médias geométricas para tempo precisa dizer que é uma escolha de modelo e checar o gráfico de pontos, como a nota do R3 já prevê.
- Todas as simulações são com amostras de tamanho de laboratório (n = 10 a 100), independentes ou pareadas; não tratam de reamostragem por blocos nem de dados em dois níveis (itens dentro de processos).
- É revisão narrativa, com conflito de interesse declarado (autores ligados ao software GraphPad Prism).

## Relevância para este TCC
Em `texto/tcc1/secoes/03-metodologia.tex`, o `\pendente` do critério de aceitação do R3 pede "a fonte da assimetria do tempo de tarefa e do uso da média geométrica". Esta fonte sustenta **o uso da média geométrica e da razão** (e a justificativa por ratio scale), **não a assimetria do tempo de tarefa**. Para essa metade ver `docs/pesquisas/fontes-pendentes-do-tcc1.md`. Sustenta também o cuidado de redação: dizer "razão de 0,80" e evitar "redução de 20%" como estimador, embora o enunciado do R3 possa trazer as duas, desde que a razão seja a definição.

## Citáveis
> "When assessing lognormal data, treatment effects are best expressed as ratios rather than differences. This is because a doubling, say, represents the same effect regardless of baseline." (Motulsky et al., 2025, seção "Summary"; página a conferir)

> "The GeoMean of data randomly sampled from a lognormal distribution provides the best estimate of the population median." (Motulsky et al., 2025, seção "Summary"; página a conferir)

> "But it is uncommon for times or durations to have a lognormal distribution" (Motulsky et al., 2025, seção sobre outras distribuições; página a conferir)

## Backlinks
- [[../../docs/pesquisas/fontes-pendentes-do-tcc1]]
- [[../../docs/pesquisas/limiar-do-r3]]
