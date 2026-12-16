---
tipo: paper
autores: ["William Webber", "Alistair Moffat", "Justin Zobel"]
ano: 2008
titulo: "Statistical Power in Retrieval Experimentation"
venue: "CIKM '08, Napa Valley, ACM, p. 571-580"
tags: [avaliacao, recuperacao, estatistica, poder, tamanho-de-amostra, r1]
citacao_abnt: "WEBBER, William; MOFFAT, Alistair; ZOBEL, Justin. Statistical power in retrieval experimentation. In: ACM CONFERENCE ON INFORMATION AND KNOWLEDGE MANAGEMENT (CIKM '08), 17., 2008, Napa Valley. Proceedings [...]. New York: ACM, 2008. p. 571-580. DOI: 10.1145/1458082.1458158."
arquivo_local: "TCC/papers/webber-2008-poder-estatistico.pdf"
verificado: true
---

# Statistical Power in Retrieval Experimentation

> **`verificado: true`** — entrada conferida em 01/12/2026 contra o PDF da ACM.
> Texto lido inteiro em 16/12/2026.

## Síntese
Aplica a análise de poder estatístico à avaliação de sistemas de recuperação:
quantas consultas são necessárias para detectar uma diferença de dado tamanho
entre dois sistemas. Mostra que estimar o desvio-padrão num ensaio pequeno é
incerto, que testar a significância a cada consulta acrescentada infla os
falsos positivos e que, com o mesmo esforço de julgamento, julgar pouco em
muitas consultas dá mais poder do que julgar fundo em poucas.

## Contribuições
- Aproximação normal do poder do teste t pareado unilateral (equação 2, p. 573),
  com α = 0,05 e poder de 0,8 como convenção.
- Três formas de estimar o desvio-padrão da diferença: pela coleção existente,
  por ensaio e iterativa (seção 5).
- Medida empírica do viés da estimação iterativa a favor da significância
  (seção 5.3, p. 577).

## Método
Simulação sobre as execuções e os julgamentos do TREC (tópicos 301 a 450, mais
os da trilha Robust), com subconjuntos de tópicos sorteados.

## Resultados-chave
- Usar a estimativa média do desvio-padrão dá cerca de 50% de chance de não
  atingir o poder desejado (seções 5.1 e 5.2, p. 574-576).
- Os tópicos do ensaio devem ser descartados do experimento (p. 575).
- Testar a significância depois de cada tópico acrescentado, de 50 a 150, fez
  89 de 137 pares de sistemas próximos de significativos chegarem à
  significância em pelo menos um tamanho (p. 576).
- Julgamento raso em muitos tópicos dá muito mais poder que julgamento fundo
  em poucos, com o mesmo esforço (seção 6, p. 578-579).

## Limitações
- Simulação sobre dados do TREC, com sistemas e consultas de outro domínio.
- A aproximação normal supõe diferenças por consulta com distribuição
  aproximadamente normal.

## Relevância para este TCC
Já citado em `texto/tcc1/secoes/03-metodologia.tex`, no cálculo do poder de R1
com 139 itens. A leitura inteira acrescenta três pontos, para o texto dos
resultados (T1), sem citação nova:

- o R1 saiu inconclusivo, e a fonte diz que ampliar a medição até achar
  significância é metodologia falha (p. 576 e p. 580). Isso sustenta **não**
  estender o conjunto de medição para resgatar o R1;
- o desvio-padrão estimado em 20 itens do ajuste é incerto, como o texto já
  avisa, e a fonte quantifica essa incerteza;
- a P@10 em 139 itens, julgamento raso em muitos itens, é a escolha que a seção
  6 recomenda.

## Citáveis
> "It would be a seriously flawed methodology to employ Algorithm 1 but additionally to check for significance after adding each topic, and stop when significance is found." (Webber; Moffat; Zobel, 2008, p. 576)

> "Inconclusive experiments are the bane of the scrupulous researcher, and trying one test collection after another until some meaningful outcome is achieved is not, to say the least, methodologically sound." (Webber; Moffat; Zobel, 2008, p. 580)

> "Contrary to common assumption, failure to find significance does not mean that consequential differences do not exist; one must examine the power of the test (or related measures, such as the confidence interval on the result) to draw such conclusions." (Webber; Moffat; Zobel, 2008, p. 580)

## Backlinks
- [[fuhr-2017-erros-comuns]]
- [[../decisões/2026-12-05-empate-ou-perda-no-r1-julgado]]
- [[../validações/2026-12-14-r1-julgado]]
