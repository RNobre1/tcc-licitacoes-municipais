---
tipo: pesquisa
titulo: "Critério para desconsiderar preço inexequível, inconsistente ou excessivamente elevado (D13, RN10, RN09)"
data: 2026-12-16
status: parcial — a norma e os dois manuais do STJ foram lidos na fonte; o Caderno de Logística do Compras.gov.br foi lido nas seções de método, descarte e modelo do documento, em 16/12, depois da primeira versão; a literatura estatística é de simulação com dados normais, não de preços de licitação
---

# Critério de preço discrepante

## 1. Contexto e perguntas

A IN SEGES/ME 65/2021 manda desconsiderar os valores "inexequíveis, inconsistentes e excessivamente elevados" antes de calcular média, mediana ou menor preço (art. 6º, caput), exige que os critérios sejam "fundamentados e descritos no processo" (art. 6º, § 3º) e que o documento da pesquisa traga a justificativa dessa desconsideração (art. 3º, VI). Não diz qual critério. O RF25 e a média saneada da RN09 dependem dessa escolha (D13, backlog, linha 287).

1. Que critérios a literatura e os órgãos de controle usam, e o que dizem TCU, AGU e Compras.gov.br?
2. Com 3 a 10 preços por item, qual critério se sustenta estatisticamente?
3. Que efeito cada critério tem sobre o valor estimado, que é teto (RN05)?

## 2. Veredito

> **Revisto em 16/12, depois da primeira versão.** A edição vigente do manual do STJ é a 4ª, já sobre a Lei 14.133/2021, e ela muda a regra: inexequível abaixo de 75% da média dos demais, e excessivamente elevado acima de 125%. Os 70% e 130% citados abaixo são da revisão de abril de 2021, ainda sobre a Lei 8.666/1993. A simulação da seção 6 usou 70% e 130%; a faixa de 75% a 125% é mais estreita e tende a descartar ainda mais preços legítimos [Inf., não simulado]. O Caderno de Logística também foi lido e não fixa critério. A recomendação não muda. Detalhe na seção 3.

- **Nenhuma fonte oficial lida fixa um critério obrigatório.** O STJ, em manual próprio, dá um critério exemplificativo (70% e 130% da média dos demais) e diz que a Administração pode usar outro, desde que definido no processo e baseado nos próprios preços da pesquisa [Fonte]. O TCU, na página do guia de licitações, só trata de média × mediana e do menor preço em mercado restrito; não fixa critério de descarte [Fonte, leitura parcial].
- **Com n = 3 nenhum critério automático se sustenta.** Em simulação, todos os critérios testados que detectam algo deixam menos de três preços em 24% a 100% das amostras, mesmo sem nenhum erro de cotação; o IQR não perde amostra porque não detecta nada. Com n ≥ 5 a perda some ou cai a poucos por cento [Inf., seção 6].
- **A regra do STJ (±30% da média dos demais) descarta cerca de 30% de preços legítimos quando a dispersão é alta (n ≥ 5)**, porque a faixa fixa em percentual não se ajusta à dispersão do item [Inf.]. O desvio-padrão (média ± 1 DP, usado em um modelo de tribunal regional) descarta cerca de 31% dos preços legítimos em qualquer dispersão [Inf.].
- **O desvio mediano absoluto (MAD) em torno da mediana é o critério com melhor sustentação na literatura lida** para amostra pequena (Leys et al., 2013, lido inteiro; Ergin et al., 2025, só resumo), e descarta 3% a 8% dos preços legítimos com n ≥ 5 [Inf.].
- **Recomendação: MAD com limiar 3, sobre o logaritmo do preço, só quando houver 5 ou mais preços; com 3 ou 4, sinalizar sem descartar e pedir justificativa (RN06, art. 6º, § 5º).** Detalhes e o que a derrubaria na seção 7.

## 3. O que a norma e os órgãos dizem

**IN 65/2021 [Fonte, texto lido no PDF guardado em `TCC/papers/brasil-2021-in-seges-65.pdf`].**

