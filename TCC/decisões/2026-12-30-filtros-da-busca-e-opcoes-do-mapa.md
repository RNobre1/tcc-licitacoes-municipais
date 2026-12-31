---
tipo: decisão
data: 2026-12-30
status: aceita
tags: [decisão-relevante, c56, c57, c47, c53, triagem, mapa-de-cotação, r3]
---

# Filtros por localidade e faixa de preço, e escolha do que entra no mapa (C56 e C57)

## Contexto

Na conversa sobre o relatório do banco de preços, a servidora mostrou que escolhe o que o documento
traz, e o banco guarda a escolha. O banco também tem vários filtros na busca. O autor pediu, para
começar, a faixa de preço e a localidade: uma região do país, o Pará inteiro ou o oeste do Pará.

Os filtros são decisão relevante porque mudam a tela que a sessão do R3 cronometra. As opções do
mapa não entram no tempo medido.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Tudo antes do treino (C53) | Ela treina, faz a sessão e janeiro com a mesma versão | O treino espera a revisão |
| B. Só os filtros antes; o mapa depois da sessão | O treino espera menos | Duas versões do mapa entre o treino e janeiro |
| C. Tudo depois de janeiro | O treino acontece logo | Ela mede sem os filtros que o banco oferece |

## Decisão

**Escolhida:** A, pelo autor.

**Filtros (C56)**

- Todos desligados quando a página abre. Sem filtro, a busca é a mesma avaliada no R1 e no R2.
  *Revisto em 31/12:* a localidade e o filtro de homologados continuam no item seguinte do mesmo
  processo. Ver [[2026-12-31-unidade-equivalente-e-filtro-de-unidade]].
- **Localidade:** o Brasil, uma das cinco regiões, um estado, ou uma parte do Pará. As partes são as
  regiões geográficas intermediárias do IBGE. O **oeste do Pará** junta as de Santarém, onde fica o
  município, e de Altamira: 28 municípios. A divisão é escolha do autor, e o rótulo diz quais são.
- **Faixa de preço:** vale para o preço mostrado, homologado ou estimado, com as duas pontas dentro.
  Como o filtro de homologados, percorre os 200 candidatos mais parecidos.
- O registro da lista mostrada (D33) guarda os três filtros. A faixa pode revelar orçamento sigiloso e
  fica só nesse registro, como o preço esperado.

**Mapa (C57)**

- Oito opções: quadro-resumo, percentual de cada item, gráfico dos itens de maior valor, especificação
  completa, fornecedor, descrição do PNCP, gráfico dos preços de cada item e cada item em página nova.
- O sistema marca de início o que a pessoa marcou no último mapa que ela emitiu, em qualquer processo.
- **Não é opção** o que o art. 3º da IN 65/2021 exige: fonte, preços, método, justificativas e memória
  do cálculo. Os dados anexados ao PDF trazem sempre tudo.
- O documento abre com o nome e o CNPJ do órgão, quando configurados, e com o valor total.

## O que do relatório do banco ficou de fora

- **Endereço e contato do fornecedor:** o PNCP não publica.
- **Gráfico da quantidade de preços por item:** o quadro-resumo já traz o número.
- **Gráfico de pizza:** virou barras, que mostram melhor itens de valor próximo.

## Medições

| Busca | Preços na janela | Mediana, no índice |
|---|---|---|
| Todo o Brasil | 16,4 milhões ou mais | 10 ms, já em memória |
| Região Norte | 733 mil | 37 ms |
| Pará | 287 mil | 42 ms |
| Oeste do Pará | 57 mil | 49 ms |

Oito consultas de itens de demonstração em cada linha. O estado já estava no índice. O município não
estava, e por isso o banco relacional separa os itens da região e passa a lista ao índice. Todas as
compras do Pará na base têm o município.

## Efeito na avaliação

- **R1 e R2** não mudam: usam a primeira lista, sem filtro.
- **R3 (C19) e janeiro (C52):** os filtros são livres para ela, como no banco de preços. O texto diz que
  entraram antes do primeiro item. O registro permite contar em quantos itens ela os usou.

## Conferência

A revisão independente comparou a busca sem filtro com a versão anterior, e a primeira página saiu
idêntica. Achou nove defeitos nos filtros e no desenho do mapa, consertados com teste. Os dois
principais:

- Com a faixa de preço ligada, um candidato que o PNCP não respondeu entrava na lista pelo preço
  estimado. Agora ele fica de fora, com um aviso, até o preço homologado ser consultado.
- No mapa, um item com muitos preços deixava uma página em branco antes dele.

## Critério de revisão

- A servidora pedir outra divisão do estado ou outro filtro depois do treino.
- A lista filtrada por preço vir curta com frequência: aí o limite de 200 candidatos sobe.

## Backlinks

- [[2026-12-29-paginas-e-filtro-na-triagem]]
- [[2026-12-29-treino-antes-da-sessao]]
- [[2026-12-29-media-saneada-e-arredondamento]]
