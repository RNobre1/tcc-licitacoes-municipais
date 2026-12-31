---
tipo: decisão
data: 2026-12-29
status: aceita
tags: [decisão-relevante, c51, c47, d38, rf03, rf27, teste-de-campo]
---

# Somar demandas, assinar por dentro do sistema e o nome Equipara (C51)

## Contexto

Na mesma manhã da sessão, com a versão já ampliada uma vez
([[2026-12-29-importacao-e-fornecedor-antes-do-campo]]), o autor testou a importação de uma
lista com três secretarias. O mesmo item entrou três vezes, uma por secretaria. O RF03, que
pede a soma, é essencial desde setembro. No mesmo teste ele pediu o botão de assinatura e
escolheu o nome do sistema.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Entram antes da sessão, com testes, navegador e revisão independente | Sessão, treino e campo na mesma versão | Mudança no dia |
| B. Entram depois da sessão, antes do campo | A sessão não corre risco | Duas versões; o treino mostraria um caminho que muda |

## Decisão

**Escolhida:** A, pelo autor, em 29/12, na mesma condição da C49.

**Somar demandas (RF03).** O sistema oferece juntar só as linhas com o mesmo nome, a mesma
especificação e a mesma unidade, de pelo menos duas secretarias. Mostra a soma e espera a
confirmação. A quantidade de cada secretaria continua no item, na tela e no mapa. Textos
diferentes continuam separados: decidir que são o mesmo item é da servidora, que edita um
deles até ficarem iguais. Se uma das linhas já tem preços escolhidos, é ela que fica. Se
duas têm, o sistema não junta.

**Assinar (RF27).** A assinatura é com o certificado digital do trabalho dela, e não com o
gov.br. Um botão pede ao Assinador Serpro, instalado no notebook, que assine o PDF. O
certificado e a senha não saem do programa. Quem assina em outro programa envia o arquivo
pela mesma tela. O sistema guarda o arquivo assinado ao lado da versão emitida, que não muda.

**Nome.** O sistema se chama **Equipara**. A descrição formal continua "Sistema de apoio à
fase preparatória". O título do TCC não muda agora.

**Por que esse nome.** Equipara vem de *equiparar*, do latim *aequiperare*, pôr no mesmo nível,
comparar, formado de *aequus* (igual, justo) e *par*
([Wiktionary](https://en.wiktionary.org/wiki/aequipero)). O mais difícil na pesquisa de preços é
decidir se o preço de outra contratação serve para o item demandado. O sistema traz os
candidatos, e a servidora decide quais se equiparam. Um ponto fraco conhecido: no direito
administrativo, "equiparação" lembra a de remunerações (Constituição, art. 37, XIII).

**Confirmado em 30/12.** O autor comparou o nome com alternativas de outras línguas, da mitologia
e da fantasia, entre elas Almotacé e Pondera, e manteve Equipara.

**Marca.** Escolhida pelo autor entre dezesseis desenhos: o "E de igual", um E em que os dois
braços de baixo formam o sinal de igual, em amarelo. Aparece no cabeçalho, na tela de
entrada, na aba do navegador e no alto da primeira página do mapa. Não foi conferida no INPI.

## Justificativa

Nada disso altera a busca, a ordem dos candidatos, a triagem ou o cálculo, que é o que a
sessão mede. Os 40 itens da sessão não têm secretaria repetida.

## O que o sistema confere na assinatura, e o que não confere

Confere que o arquivo começa pela versão emitida e que traz uma assinatura cujo resumo bate
com o conteúdo. **Não confere** quem assinou, a validade do certificado, nem o que mais foi
acrescentado ao arquivo antes da assinatura. A tela e o mapa mandam conferir em
`validar.iti.gov.br`.

## O que está provado, e o que falta

- **Provado:** com um certificado de teste e um assinador independente, a assinatura ficou
  válida, cobriu o documento inteiro, e o arquivo de dados anexado saiu idêntico. Era a
  dúvida aberta da D28.
- **Falta:** o Assinador Serpro de verdade, com o certificado dela. O protocolo usado é o da
  documentação oficial, e o teste foi com um programa que o imita.

## Critério de revisão

- Se o certificado do trabalho não for ICP-Brasil, o Assinador Serpro não serve, e a seção 4
  do mapa muda.
- Se a servidora juntar textos diferentes com frequência, o RF36, que propõe a descrição de
  consenso, sobe de prioridade.

## Adendo de 31/12: a assinatura sai de cena (C60)

A servidora disse no treino que assina só o edital, e o autor confirmou. O mapa de cotação não é assinado,
e nenhum documento que o sistema vier a gerar vai pedir assinatura. Pela entrevista de 06/09, o ETP é
assinado pelo setor de planejamento e o TR pelo ordenador de despesa, fora do sistema (RN18).

**Decidido pelo autor em 31/12:**

- O botão de assinar, o envio do arquivo assinado e a linha sobre assinatura no mapa ficam **escondidos**,
  atrás de uma configuração desligada de início. Nada é apagado, porque pode ser útil adiante.
- O texto do TCC deixa de descrever a assinatura. O teste com o certificado (D38) é cancelado.
- A IN 65/2021, art. 3º, II, pede a identificação de quem fez a pesquisa, e o mapa a traz. A conferência
  continua pelo conteúdo anexado, com o resumo SHA-256, e pela data, no carimbo do OpenTimestamps.

## Links

- `docs/pesquisas/assinatura-por-dentro-do-sistema.md`
- [[2026-12-22-autenticidade-e-datas-da-pesquisa]]
- [[2026-12-22-documento-emitido-nao-muda]]