- Art. 3º: o documento da pesquisa traz, no mínimo, o método estatístico (V), "justificativas para a metodologia utilizada, em especial para a desconsideração de valores inconsistentes, inexequíveis ou excessivamente elevados" (VI) e a memória de cálculo (VII).
- Art. 6º, caput: média, mediana ou menor valor, "desde que o cálculo incida sobre um conjunto de três ou mais preços", "desconsiderados os valores inexequíveis, inconsistentes e os excessivamente elevados". § 1º: outros critérios ou métodos, justificados e aprovados pela autoridade competente. § 3º: critérios de desconsideração "fundamentados e descritos no processo". § 4º: análise crítica, "em especial quando houver grande variação". § 5º: menos de três preços, com justificativa. § 6º: base única no art. 5º, I, não pode passar da mediana do sistema.
- A norma não define "inexequível", "inconsistente" nem "excessivamente elevado" para bens e serviços em geral.

**STJ, *Manual de Orientação: pesquisa de preços*, edição 2021 [Fonte; lidas as perguntas XVII e XVIII e a introdução; o restante só varrido por palavras].**

- Critérios "devem ter por base os próprios preços encontrados na pesquisa", por ordenação numérica, excluindo os que mais destoam (atribuído ao entendimento do TCU).
- Inexequível: valor abaixo de 70% da média dos demais. Excessivamente elevado: valor acima de 30% da média dos demais (a tabela do manual marca 123% como válido e 206% como excessivo). Exclui-se primeiro os elevados, depois os inexequíveis, e só então se calcula. O manual diz que a regra é "meramente exemplificativa" e que a legislação "não define o limite", salvo para obras e serviços de engenharia.
- A base legal do 70% é a analogia com o art. 48, § 1º, da Lei 8.666/1993 (engenharia, proposta, não pesquisa), argumento do próprio manual; preços de atas e contratos em execução não se consideram inexequíveis. O 30% para cima é justificado por "razoável", e o manual diz que o principal problema da pesquisa é estimativa muito acima do contratado. A Lei 8.666 foi revogada; este manual é anterior à adoção plena da Lei 14.133.
- Coeficiente de variação (CV) até 25%: usar média; acima: usar mediana. A mesma passagem aparece reproduzida na página do TCU abaixo.

**TCU, página 4.3.9.3 do portal Licitações e Contratos [Fonte, lida até cerca da metade do texto extraído; a segunda metade é quadro de referências normativas].** Média e mediana são discricionárias; "valores extremamente altos ou baixos … alteram significativamente a média … pouco ou nenhum impacto sobre a mediana"; amostra de três preços "é diminuta" para objeto de mercado amplo (cita o Acórdão 2.637/2015-Plenário, não lido); menor preço em mercado restrito (Acórdãos 1.850/2020 e 1.639/2016-Plenário, só como citados pela página). **Não traz critério de descarte.**

**AGU, *Instrumento de padronização dos procedimentos de contratação*, fev. 2024 [Fonte; varrido por palavras, não lido inteiro].** O modelo pede uma tabela com cada preço desconsiderado, a caracterização (inexequível, inconsistente ou excessivamente elevado) e a justificativa, e a fundamentação do critério. Não fixa percentual.

**STJ, *Manual de Orientação: pesquisa de preços*, 4ª edição, sobre a Lei 14.133/2021 [Fonte; cópia em imagem, lida a pergunta XXV e a passagem do coeficiente de variação; o restante só varrido por palavras].** É a edição vigente, posterior à revisão de abril de 2021 (a composição do tribunal que abre o manual é de agosto de 2021). A pergunta XXV repete o raciocínio da XVII da revisão, com a base legal trocada: o art. 59, § 4º, da Lei 14.133/2021 (conferido na fonte) considera inexequível a proposta de obra ou serviço de engenharia abaixo de 75% do valor orçado. Daí o manual tira, por analogia, **inexequível abaixo de 75% da média dos demais e excessivamente elevado acima de 25% sobre ela**, com a mesma ordem (elevados primeiro) e o mesmo aviso de que a regra é exemplificativa. O critério do coeficiente de variação, 25%, não muda.

**Compras.gov.br, *Caderno de Logística: pesquisa de preços*, versão 1.0, março de 2024 [Fonte; lidas as seções de métodos, de valores inexequíveis, inconsistentes e excessivamente elevados, do uso de três preços e o modelo de documento; o restante varrido por palavras].**

