---
tipo: decisão
data: 2026-12-22
status: aceita
tags: [decisão-relevante, c37, d7, rf28, rn07, fuso, data-da-pesquisa]
---

# As datas da pesquisa seguem a hora legal do Pará (D7)

## Contexto

O RF28 registra o início e o fim de cada pesquisa de preços. A RN07 conta uma
janela de 12 meses a partir da data da pesquisa. As duas coisas precisam de
uma data civil, e uma data civil depende do fuso. O código lê o carimbo do
PNCP como horário de Brasília (`PNCP_TIMEZONE`), mas nada fixava o fuso das
datas que o próprio sistema registra. O RF28 esperava esta decisão.

A pesquisa está em `docs/pesquisas/fuso-da-data-da-pesquisa.md`:

- a Lei 14.133/2021, a IN 65/2021 e o Caderno de Logística não fixam fuso.
  Pedem data e hora de acesso e contam a janela da data da pesquisa;
- o Caderno define a data da pesquisa como a do encerramento e da assinatura
  do documento;
- quem assina é a servidora, em Prainha. O Pará inteiro está em UTC−3 desde
  2008 e não tem horário de verão.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. `America/Belem` | Hora legal do Pará; igual à D desde 2008 | Nome de outra cidade; diferença só de redação |
| B. `America/Sao_Paulo`, horário de Brasília | Igual ao que lê o PNCP; dá o mesmo resultado hoje | Diverge se o horário de verão voltar só no Sul e no Sudeste, como de 2008 a 2019 |
| C. UTC | Nenhuma conversão | Erra a data das 21h às 23h59 |
| D. `America/Santarem`, hora legal do Pará | Zona IANA do oeste do Pará, onde fica Prainha; não muda de data se o horário de verão voltar em parte do país | Depende do `tzdata` atualizado no Mac |

## Decisão

**Escolhida:** D, decidida pelo autor em 22/12, pela ferramenta de perguntas.

- O instante é gravado em UTC no banco.
- A data de início, a data de encerramento e a âncora da janela da RN07 saem
  da conversão desse instante para a zona do órgão. A zona fica numa constante
  única em `code/`, separada da `PNCP_TIMEZONE`, que continua lendo o portal
  em `America/Sao_Paulo`.
- No corpo do documento, a data sai assim: "Encerrada em 22/12/2026, às 15h42
  (hora legal do Pará, UTC−3)". No bloco de verificação, sai o instante em ISO
  8601 com deslocamento e o nome da zona.
- O deslocamento é calculado pela base de fusos no instante do evento. Nunca é
  escrito à mão.

## Justificativa

A data da pesquisa é a da assinatura, e a assinatura acontece sob a hora legal
do Pará. A opção D é a única que não muda de data se o horário de verão voltar
só em parte do país. A opção C já erra hoje, três horas por dia.

## Consequência

- O RF28 está destravado.
- **Continua aberto: de qual data a janela de 12 meses conta.** O Caderno
  ancora a data da pesquisa no encerramento. O levantamento de 06/09 indica
  que, na prática do município, a validade conta do início. A pergunta vai à
  servidora, na lista de perguntas, e a resposta fixa a âncora da RN07. O fuso
  não muda com a resposta.

## Critério de revisão

- O processo ou a servidora exigirem horário de Brasília no documento. Nesse
  caso a escolha passa à B, com o risco do horário de verão declarado.
- O sistema passar a servir órgão de outro fuso. Então o fuso passa a ser
  definido por órgão.
- Um decreto de horário de verão que inclua o Pará não muda a escolha, porque
  a zona acompanha. Só obriga a atualizar o `tzdata` no Mac antes da data.

## Backlinks

- [[2026-12-16-fechar-a-pesquisa-antes-do-teste-de-campo]]
- `docs/pesquisas/fuso-da-data-da-pesquisa.md`
- [[../sessões/2026-12-22]]
