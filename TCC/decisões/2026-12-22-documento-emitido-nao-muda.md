---
tipo: decisão
data: 2026-12-22
status: aceita
tags: [decisão-relevante, c37, d27, d28, rf26, rf27, auditoria, pdf]
---

# O documento da pesquisa congela os dados na emissão e nunca muda (D27 e D28)

## Contexto

O RF28 registra quando a pesquisa começou e quando terminou, e move o
encerramento quando um preço ou um método muda pela tela. A revisão dele, em
22/12, achou três caminhos que mudam o valor por baixo de uma pesquisa já
encerrada, sem passar pela tela:

- a coleta da base pode mudar o preço, a unidade ou o sigilo de um registro
  público, ou apagá-lo;
- a troca de unidade de um item muda quais preços entram no cálculo, e o RF28
  diz que ela não move o encerramento;
- um item incluído depois deixa a pesquisa encerrada com pendência.

Faltava dizer o que o documento da pesquisa representa: o estado de agora ou o
estado da emissão. Faltava também a biblioteca que gera o PDF do mapa.

## Opções consideradas

| Ponto | Opções | Escolha |
|---|---|---|
| O que o documento representa (D27) | O estado do banco quando alguém abre; os dados congelados na emissão; congelar já no encerramento | Congelado na emissão |
| Biblioteca do PDF (D28) | WeasyPrint; ReportLab; Chrome sem interface com a pypdf; LaTeX | WeasyPrint |

## Decisão

Decidido pelo autor em 22/12, pela ferramenta de perguntas:

- **D27.** Ao gerar o PDF, o sistema confere de novo as pendências e guarda uma
  cópia dos dados do cálculo. O documento emitido nunca muda. Se algo mudar
  depois, a emissão seguinte gera uma versão nova, com a data dela, e a
  anterior continua guardada.
- **D28.** O PDF sai pela WeasyPrint, a partir de um modelo HTML. A instalação
  no projeto está autorizada. É o segundo pacote novo do C37, depois do
  OpenTimestamps.

## Justificativa

- **Congelar na emissão** é o que torna a pesquisa reproduzível na data em que
  foi feita, que é o recorte de banco de dados deste trabalho. O documento
  assinado e o registro que o sustenta passam a ser a mesma coisa.
- **Congelar já no encerramento** guardaria cópia de pesquisa que ninguém
  emitiu, e o encerramento ainda pode andar.
- **A WeasyPrint** usa modelo HTML, como as telas do sistema, embute os dados
  anexados e emite em PDF/A-3, segundo a documentação oficial. O ReportLab
  exigiria desenhar a página em código; o Chrome prenderia o documento à versão
  do navegador do dia; o LaTeX exigiria escapar todo texto vindo do PNCP.

## Consequência

- O RF26 e o RF27 ganham uma tabela de documentos emitidos, só de inclusão.
- A tela da pesquisa avisa quando o estado de agora difere do último documento
  emitido.
- A WeasyPrint depende da Pango. No Mac ela já está instalada; no CI são três
  pacotes do `apt`.
- O carimbo do OpenTimestamps se confirma horas depois da emissão. A prova fica
  num arquivo ao lado do PDF, porque não cabe num PDF já assinado.
- Falta provar em teste que a assinatura com o certificado da servidora
  preserva o anexo. Só dá para fazer com o certificado dela.

## Critério de revisão

- O órgão exigir que o documento seja substituído, e não versionado.
- A assinatura com o certificado dela descartar o anexo do PDF. Nesse caso, os
  dados passam a acompanhar o documento num arquivo à parte.

## Backlinks

- [[2026-12-22-autenticidade-e-datas-da-pesquisa]]
- [[2026-12-16-fechar-a-pesquisa-antes-do-teste-de-campo]]
- `docs/pesquisas/autenticidade-e-formato-do-documento-da-pesquisa.md`