- A Lei 14.133/2021 e a IN 65/2021 "deixam a critério do gestor público a definição da metodologia" de descarte; cada órgão pode regulamentar a sua. **Não fixa percentual.**
- Dá como exemplo a Portaria nº 449/2021 do Ministério da Justiça: excessivamente elevado acima da média mais um desvio-padrão, inexequível abaixo da média menos um desvio-padrão, e inconsistente o preço "incoerente em relação à quantidade e qualidade do item". É o critério de média ± 1 DP da seção 6, agora com fonte oficial.
- Recomenda ordenar a série e usar o coeficiente de variação para julgar se os dados são homogêneos; o sistema de pesquisa de preços do governo calcula desvio-padrão e coeficiente de variação sozinho. Mediana para dados heterogêneos e poucos; média para homogêneos.
- O modelo de documento da pesquisa pede, por item, uma tabela dos preços desconsiderados com fonte, preço, caracterização (inexequível, inconsistente ou excessivamente elevado) e justificativa, e outra com o método usado e a justificativa da escolha. É o formato que a memória de cálculo do RF25 deve reproduzir.
- Não trata de arredondamento.

**Outro critério, de tribunal regional (TRE-MA, modelo de mapa de preços): média ± 1 desvio-padrão** [só resumo da busca web, não lido]. Não é norma.

## 4. O que a literatura lida diz

Todas as simulações abaixo são de dados normais ou de contaminação artificial; nenhuma é de preço de licitação.

- **Leys et al. (2013), *Journal of Experimental Social Psychology*, DOI 10.1016/j.jesp.2013.03.013 [lido inteiro].** Média ± 3 DP falha em amostra pequena (exemplo com n = 8 em que o valor 1.000 não é detectado) e é arrastada pelo próprio outlier; o MAD tem ponto de ruptura de 50%, contra 25% do intervalo interquartil (IQR). Recomendam mediana ± 2,5 MAD e dizem que o limiar é "necessariamente subjetivo", por isso deve ser justificado e relatado (quantos e quais valores foram removidos). Isso casa com o art. 6º, § 3º, da IN.
- **Ergin et al. (2025), *Communications in Statistics – Simulation and Computation*, DOI 10.1080/03610918.2025.2571982 [só resumo].** Entre nove técnicas, 3MADE e Grubbs foram as melhores em amostra pequena, por erro tipo I e detecção, com dados normais.
- **Coucke et al. (2011), *Clinica Chimica Acta*, DOI 10.1016/j.cca.2011.11.030 [só resumo].** Abaixo de 10 observações as abordagens diferem muito; o método de Tukey (IQR) teve taxa alta de falsos e verdadeiros outliers; Grubbs foi o melhor no geral.
- **Pech et al. (2026), PsyArXiv, DOI 10.31234/osf.io/2r9yw_v2 [só resumo, preprint sem revisão].** Limiares fixos mais eficazes: 2 DP, 2 IQR e 3 MAD; o MAD domina em contaminação alta; propõem método combinado.
- **Popukaylo (2016), DOI 10.15222/tkea2016.4-5.42 [só resumo; sem texto no Consensus].** Dixon recomendado para n ≤ 10, em dados normais.
- **Seo (2006), tese da Universidade de Pittsburgh [só resumo].** Em distribuições assimétricas (lognormais) a proporção de valores marcados muda com a assimetria e o tamanho da amostra: método válido para dado simétrico não vale sem exame para preços.
- **Soares et al. (2024), SBBD, DOI 10.5753/sbbd_estendido.2024.244291 [só resumo].** Em dados de notas fiscais do Brasil, modelar o preço antes de aplicar detecção de discrepantes evita marcações erradas.
- **Silva et al. (2024), *Journal on Interactive Systems*, DOI 10.5753/jis.2024.3831 [só resumo].** Usa o IQR para sobrepreço em itens de licitação brasileiros, depois de padronizar descrições; avalia contra gabarito. Mostra que o IQR é usado na prática, em grupos grandes, não em n de 3 a 10.
- **Barbato et al. (2011), *Journal of Applied Statistics*, DOI 10.1080/02664763.2010.545119 [só resumo].** Observam que o método do boxplot tem limitação ligada ao tamanho da amostra e que a análise estatística precisa de opinião especialista.

