---
tipo: pesquisa
titulo: "Como a servidora assina o mapa de cotação com o certificado do trabalho, por dentro do sistema"
status: botão pronto; aguarda teste com o certificado dela
criado: 2026-12-29
relacionado:
  - docs/tasks/backlog.md (D28 e D38)
  - docs/pesquisas/autenticidade-e-formato-do-documento-da-pesquisa.md
---

# Assinatura por dentro do sistema

> **Decidido em 22/12:** quem assina é a servidora, com o certificado digital do trabalho
> dela, e não com a assinatura do gov.br. Esta nota trata só do **como**. `[Inf.]` marca
> inferência minha.

## O que está confirmado na fonte

| Afirmação | Fonte |
|---|---|
| O VALIDAR verifica "apenas as assinaturas eletrônicas emitidas por certificadoras autorizadas pela ICP-Brasil ou produzidas via o portal GOV.BR" | Página de dúvidas do VALIDAR [1] |
| O Assinador Serpro assina PDF, com certificado em arquivo (A1) ou em token e cartão (A3), e exige certificado de autoridade credenciada na ICP-Brasil | Página e manual do Assinador [2, 3] |
| O Assinador tem "funcionalidades para iteração com sistemas web", com biblioteca própria | Página do Assinador [2] |
| Na integração, a página do sistema conversa com o programa instalado no computador da pessoa e recebe de volta a assinatura e o nome do certificado. A demonstração oficial assina texto, arquivo e resumo (*hash*) | Código da página de teste oficial [4] |

Consequência: o certificado e a senha **não saem do notebook dela**. O sistema manda o
documento e recebe a assinatura.

## O que o exemplo oficial de PDF acrescentou, em 29/12

O exemplo minimalista do Serpro [5] tem uma página só para PDF. O comando é
`{"command": "sign", "type": "pdf", "inputData": "<PDF em base64>"}`, e a resposta traz em
`signature` o PDF já assinado, também em base64. Não é preciso biblioteca nova no sistema.

Com um certificado de teste e um assinador independente (`pdfsig`, da Poppler), a assinatura
do mapa ficou válida e cobriu o documento inteiro, e o arquivo de dados anexado saiu idêntico.

## O que não se sabe

1. Se o certificado do trabalho é **ICP-Brasil**. Se não for, nem o VALIDAR nem o
   Assinador Serpro servem.
2. Se é A1, em arquivo, ou A3, em token ou cartão.
3. Com que programa ela assina PDF hoje, se assina.
4. Se o PDF que o Assinador Serpro devolve preserva o arquivo emitido, como o do assinador de
   teste preservou.

## Alternativas

| Alternativa | A favor | Contra |
|---|---|---|
| A. Botão no sistema, que chama o Assinador Serpro no notebook dela | Um clique; o certificado não sai do notebook; o PDF assinado já volta para o sistema | Um programa a mais instalado; precisa ser provado com o certificado dela |
| B. Ela baixa o PDF e assina no programa que já usa | Funciona hoje, com qualquer certificado | Mais passos; o arquivo assinado fica fora do sistema |
| C. Ela envia o arquivo do certificado e a senha, e o sistema assina | Nada instalado | A chave dela passaria pelo Mac do autor. **Descartada** |

## Recomendação

**A, com a B como caminho enquanto a A não estiver provada.** Antes de escrever código, um
teste de dez minutos com ela responde às quatro perguntas acima:

1. assinar o mapa de teste do jeito que ela já assina e enviar em `validar.iti.gov.br`;
2. instalar o Assinador Serpro e assinar o texto da página oficial de teste.

Se o passo 2 funcionar, o botão é viável. Se o certificado não for ICP-Brasil, a
recomendação muda: a conferência deixa de ser pelo VALIDAR, e o texto do mapa também.

## Fontes

Lidas em 29/12/2026.

1. ITI, VALIDAR, página de dúvidas: <https://validar.iti.gov.br/duvidas.html>. Trechos sobre
   os tipos de assinatura.
2. Serpro, Assinador Serpro: <https://www.assinadorserpro.estaleiro.serpro.gov.br/>. Inteira.
3. Serpro, *Manual do Usuário, Assinador Desktop*, versão 4.2.0. Trechos: instalação no
   Windows, assinatura de PDF, tipos de certificado e integração.
4. Página de teste de conexão indicada no manual:
   <https://www.frameworkdemoiselle.gov.br/v3/signer/demoNovo/>. Código lido, sem executar.
5. Serpro, *Exemplo minimalista*, página de assinatura de PDF e tutorial de integração:
   <https://www.assinadorserpro.estaleiro.serpro.gov.br/minimalista/pdf.html>. Código lido.
