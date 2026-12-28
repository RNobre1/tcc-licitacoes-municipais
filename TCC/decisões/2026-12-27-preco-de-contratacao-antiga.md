---
tipo: decisão
data: 2026-12-27
status: aceita
tags: [decisão-relevante, c46, rn07, teste-de-campo]
---

# O preço de contratação concluída há mais de um ano recebe um aviso, sem bloqueio (C46)

## Contexto

A IN SEGES nº 65/2021, art. 5º, II, aceita contratações similares "em execução ou
concluídas no período de 1 (um) ano anterior à data da pesquisa de preços". O
sistema filtra os candidatos pela data de publicação no PNCP. São datas
diferentes: há órgão que publica meses depois de contratar.

A medição de 23/12, nos resultados guardados, encontrou 25 preços de 692 (3,6%)
com resultado de mais de um ano, e outros 7 que completariam um ano nos 21 dias
seguintes. O segundo caso é o da pesquisa que fica aberta por semanas.

A escolha ficou pronta em branch desde 23/12 e esperava a sessão do R3, porque
muda a tela da triagem. Com a sessão marcada para 29/12 e a decisão de a
servidora já usar nela a tela definitiva, o aviso precisa entrar antes ou ficar
fora até o fim do teste de campo.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Avisar no candidato e na página do processo, sem bloquear | A servidora vê o caso, e é ela quem sabe se o contrato ainda está em execução | O sistema não impede um preço fora do prazo |
| B. Bloquear o preço | Nenhum preço antigo passa | Recusa preço válido, de contrato ainda em execução, e o PNCP não informa isso junto do resultado |
| C. Não avisar | Nenhuma mudança de tela | A servidora só descobre se abrir a contratação no portal |

## Decisão

**Escolhida:** A, pelo autor, em 27/12. O aviso entra antes da sessão do R3.

## Justificativa

A norma aceita a contratação em execução, qualquer que seja a idade. O dado que
separa os dois casos não está no retorno do PNCP que o sistema guarda, e por isso
a conferência é da servidora.

## Consequência

- O candidato mostra a data em que a contratação foi concluída, e a página do
  processo lista, por item, os preços que entram no cálculo nessa situação.
- O ano é contado até o encerramento da pesquisa ou, enquanto ela está aberta, até
  o dia de hoje. A escolha da data mora num ponto só do código e pode mudar com a
  resposta da servidora sobre qual data vale.
- **Continua aberto:** guardar a justificativa de manter um preço antigo. O sistema
  ainda não tem campo para isso.
- A orientação vê a decisão em 12/01, como apresentação.

## Critério de revisão

- A servidora dizer que a data que vale é outra, por exemplo a do início da pesquisa.
- O controle interno ou a orientação pedir que o preço antigo seja recusado.

## Backlinks

- [[2026-12-22-autenticidade-e-datas-da-pesquisa]]
- [[2026-12-27-telas-definitivas-antes-da-sessao]]