**Lacuna.** Nenhuma fonte lida testa um critério de descarte sobre preços de licitação com 3 a 10 cotações. A evidência é genérica.

## 5. Alternativas

Notação: n = número de preços da pesquisa do item. Os números percentuais vêm da simulação da seção 6.

**A. Regra do STJ: 70% e 130% da média dos demais, excessivos primeiro.**
- Prós: está num manual oficial lido, a servidora provavelmente a conhece da prática dos pregões federais; é simples de explicar e de auditar; o manual dá exemplo numérico que serve de caso de teste.
- Contras: faixa fixa, sem relação com a dispersão do item; com dispersão alta (σ = 0,35) descarta cerca de 30% dos preços legítimos para n ≥ 5 e deixa menos de três preços em 76% das amostras de n = 3. A média dos demais é ela própria contaminada. O fundamento do 70% é analogia com regra de proposta de engenharia da lei revogada.
- Custo: baixo (poucas linhas).

**B. MAD em torno da mediana, limiar 2,5 ou 3, preferencialmente sobre ln(preço).**
- Prós: robusto (ponto de ruptura de 50%); a faixa acompanha a dispersão do próprio item, como o manual do STJ e o art. 6º, § 3º pedem ("próprios preços"); descarta 3% a 8% de legítimos com n ≥ 5; sobre o logaritmo trata alto e baixo de forma simétrica, adequado a preço (lognormal).
- Contras: menos conhecido pela servidora e por quem audita; precisa de explicação na memória de cálculo; com n ≤ 4 detecta pouco e descarta legítimos (n = 3: 33% das amostras ficam com menos de três); em dispersão alta detecta só 34% a 66% dos erros de fator 3 em escala logarítmica.
- Custo: baixo a médio (mediana, MAD, constante 1,4826, teste de caso-limite com MAD zero).

**C. IQR (Tukey, 1,5 × IQR).**
- Prós: conhecido, usado em literatura brasileira de sobrepreço (Silva et al., 2024, só resumo); sem suposição de normalidade.
- Contras: com n = 3 o IQR não marca nada (0% de detecção); com n pequeno o resultado depende do método de cálculo dos quartis (muda o preço marcado); ponto de ruptura de 25%; taxa alta de falsos em amostra pequena (Coucke et al., só resumo).
- Custo: baixo.

**D. Média ± 1 DP.**
- Prós: simples, aparece em modelo de tribunal.
- Contras: descarta cerca de 31% dos preços legítimos em qualquer dispersão e deixa menos de três preços em 100% das amostras de n = 3 [Inf.]; desvio e média são puxados pelo outlier (Leys et al.).
- Custo: baixo. **Não recomendada.**

**E. Sem descarte automático: sinalizar o discrepante e deixar a servidora descartar, estimando pela mediana.**
- Prós: é o que a IN 65 espera quando há "análise crítica" (§ 4); evita descartar errado; a mediana tem "pouco ou nenhum impacto" dos extremos (página do TCU).
- Contras: a RN10 do projeto diz que o discrepante "deve ser descartado" e o RF24 pede sinalização com critério; sem critério escrito o art. 6º, § 3º, fica sem cumprimento; o resultado deixa de ser reproduzível sem decisão humana registrada.
- Custo: baixo no código, alto na trilha de auditoria (cada descarte precisa de motivo registrado).

**F. Média saneada em duas etapas: critério A ou B para excluir e depois média (RN09).**
- É composição, não critério novo: a escolha entre média e mediana (CV de 25% do STJ) é decisão à parte do descarte.

## 6. Efeito sobre o valor estimado (simulação sintética) [Inf.]

Método: preços de um item gerados como exp(N(0, σ)), com o valor verdadeiro (mediana) igual a 1; 20.000 amostras por célula; sementes fixas; cada critério da seção 5 aplicado a n = 3, 4, 5, 8 e 10; "limpo" = sem erro de cotação; "contaminado" = último preço trocado por 3× (ou 1/3×) o valor. σ = 0,15 é dispersão baixa; σ = 0,35, alta. O script não fica versionado: se o autor quiser a reprodução, vira teste em `tests/` quando a decisão sair. Dados inventados, sem relação com licitação real.

