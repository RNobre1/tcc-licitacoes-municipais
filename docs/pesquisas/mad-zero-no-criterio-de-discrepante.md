---
tipo: pesquisa
titulo: "MAD igual a zero no critério de preço discrepante: o que fazer quando metade ou mais dos preços são iguais (C37a, D13)"
status: aberta — recomendação para o autor decidir; muda um parâmetro da D13
criado: 2026-12-21
autor: Rafael Nobre de Souza
relacionado:
  - TCC/decisões/2026-12-16-criterio-de-preco-discrepante.md
  - docs/pesquisas/criterio-de-preco-discrepante.md
tags: [pesquisa, pesquisa-de-preços, d13, c37a, rf24, rf25, rn10, mad, estatística-robusta]
---

# MAD igual a zero no critério de preço discrepante

> **Como ler.** \[n] é o que a fonte diz; \[Inf.] é inferência minha; \[Calc.] é conta minha sobre os exemplos, feita fora do repositório com o script descrito na seção 6. O quanto de cada fonte foi lido está na seção 9. Esta nota pesquisa e recomenda; não decide.

## 1. Contexto

A D13 fixou o critério de preço discrepante da pesquisa de preços (RF24, RF25, RN10). Sobre x = ln(preço), com m = mediana(x):

- MAD = 1,4826 × mediana(|x − m|) (Leys et al., 2013);
- distância = |x − m| / MAD;
- limiar 3, numa passada só;
- com n ≥ 5 o preço acima do limiar é descartado automaticamente; com n = 3 ou 4, só sinalizado.

Na pesquisa de preços de licitação, n fica entre 3 e 10 e preço repetido é comum: a mesma ata de registro de preços aparece em vários órgãos, o mesmo fornecedor cota o mesmo valor. **Quando mais da metade dos preços é igual, a mediana dos desvios é zero e o MAD é zero.** A distância de qualquer preço diferente da mediana vira infinita, e a regra descarta todos eles, por menor que seja a diferença. Com n = 5 basta que três preços sejam iguais.

## 2. Pergunta

O que fazer quando o MAD é zero? Alternativas pedidas, sem se limitar a elas:

- (a) sem descarte automático nesse caso: só sinalizar, ou nada;
- (b) recorrer ao desvio absoluto médio, com a constante 1,253314;
- (c) piso mínimo para o MAD, por exemplo relativo à mediana;
- (d) estimadores robustos alternativos, Sn e Qn (Rousseeuw e Croux, 1993).

Para cada uma: o que a literatura diz, prós, contras, custo e o efeito nos exemplos [10, 10, 10, 12, 15] e [10, 10, 10, 10, 30].

## 3. Veredito

