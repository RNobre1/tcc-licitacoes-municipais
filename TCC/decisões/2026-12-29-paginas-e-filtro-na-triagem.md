---
tipo: decisão
data: 2026-12-29
status: aceita
tags: [decisão-relevante, c54, c47, rf23, rf32, triagem, r3]
---

# Páginas e filtro de preço homologado na triagem (C54)

## Contexto

A triagem mostrava só os 20 candidatos mais parecidos. Ao usar o sistema, o autor sentiu falta
de ver mais, e de esconder os preços só estimados, que não entram no cálculo. Ele pediu as duas
coisas na tarde de 29/12, antes da sessão do R3, e que entrassem na versão da sessão.

É decisão relevante porque mexe na tela de triagem, que é o que a sessão cronometra. As
ampliações anteriores do mesmo dia (C49 e C51) não mexiam nela.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Páginas de 20, até 100, e filtro desligado de início | A primeira página fica igual à avaliada no R1 e no R2; cada página cabe no tempo de consulta ao PNCP | Mudança na tela da sessão, no dia |
| B. Botão que acrescenta candidatos à mesma lista | Não troca de página | Lista longa; mais risco nas decisões sem recarregar |
| C. Depois da sessão | A sessão mede a tela já congelada | Duas versões; a servidora fica sem as opções que pediria no uso real |

## Decisão

**Escolhida:** A, pelo autor, em 29/12.

- A primeira página, sem o filtro, é a mesma busca de 20 de sempre.
- As páginas 2 a 5 vêm de uma busca só, mais larga, sem o que a primeira já mostrou.
- O filtro vem desligado. Ligado, percorre até 200 candidatos na ordem da semelhança.
  *Revisto em 31/12:* ligado num item, ele continua no seguinte do mesmo processo. Ver
  [[2026-12-31-unidade-equivalente-e-filtro-de-unidade]].
- O preço esperado ordena dentro de cada página. As páginas são formadas pela semelhança.

## O que a conferência achou antes de fechar a versão

- **Páginas que não se encaixavam.** Descrições iguais têm semelhança igual, e o índice ordena o
  empate de um jeito para cada tamanho de busca. Em 24 de 52 itens, uma página repetia ou
  escondia preço. Depois do conserto, nenhum repete, e a primeira página não mudou em nenhum.
- **A caixa do filtro não aparecia:** tinha dois pontos de lado.
- **O aviso do PNCP errava com o filtro ligado:** dizia que o candidato sem resposta estava na
  lista, com o preço estimado.

## Efeito na avaliação

- **R1 e R2 não mudam.** O R1 conta as dez primeiras posições, e o R2 reordena os vinte
  primeiros, os dois sem filtro.
- **R3.** As duas opções são livres para ela na sessão, como a escolha das palavras. O texto diz
  que entraram antes do primeiro item.
- **Registro (D33).** Cada lista mostrada guarda a posição de cada candidato, que diz a página, e
  se o filtro estava ligado. A coluna do filtro entrou no banco com o ok do autor. Lista mostrada
  antes dela fica sem esse valor.
- **Preços guardados.** Entre os 200 candidatos que o filtro percorre, faltam em mediana 90 por
  item para consultar no PNCP. Antes da sessão, `warm_screenings --every-page` guarda todos. Sem
  isso, o tempo do sistema incluiria a espera pelo portal.

## Critério de revisão

- Se no treino (C53) ela não usar nenhuma das duas, elas continuam, porque não mudam a primeira
  página.
- Se o filtro esconder com frequência um preço que ela queria, revê-se o que ele percorre.

## Links

- [[2026-12-27-telas-definitivas-antes-da-sessao]]
- [[2026-12-23-registro-da-triagem-e-pagina-do-processo]]