Resultados principais (percentual de preços legítimos descartados; percentual de amostras com menos de três preços após o descarte):

| Critério | σ | n = 3 | n = 5 | n = 10 |
|---|---|---|---|---|
| Média ± 1 DP | 0,15 e 0,35 | 33%; 100% | 32%; 2% | 31%; 0% |
| STJ 70/130 | 0,15 | 8%; 25% | 6%; 0% | 5%; 0% |
| STJ 70/130 | 0,35 | 26%; 76% | 32%; 13% | 30%; 0% |
| ±30% da mediana | 0,35 | 27%; 67% | 31%; 15% | 34%; 0% |
| MAD 3 (linear) | 0,15 e 0,35 | 11%; 33–35% | 7–8%; 0% | 3–4%; 0% |
| MAD 3 (ln) | 0,15 e 0,35 | 11%; 33% | 7%; 0% | 3%; 0% |
| IQR 1,5 | 0,35 | 0%; 0% | 9%; 0% | 5%; 0% |

Leitura:

- **n = 3:** qualquer critério com poder de detecção também deixa menos de três preços em um terço ou mais das amostras (MAD) ou na maioria (STJ, DP). O critério que não perde amostra, o IQR, também não detecta nada. Isso decorre da regra da IN de ter 3 ou mais preços, e não de um critério em especial.
- **Detecção de erro de fator 3 (σ = 0,15), n = 5:** STJ e MAD linear 100% e 99,7%; MAD em ln 91%. Com σ = 0,35: STJ 100% (à custa de descartar 32% dos legítimos), MAD linear 76%, MAD em ln 43%. O ln é simétrico (marca 3× e 1/3× igual), o linear marca o alto e quase não marca o baixo (21% para 1/3×, σ = 0,35, n = 5); como o valor estimado é teto, descartar só o alto e não o baixo puxa o teto para baixo [Inf.].
- **Efeito no valor:** a média sem descarte fica em 1,011 (σ = 0,15) e 1,063 (σ = 0,35) vezes o valor verdadeiro, por causa da assimetria do preço; todos os critérios com descarte a aproximam de 1, e o STJ passa a ficar abaixo (0,91 a 0,98 com σ = 0,35), isto é, **tende a rebaixar o teto**, com risco de licitação deserta (preocupação que o próprio manual do STJ reconhece em outro ponto). O desvio das estimativas sobe com n pequeno (σ = 0,35, n = 3: 0,22 sem descarte, 0,29 com média ± 1 DP).
- **Limite da simulação:** preços i.i.d. lognormais em torno de um único valor. Preço real de licitação mistura marcas, embalagens e ofertas por região; o PNCP é censurado. Os números dão a ordem de grandeza e a direção, não a taxa real.

**Refeita em 23/12/2026, com o piso da escala** decidido em 21/12, `max(MAD; ln(1,25)/3)`,
porque a tabela acima é anterior a ele. Mesmo desenho: 20.000 amostras por célula, sem
erro de cotação, semente 20261223.

| n | σ | Legítimos fora da faixa, sem piso | Com piso | Amostras com menos de três preços, sem piso | Com piso |
|---|---|---|---|---|---|
| 3 | 0,15 | 10,9% | 4,9% | 32,8% | 14,7% |
| 3 | 0,35 | 10,9% | 9,5% | 32,8% | 28,4% |
| 5 | 0,15 | 7,0% | 3,9% | 0% | 0% |
| 5 | 0,35 | 7,0% | 6,5% | 0% | 0% |

O piso reduz o descarte de preço legítimo nos quatro casos. Com três preços, o descarte
automático ainda deixaria menos de três em 15% a 28% das amostras, o que mantém a regra
de só sinalizar com três ou quatro [Inf.].

## 7. Recomendação e o que a mudaria

**Recomendação (alternativa B, com E para n pequeno).**