- **O problema é conhecido e documentado em dado real.** Em medições piezométricas com muitos valores repetidos, o MAD dá zero e todo valor diferente da mediana sai marcado. É o defeito que fez o autor declarar os testes de Hampel e de Iglewicz e Hoaglin "rígidos demais" para esse tipo de dado (Lach, 2018; Lach, 2021, lidos inteiros) \[2]\[3].
- **(d) Sn e Qn não resolvem.** Com três de cinco preços iguais, os dois também dão zero nos dois exemplos \[Calc.]. Eles têm ponto de ruptura de 50%, como o MAD \[5]\[6], e implodem na mesma situação.
- **(b) O desvio médio resolve o primeiro exemplo e falha no caso típico da ata.** Com n − 1 preços iguais e um diferente, a distância desse preço vale n / 1,253314, qualquer que seja a diferença: 3,99 com n = 5. Por isso [10, 10, 10, 10, 10,5] descarta o 10,5 \[Calc.]. A atribuição da troca por 1,253314 a Iglewicz e Hoaglin (1993) não foi conferida (seção 7).
- **(c) Um piso no MAD é a única alternativa que tem precedente direto.** O método de Hidiroglou e Berthelot (1986), padrão em estatística oficial para variação de preços e de valores entre períodos, põe uma constante no denominador justamente para os casos em que os valores se concentram na mediana e o quartil coincide com ela (D'Orazio, 2025, lido inteiro) \[4]. Variante de Hidiroglou e Emond (2018), citada por D'Orazio: alargar os quantis quando mais de 1/4 das unidades têm o mesmo valor, porque senão o método marca observações demais \[4].
- **Recomendação:** trocar o denominador por max(MAD, piso). O piso vale ln(1,25) / 3 ≈ 0,0744, aplicado sempre, e não só quando o MAD é zero. Com limiar 3, nenhum preço entre 80% e 125% da mediana é descartado. A faixa casa com o teto de 125% da 4ª edição do manual do STJ, já citado na D13. Nos exemplos: [10, 10, 10, 12, 15] descarta o 15 e mantém o 12; [10, 10, 10, 10, 30] descarta o 30; [10, 10, 10, 10, 10,5] não descarta nada \[Calc.]. Detalhe e o que mudaria a recomendação na seção 8.

## 4. O que a literatura lida diz

**Sobre o MAD zero em dados com empates.**

- **Lach (2018), *E3S Web of Conferences* 45, 00045, DOI 10.1051/e3sconf/20184500045 \[lido inteiro].** Sete testes de discrepantes em 2.783 medições piezométricas de uma barragem. O de Hampel, baseado na mediana dos desvios absolutos, marcou 106 valores (3,81%), o maior número entre os testes. O autor explica: com muitos valores iguais, os desvios da mediana são zero, a mediana dos desvios também é zero, e qualquer valor com desvio maior que zero é tratado como discrepante \[2].
- **Lach (2021), *Geomatics and Environmental Engineering* 16(1), DOI 10.7494/geom.2022.16.1.95 \[lido inteiro].** Repete a análise em outra barragem, com 7.220 medições. Hampel marcou 237 valores (3,28%), Iglewicz e Hoaglin 175 (2,42%), Grubbs 83 e Rosner 78. Conclusão do autor: Hampel e Iglewicz e Hoaglin "não são adequados" quando há muitos valores iguais ou próximos, por serem "rígidos demais". O teste de Rosner, baseado em média e desvio-padrão, não tem o problema, mas exige n ≥ 25 \[3]. Também recomenda explicar o valor marcado antes de excluí-lo e mantê-lo como "extremo mas válido" quando não houver explicação \[3].

**Sobre piso e alargamento em estatística oficial.**

- **D'Orazio (2025), arXiv, DOI 10.48550/arxiv.2507.21203 \[lido inteiro; preprint, sem revisão por pares].** Descreve o método de Hidiroglou e Berthelot (1986): os limites usam a distância entre a mediana e os quartis dos escores, com uma constante A, "pequena e positiva (sugerido A = 0,05)", introduzida "para superar os casos" em que mediana e quartil coincidem, "o que pode ocorrer quando as razões estão concentradas demais em torno da mediana". Para o caso em que mais de 1/4 das unidades têm o mesmo valor, cita Hidiroglou e Emond (2018), que trocam os quartis pelos percentis 10 e 90, porque o método padrão "detectaria observações demais". D'Orazio aplica essa troca num conjunto real de salários com alta concentração na mediana \[4]. O artigo é sobre painel com centenas de unidades, e não sobre n de 3 a 10.
- **Sartore et al. (2024), *Journal of Data Science*, DOI 10.6339/24-JDS1136 \[lido inteiro].** No serviço de estatística agrícola dos Estados Unidos, os métodos baseados em quantis, inclusive Hidiroglou e Berthelot, falham quando a variação é concentrada e "o IQR é frequentemente zero". Os autores trocam a medida de escala: usam o erro absoluto médio (desvio médio) em escala logarítmica e, com muitos zeros, uma variante calculada só sobre os desvios não nulos \[7]. É o argumento a favor de (b), em dado de levantamento grande e com histórico, e não em amostra de 5.

**Sobre Sn e Qn.**

- **Rousseeuw e Croux (1993), *Journal of the American Statistical Association* 88(424), DOI 10.1080/01621459.1993.10476408 \[só resumo; pago, bloqueado no Consensus].** Propõem Sn e Qn como alternativas ao MAD, com ruptura de 50% e eficiência gaussiana de 58% e 82%, contra 37% do MAD. O resumo não fala de empates \[5].
- **Akinshin (2022), arXiv, DOI 10.48550/arxiv.2209.12268 \[lido inteiro; preprint].** Dá os fatores de correção de Sn e Qn para amostra pequena. Com n pequeno a eficiência cai muito: em n = 3 os três estimadores têm 40%; em n = 7, Sn e Qn têm cerca de 47% e 51%. Aponta também um erro de digitação difundido na constante de Qn (2,2219 em vez de 2,2191) \[6]. Não trata de empates. A falha de Sn e Qn com empates é conta minha \[Calc.], e decorre da definição: Qn é um quantil das distâncias entre pares, e com três valores iguais em cinco as três menores distâncias são zero.
- **Rousseeuw e Hubert (2018), *WIREs Data Mining and Knowledge Discovery*, DOI 10.1002/widm.1236 \[só trechos; o Consensus devolveu passagens, não o texto inteiro].** Apresentam MAD e Qn como as medidas de escala robustas usuais, ambas com ruptura de 50%, e o IQR com 25% \[8]. Não tratam do zero.
- **Leys et al. (2019), *International Review of Social Psychology*, DOI 10.5334/irsp.289 \[só trechos].** Reafirmam o MAD para discrepante univariado e dizem que a detecção se aplica uma vez só, sem reaplicar no conjunto já limpo \[9]. A D13 já segue isso, com uma passada.

**Lacuna.** Nenhuma fonte lida trata do MAD zero em amostra de 3 a 10 preços, nem em pesquisa de preços de licitação. O precedente mais próximo é o piso de Hidiroglou e Berthelot, que vem de estatística oficial de preços e valores, com amostras grandes.

## 5. Alternativas

Notação: x = ln(preço), m = mediana(x), s = medida de escala; um preço é discrepante se |x − m| / s > 3.

**(a) Sem descarte automático quando o MAD é zero; só sinalizar.**

- Prós: não descarta nada por um artefato de cálculo. A mediana, que a D13 manda considerar, não é afetada pelo valor extremo. Cumpre o art. 6º, § 3º, da IN 65 se a memória de cálculo disser "critério não aplicável: mais da metade dos preços é igual". Lach (2021) recomenda manter o valor marcado como "extremo mas válido" quando não houver explicação \[3].
- Contras: [10, 10, 10, 10, 30] fica com o 30 na média, que vai de 10 para 14 (+40%), a menos que a servidora o descarte à mão. A regra fica descontínua: [10, 10, 10, 10, 30] não descarta, mas [10, 10, 10, 10,01, 30] descarta, porque o MAD sai de zero. E não resolve o MAD quase zero, como em [10, 10, 10, 10,1, 10,2, 12], que descarta o 12 com distância 24 \[Calc.].
- Custo: baixo no código; transfere a decisão para a servidora, com justificativa escrita.

**(b) Desvio absoluto médio em torno da mediana × 1,253314 quando o MAD é zero.**

- O 1,253314 é √(π/2): torna o desvio médio consistente com o desvio-padrão na normal \[Inf., conta]. Sartore et al. (2024) usam o desvio médio como escala quando o IQR é zero \[7].
- Prós: nunca é zero se houver algum preço diferente; acompanha o tamanho da diferença.
- Contras: **com n − 1 preços iguais e um diferente, a distância é sempre n / 1,253314.** Vale 3,19 com n = 4 e 3,99 com n = 5, acima do limiar 3, qualquer que seja a diferença. É exatamente o caso da ata repetida \[Calc.]. O desvio médio tem ruptura 0: um preço muito grande infla a escala. E a regra passa a ter duas fórmulas, o que complica a memória de cálculo.
- Custo: baixo no código; alto em explicação.

**(c) Piso para a escala: s = max(MAD, piso).**

- Precedente: a constante A de Hidiroglou e Berthelot, criada para a mesma degeneração \[4]. Na escala logarítmica, um piso fixo equivale a uma faixa relativa à mediana, que é o que a pergunta propôs.
- Escolha do piso: ln(1,25) / 3 ≈ 0,0744. Com limiar 3, nenhum preço entre 0,80 e 1,25 vezes a mediana pode ser descartado. O 1,25 é o teto de "excessivamente elevado" da 4ª edição do manual do STJ, já lido para a D13. Em escala logarítmica o simétrico de 1,25 é 0,80, e não os 0,75 do manual \[Inf.].
- Aplicar sempre, e não só quando o MAD é zero, como faz Hidiroglou e Berthelot. Isso tira a descontinuidade e cobre o MAD quase zero \[Inf.].
- Prós: uma fórmula só, contínua; explica-se num parágrafo ("diferença menor que 25% da mediana nunca é descartada"); com dispersão normal do item o piso não age. Na simulação da D13, σ = 0,15 já dá MAD esperado de cerca de 0,15, o dobro do piso \[Inf.].
- Contras: o valor do piso é escolha, e não dado da literatura, como o próprio limiar 3. Itens de preço muito estável perdem um pouco de sensibilidade: um preço 20% acima de quatro iguais não é descartado.
- Custo: baixo (uma linha e testes de caso-limite).

**(d) Sn ou Qn no lugar do MAD.**

- Prós: mais eficientes que o MAD em dado sem empate \[5]\[6].
- Contras: **dão zero nos dois exemplos** \[Calc.], porque também têm ruptura de 50%. Em amostra pequena a vantagem de eficiência quase some (40% em n = 3) \[6]. Mudam a D13 sem resolver o problema.
- Custo: médio (constantes de correção por n, conferência da constante de Qn \[6]). **Não recomendada.**

**(e) Outras, sem precedente para n pequeno.** O alargamento de Hidiroglou e Emond, que troca quartis por percentis 10 e 90, não tem sentido com 5 preços. Testes clássicos como o de Rosner exigem n ≥ 25 \[3].

## 6. Efeito nos exemplos \[Calc.]

Script em Python, fora do repositório, em escala logarítmica, sem fatores de correção de amostra finita. "Descarta" quer dizer distância maior que 3. Com n = 4 a D13 só sinaliza.

| Preços | MAD (D13) | (a) | (b) desvio médio | (c) max(MAD; 0,0744) | (d) Sn / Qn |
|---|---|---|---|---|---|
| 10, 10, 10, 12, 15 | 12 e 15 (∞) | nenhum; sinaliza | nenhum (1,24; 2,75) | **15** (5,45); 12 fica (2,45) | 12 e 15 (∞) |
| 10, 10, 10, 10, 30 | 30 (∞) | nenhum; sinaliza | 30 (3,99) | **30** (14,8) | 30 (∞) |
| 10, 10, 10, 10, 10,5 | 10,5 (∞) | nenhum; sinaliza | **10,5 (3,99)** | nenhum (0,66) | 10,5 (∞) |
| 10, 10, 10, 12, 12 | os dois 12 (∞) | nenhum; sinaliza | nenhum (1,99) | nenhum (2,45) | os dois 12 (∞) |
| 10, 10, 10, 10,1, 10,2, 12 (MAD ≈ 0,0074, quase zero) | 12 (24,0) | 12 (o MAD não é zero) | 12 (4,0) | nenhum (2,38) | 12 (14,9 / 8,0) |
| 10, 10,2, 10,4, 10,6, 30 (sem empate) | 30 (36,8) | 30 | 30 (3,72) | 30 (14,2) | 30 |
| 10, 10, 10, 15 (n = 4, só sinaliza) | sinaliza 15 | sinaliza 15 | sinaliza 15 (3,19) | sinaliza 15 (5,45) | sinaliza 15 |

Leitura:

- Só (c) separa os três casos que importam: descarta o 30, que é três vezes o preço da ata, e o 15, que é 50% acima; mantém o 10,5 e o 12, que são 5% e 20% acima.
- O 15 de [10, 10, 10, 12, 15] também sairia pela regra do STJ, que a D13 deixou como alternativa: 15 / média dos demais (10,5) = 1,43 > 1,25. O piso aproxima o comportamento do MAD do critério que a controladoria reconhece, só nos itens de preço concentrado \[Inf.].
- No caso sem empate o piso não muda o resultado da D13.

## 7. O que não foi conferido

- **A troca pelo desvio médio com 1,253314 como regra de Iglewicz e Hoaglin (1993).** O livro *How to Detect and Handle Outliers* (ASQC Quality Press) não está no Consensus. A entrada que aparece é uma resenha na *Technometrics*, DOI 10.1080/00401706.1994.10485810, sem texto. As fontes lidas citam o livro só pelo escore z modificado com limiar 3,5 \[2]\[3]. Duas buscas web complementares, declaradas, não acharam a origem da troca; acharam só implementações de software, uma delas trocando MAD zero por um épsilon. Fica `VERIFICAR`. Para citar, é preciso o livro, pela biblioteca ou pela CAPES.
- **Hidiroglou e Berthelot (1986), *Survey Methodology*, e Hidiroglou e Emond (2018)** foram lidos só como descritos por D'Orazio (2025). O artigo original de 1986 é da Statistics Canada e deve ter acesso aberto \[Inf.]; não foi buscado nesta rodada. Metadados `VERIFICAR`.
- **Frequência real do MAD zero.** Não medi quantas pesquisas de preços do banco nacional têm mais da metade dos preços iguais. É pergunta empírica, que se responde com uma consulta no banco do Mac, sem dado novo.

## 8. Recomendação e o que a mudaria

**Recomendação: (c), escala = max(MAD; ln(1,25)/3), sempre.** O resto da D13 não muda: logaritmo, limiar 3, uma passada, descarte com n ≥ 5 e só sinalização com 3 ou 4.

1. É a única alternativa que resolve os dois exemplos e o caso da ata sem criar outro defeito: (b) descarta o preço único diferente por menor que seja, e (d) não resolve.
2. Tem precedente na prática de estatística oficial para a mesma degeneração, a constante A de Hidiroglou e Berthelot \[4], e não é invenção ad hoc.
3. O número do piso tem âncora num documento que a D13 já usa, os 125% do STJ, e cabe numa frase da memória de cálculo: "diferença de até 25% para cima ou 20% para baixo da mediana nunca é descartada".
4. A memória de cálculo registra, além do que a D13 já pede, se o piso foi usado (MAD < piso). Assim quem confere vê que a escala veio da regra, e não da dispersão do item.

**Por que não (a):** era a segunda opção, e continua defensável. Tem dois defeitos que (c) não tem. É descontínua: um centavo de diferença liga ou desliga o descarte. E não cobre o MAD quase zero. Também deixa o 30 de [10, 10, 10, 10, 30] na média, a menos que a servidora aja.

**O que mudaria a recomendação:**

- **A servidora disser, em 24/12, que preço repetido de ata não deve servir de régua.** Por exemplo, porque a ata vencida puxa a mediana para baixo. Então o problema é outro: deduplicar as fontes antes do cálculo. A escolha cairia em (a) até essa decisão.
- **A medição no banco nacional mostrar que o MAD abaixo do piso é raro** (por exemplo, menos de 1% das pesquisas com n ≥ 5). Então (a) fica mais barata de explicar e quase não custa nada.
- **O autor preferir não ancorar no STJ.** O piso continua, mas o número precisa de outra justificativa, por exemplo a dispersão mínima observada no banco. Isso é medição.
- **Aparecer fonte normativa (TCU, AGU, Compras.gov.br) com regra para preços iguais:** aplicar a oficial.

**Decisão relevante.** Muda um parâmetro da D13 e uma afirmação da memória de cálculo (RF25), portanto vai ao Rafael (item 2 da regra de decisões). Não implementar antes disso.

## 9. Fontes

**Lidas inteiras:**

- Lach (2018) \[2]
- Lach (2021) \[3]
- D'Orazio (2025, preprint) \[4]
- Akinshin (2022, preprint) \[6]
- Sartore et al. (2024) \[7]

**Só trechos devolvidos pelo Consensus:** Rousseeuw e Hubert (2018) \[8]; Leys et al. (2019) \[9].

**Só resumo:** Rousseeuw e Croux (1993) \[5], que é pago.

**Lida antes, para a D13:** Leys et al. (2013) \[1].

**Não lidos, citados por terceiros:** Iglewicz e Hoaglin (1993); Hidiroglou e Berthelot (1986); Hidiroglou e Emond (2018).

**Busca web:** duas buscas complementares, declaradas na seção 7, sem resultado usável como fonte.

**Para baixar pela CAPES, se for citar:**

- Rousseeuw e Croux (1993), DOI 10.1080/01621459.1993.10476408;
- Iglewicz e Hoaglin (1993), livro, sem DOI conferido.

Hidiroglou e Berthelot (1986) deve estar aberto no site da Statistics Canada; buscar e conferir. Nada foi escrito em `refs.bib`.

## Referências

Metadados conferidos na fonte, no texto lido ou no registro do Consensus, salvo onde está marcado `VERIFICAR`.

1. LEYS, C. et al. Detecting outliers: do not use standard deviation around the mean, use absolute deviation around the median. *Journal of Experimental Social Psychology*, 2013. DOI 10.1016/j.jesp.2013.03.013.
2. LACH, S. The application of selected statistical tests in the detection and removal of outliers in water engineering data based on the example of piezometric measurements at the Dobczyce dam over the period 2012-2016. *E3S Web of Conferences*, v. 45, 00045, 2018. DOI 10.1051/e3sconf/20184500045.
3. LACH, S. Detection of outlier observations in piezometric measurements: a case study in the southern region of Poland. *Geomatics and Environmental Engineering*, v. 16, n. 1, 2022 (recebido em 2021). DOI 10.7494/geom.2022.16.1.95. Ano de publicação: `VERIFICAR` (o Consensus dá 2021-11-29; o DOI e o artigo indicam 2022).
4. D'ORAZIO, M. An empirical comparison of some outlier detection methods with longitudinal data. arXiv, 2025. DOI 10.48550/arxiv.2507.21203. Preprint.
5. ROUSSEEUW, P. J.; CROUX, C. Alternatives to the median absolute deviation. *Journal of the American Statistical Association*, 1993. DOI 10.1080/01621459.1993.10476408. Volume e páginas: `VERIFICAR`.
6. AKINSHIN, A. Finite-sample Rousseeuw-Croux scale estimators. arXiv, 2022. DOI 10.48550/arxiv.2209.12268. Preprint.
7. SARTORE, L. et al. Identifying anomalous data entries in repeated surveys. *Journal of Data Science*, 2024. DOI 10.6339/24-JDS1136.
8. ROUSSEEUW, P. J.; HUBERT, M. Anomaly detection by robust statistics. *WIREs Data Mining and Knowledge Discovery*, 2018. DOI 10.1002/widm.1236. Ano: `VERIFICAR` (o Consensus dá 2017-11-23, data online).
9. LEYS, C. et al. How to classify, detect, and manage univariate and multivariate outliers, with emphasis on pre-registration. *International Review of Social Psychology*, 2019. DOI 10.5334/irsp.289.

Versão 0.1, 21/12/2026.
