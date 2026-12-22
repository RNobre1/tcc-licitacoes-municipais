---
tipo: decisão
data: 2026-12-22
status: aceita
tags: [decisão-relevante, c37, rf26, rf27, rf28, autenticidade, assinatura, datas]
---

# Autenticidade do documento e datas da pesquisa (RF27 e RF28)

## Contexto

O C37 obriga o sistema a fechar a pesquisa antes do teste de campo. A
servidora sai com o documento pronto para juntar ao processo, e quem recebe o
documento precisa conseguir conferir que ele corresponde ao registro sem
depender do Mac do autor ligado depois de janeiro. Ver
[[2026-12-16-fechar-a-pesquisa-antes-do-teste-de-campo]].

A pesquisa está em
`docs/pesquisas/autenticidade-e-formato-do-documento-da-pesquisa.md`.
Segundo ela:

- documento eletrônico é documento (MP 2.200-2/2001, art. 10);
- a Lei 14.133/2021, art. 12, permite a assinatura ICP-Brasil, mas não a exige;
- a Lei 14.063/2020 deixa a cada ente o nível mínimo de assinatura.

A pesquisa recomendou três peças: assinatura, resumo criptográfico com os dados
anexados e carimbo de tempo.

O RF28 diz que o início não muda depois de registrado e que alterar um preço
depois do encerramento move o encerramento. Não diz qual ação registra o
início, nem o que fazer com a troca de método depois do encerramento.

## Opções consideradas

| Ponto | Opções | Escolha |
|---|---|---|
| Assinatura (RF27) | gov.br avançada; certificado ICP-Brasil da servidora; nenhuma | Certificado da servidora |
| Correspondência com o registro (RF27) | Resumo SHA-256 com os dados anexados ao PDF; só o resumo; nada | Resumo com os dados anexados |
| Data (RF27) | Carimbo no OpenTimestamps; carimbo ICP-Brasil pago; só a assinatura | OpenTimestamps |
| Início (RF28) | Primeira busca no processo; primeira decisão sobre preço; cadastro do processo | Primeira busca |
| Troca de método depois do encerramento (RF28) | Move o encerramento; não move | Move |

## Decisão

Decidido pelo autor em 22/12, pela ferramenta de perguntas:

- **RF27, três peças.**
  - A servidora assina o PDF com o **certificado digital dela**, e não com a
    assinatura gov.br. O autor sabe que ela tem certificado e que é ele o
    usado.
  - O PDF leva o resumo SHA-256 da forma canônica dos dados, a versão dessa
    forma e os dados anexados.
  - O sistema carimba o resumo no OpenTimestamps e guarda a prova. O
    OpenTimestamps é biblioteca nova, e o autor autorizou a inclusão.
- **RF28, início:** a primeira busca em qualquer item do processo, isto é, a
  primeira vez que ela abre uma triagem. O cadastro dos itens fica fora.
- **RF28, encerramento:** a troca do método do valor estimado depois do
  encerramento move o encerramento, como a alteração de um preço. Alterar
  descrição, quantidade ou unidade não move, como o requisito já diz.

## Justificativa

- O certificado da servidora tem o nível mais alto da Lei 14.063, e não
  depende de ato municipal que aceite a assinatura avançada.
- O resumo com os dados anexados deixa a conferência sem o Mac. O carimbo
  prova a data sem custo e sem depender de quem emitiu. Ao OpenTimestamps vai
  só o resumo, com sal, porque um resumo publicado de documento com o
  orçamento sigiloso poderia ser atacado por tentativa de valores. O sal fica
  só no documento.
- A primeira busca é quando a pesquisa começa de fato, e é esse tempo que o
  teste de campo mede (C40).
- A troca de método muda o valor estimado. Sem mover o encerramento, o
  documento já emitido deixaria de bater com o registro.

## Consequência

- O RF28 entra no código primeiro, porque não depende do formato do
  documento. O RF26 e o RF27 vêm depois, juntos.
- Continua aberta a âncora da janela de 12 meses, entre o início e o
  encerramento (ver [[2026-12-22-fuso-da-data-da-pesquisa]]). O RF28 registra
  as duas datas e não muda a janela.
- Perguntas à servidora: se o processo é eletrônico ou em papel, e se o
  relatório do banco vai hoje ao processo com o link de cada preço.

## Critério de revisão

- O processo ser em papel. Nesse caso, o impresso não vale como assinado, e a
  conferência cai para o resumo impresso.
- A assinatura com o certificado dela já embutir carimbo de tempo. Aí o
  OpenTimestamps vira opcional.

## Backlinks

- [[2026-12-16-fechar-a-pesquisa-antes-do-teste-de-campo]]
- [[2026-12-22-fuso-da-data-da-pesquisa]]
- [[2026-12-22-media-geometrica-no-teste-de-campo]]
- `docs/pesquisas/autenticidade-e-formato-do-documento-da-pesquisa.md`
