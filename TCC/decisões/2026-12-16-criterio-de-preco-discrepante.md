---
tipo: decisão
data: 2026-12-16
status: aceita pelo autor; conferida com a prática da servidora em 24/12
tags: [pesquisa-de-preços, rf24, rf25, rn10, in-65]
---

# Critério para desconsiderar preço discrepante (D13)

## Contexto

O valor estimado (RF25) precisa estar pronto antes do teste de campo (C37), e
o cálculo depende de como se trata o preço fora da curva. A IN SEGES 65/2021
manda desconsiderar os valores inexequíveis, inconsistentes e excessivamente
elevados (art. 6º, *caput*). Ela exige critério "fundamentado e descrito no
processo administrativo" (art. 6º, § 3º), mas não diz qual. Também admite
menos de três preços com justificativa (art. 6º, § 5º).

A RN10, levantada com a servidora, diz que o preço discrepante "deve ser
descartado", e que, se o descarte deixar menos de três preços, o conjunto
remanescente precisa de justificativa.

A investigação está em `docs/pesquisas/criterio-de-preco-discrepante.md`.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Percentual sobre a média dos demais, 75% e 125%, como o exemplo da 4ª edição do manual do STJ (a revisão de abril de 2021 dizia 70% e 130%) | Texto oficial, ainda que "meramente exemplificativo"; o que a controladoria deve reconhecer; mantém a RN10 | Faixa fixa, que não acompanha a dispersão do item; na simulação sintética, feita com 70% e 130%, descarta cerca de 30% dos preços legítimos quando a dispersão é alta e baixa o teto; a faixa de 75% a 125% é mais estreita |
| B. Desvio absoluto mediano (MAD) com limiar 3 sobre o logaritmo do preço, com cinco preços ou mais; com três ou quatro, só sinaliza | Robusto ao próprio discrepante; acompanha a dispersão do item; cabe num parágrafo descritivo, como pede o § 3º; trata os dois sentidos por igual | Menos familiar para quem confere; muda a RN10; o limiar é escolha, e não dado da literatura |
| C. Média mais ou menos um desvio-padrão | Simples | Na simulação, descarta cerca de 31% dos preços legítimos em qualquer dispersão |
| D. Esperar a prática da servidora | Replica o que ela já faz | Atrasa o RF25, que tem prazo no teste de campo |

## Decisão

**Escolhida:** B.

- **Com cinco preços ou mais,** o preço é desconsiderado automaticamente
  quando o logaritmo dele fica a mais de 3 MAD da mediana dos logaritmos.
- **Com três ou quatro preços,** o sistema só sinaliza o candidato a
  discrepante. Ela descarta, se quiser, com justificativa escrita (art. 6º,
  § 5º; RN06).
- **A regra do STJ fica como alternativa selecionável,** com os números da
  4ª edição do manual, 75% e 125% da média dos demais, e o critério usado
  sai na memória de cálculo. Corrigido em 16/12, depois da leitura da 4ª
  edição: a primeira versão desta nota citava os 70% e 130% da revisão de
  abril de 2021, ainda sobre a Lei 8.666/1993.
- **A memória de cálculo registra** cada preço desconsiderado, o critério, o
  limiar e a distância ao limiar, no formato do modelo do Caderno de
  Logística: fonte, preço, caracterização e justificativa.

## Justificativa

- **O MAD é robusto ao próprio valor discrepante,** o que a média com desvio
  não é. Leys et al. (2013), lido inteiro, recomendam a mediana com MAD e pedem
  que o limiar seja justificado e relatado, com quantos e quais valores saíram.
- **O logaritmo** trata o preço pela razão, e não pela diferença, o que casa
  com a distribuição assimétrica de preço. A simulação foi feita com dados
  lognormais.
- **O limiar 3, e não 2,5,** porque o valor estimado é teto (RN05): descartar
  um preço legítimo custa mais do que deixar passar um discrepante moderado.
  Isso é inferência.
- **Com três ou quatro preços, nenhum critério que detecte alguma coisa mantém
  os três preços sempre.** Na simulação, de 24% a 100% das amostras ficaram com
  menos de três. Por isso o descarte, aí, é decisão dela, justificada.

A simulação é sintética e é inferência, e não medição em dado real. Nenhuma
fonte lida testa um critério de descarte em preços de licitação com 3 a 10
cotações.

## Consequência

- O RF24 e o RF25 seguem esta regra. A RN10 é reescrita depois da conferência
  com a servidora em 24/12: o descarte automático vale com cinco preços ou
  mais, e com três ou quatro o descarte exige justificativa.
- A escolha entre média e mediana continua sendo do usuário (RN09). A média
  saneada da RN09 passa a ser a média depois deste critério.
- O Caderno de Logística de pesquisa de preços do Compras.gov.br, versão 1.0
  de 2024, foi lido nas partes que tratam do descarte e do documento, em
  16/12. Ele deixa o critério a cargo do gestor e não fixa percentual; dá
  como exemplo a média mais ou menos um desvio-padrão de uma portaria do
  Ministério da Justiça, que é a opção C. Nada nele muda a escolha.

## Critério de revisão

> **Atingido em 29/12:** o relatório novo da servidora usa a média saneada do banco de preços. A
> decisão está aberta como C55, com a regra em `docs/pesquisas/media-saneada-no-banco-de-precos.md`.

- **A servidora, ou o banco de preços dela, já usar outro critério:** replicar
  o dela, pelo custo de explicar um critério diferente no processo.
- **O Caderno de Logística vigente, ou um acórdão do TCU, fixar critério:**
  aplicar o oficial.
- **Dado real do PNCP mostrar distribuição muito mais assimétrica que a
  lognormal:** refazer a simulação com amostras reais, como medição.

## Adendo de 22/12: a orientação viu o critério

Na reunião de 22/12, o autor apresentou o critério à orientação. Mostrou a regra
exemplificativa do manual do STJ, com as duas edições, e a regra do sistema, com
a faixa e o piso de 21/12. Ela não fez objeção.

## Backlinks

- [[2026-12-16-fechar-a-pesquisa-antes-do-teste-de-campo]]
- `docs/pesquisas/criterio-de-preco-discrepante.md`