1. Descarte automático por MAD com limiar 3, calculado sobre ln(preço), quando houver n ≥ 5 preços. O motivo: a faixa acompanha a dispersão do item, o critério é descrito num parágrafo (satisfaz o art. 6º, § 3º), os dois sentidos de erro (alto e baixo) são tratados por igual, e perde poucos preços legítimos. O limiar 3 (e não 2,5) porque o custo de descartar um preço legítimo num teto é maior do que o de deixar passar um discrepante moderado, pois a RN05 transforma o valor em limite de desclassificação [Inf.].
2. Com n = 3 ou 4: sinalizar o candidato a discrepante e exigir justificativa escrita da servidora para descartar (art. 6º, § 5º; RN06). Não descartar sozinho.
3. Registrar na memória de cálculo cada preço descartado, o critério, o limiar e a distância ao limiar (Leys et al. recomendam relatar isso; o modelo da AGU tem a tabela).
4. Média × mediana é decisão à parte; a mediana é a opção que tem apoio no TCU e no STJ quando a pesquisa é heterogênea.

**Por que não a regra do STJ como padrão:** é a única com texto oficial lido, mas é percentual fixo e rebaixa o teto. **Ela entra como alternativa selecionável**, por duas razões que o autor pode pesar: é o que controle e servidora mais provavelmente reconhecem, e o manual a autoriza expressamente.

**O que mudaria a recomendação:**
- A servidora ou o banco de preços dela já descartam por percentual da média (STJ ou outro): então vale replicar o critério dela (A), pelo custo de explicar um critério diferente.
- A leitura do Caderno de Logística vigente fixar um critério, ou o TCU tiver acórdão que o imponha: aplicar o oficial.
- Dado real do PNCP mostrar que a distribuição de preços por item é muito mais assimétrica do que a lognormal (a simulação acima deixaria de valer): refazer com amostras reais do próprio banco, o que é uma medição.
- Decisão do autor de que a RN10 deve ser lida como "sinalizar, nunca descartar sozinho" (alternativa E).

## 8. Perguntas para a servidora (24/12)

Sem dado real de licitação.

1. Quando um preço sai muito fora dos outros, o que a senhora faz hoje: tira da conta, usa a mediana, pede nova cotação? Há alguma regra de percentual que a senhora ou a controladoria usam?
2. O banco de preços que o município usa descarta ou marca preços fora da curva sozinho? Mostra o coeficiente de variação, a mediana?
3. Com 3 ou 4 preços e um deles destoando, a senhora tira o preço (ficando com menos de 3) ou mantém e justifica?
4. Já houve apontamento do controle interno ou externo sobre preço tirado ou mantido?

## 9. Fontes e pendências

**Lidas inteiras:** IN SEGES/ME 65/2021 (arts. 3º e 6º, e caput do art. 5º, conferidos na fonte); Leys et al. (2013).
**Lidas em parte:** manual de pesquisa de preços do STJ, revisão de abril de 2021 (perguntas XVII e XVIII) e 4ª edição (pergunta XXV e coeficiente de variação); Caderno de Logística de pesquisa de preços, versão 1.0 de 2024 (métodos, descarte, três preços, modelo de documento); página 4.3.9.3 do portal do TCU; instrumento de padronização da AGU, fev. 2024 (por palavras); art. 59, § 4º, da Lei 14.133/2021, conferido na fonte.
**Só resumo:** Ergin et al. (2025), Coucke et al. (2011), Pech et al. (2026, preprint), Popukaylo (2016), Seo (2006), Soares et al. (2024), Silva et al. (2024), Barbato et al. (2011).
**Não lidos:** Acórdãos do TCU citados pela página (2.637/2015, 1.850/2020, 1.639/2016); Portaria nº 449/2021 do Ministério da Justiça, só como citada pelo Caderno; modelo do TRE-MA.
**Busca web:** complementar, declarada; só os resultados oficiais acima foram usados como fonte, os secundários só como pista.

Os PDFs do Caderno e das duas versões do manual do STJ estão em `TCC/papers/` desde 16/12. Pendências do autor: baixar Ergin et al. (2025), Coucke et al. (2011), Seo (2006) e Silva et al. (2024) pela CAPES, se for citar. Nada foi escrito em `refs.bib`.
