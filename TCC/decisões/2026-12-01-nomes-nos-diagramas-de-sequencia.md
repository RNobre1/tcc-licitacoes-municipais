---
tipo: decisão
data: 2026-12-01
status: aceita
tags: [texto, diagramas, orientação]
---

# Os diagramas de sequência mantêm os nomes no estilo de função

## Contexto

Os dois diagramas de sequência do capítulo de desenvolvimento, o da coleta e
indexação e o da triagem, rotulam as mensagens com os nomes das funções do
sistema, como `fetch_awarded_price_on_demand`. Na reunião de 01/12, o autor
perguntou se deveria trocá-los por linguagem natural.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Nomes de função | O diagrama aponta o código que implementa cada passo, e quem lê o repositório acha a função pelo nome | O leitor sem acesso ao código depende da legenda e do comentário abaixo da figura |
| B. Linguagem natural | Leitura direta para quem não programa | O diagrama deixa de apontar o código, e o rótulo pode divergir do que o sistema faz |

## Decisão

**Escolhida:** A. A orientação respondeu: "tu pode deixar assim mesmo".

## Justificativa

O diagrama de sequência documenta a engenharia, que foi o que a reunião de
10/11 pediu. Cada figura já tem comentário abaixo explicando o fluxo em
português, de modo que o leitor sem o código não fica sem explicação.

## Consequência

Os diagramas não mudam. Diagrama novo de sequência segue o mesmo padrão: nome
de função na mensagem e explicação em português no comentário da figura.

## Critério de revisão

Se a banca ou a versão em artigo pedir leitura sem o código ao lado.

## Backlinks

- [[../sessões/2026-12-01]]
