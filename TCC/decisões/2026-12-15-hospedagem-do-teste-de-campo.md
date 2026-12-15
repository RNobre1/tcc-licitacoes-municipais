---
tipo: decisão
data: 2026-12-15
status: aceita
tags: [a8, hospedagem, tailscale, politica-de-dados, teste-de-campo]
---

# Hospedagem do teste de campo: o Mac com Tailscale Funnel

## Contexto

O teste de campo de janeiro precisa de um endereço que a servidora abra do
computador dela, só pelo navegador (A8). A sessão do R3 não depende disso,
porque roda no Mac, na casa do autor.

Na madrugada de 15/12, o autor descartou qualquer gasto mensal: a solução tem
de ser gratuita ou quase. O complemento 4 de
`docs/pesquisas/hospedagem-para-uso-remoto.md` levantou os caminhos gratuitos.
Nenhum deles sustenta um servidor de fevereiro a agosto.

Duas perguntas ficaram para o autor. A primeira era se o teste pode receber
orçamento sigiloso real (Lei 14.133/2021, art. 24). A segunda era se o Mac
pode ficar ligado durante o teste.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| Mac com Tailscale Funnel | R$ 0, sem domínio e sem DNS; o TLS termina no Mac, e o relé só vê tráfego cifrado | Em beta, sem SLA; banda limitada, sem número publicado; nenhum portão de acesso além do login do Django; o Mac fica preso ao teste |
| Mac com Cloudflare Tunnel e Access | R$ 0, com portão por código de e-mail e endereço no domínio do autor | Exige cartão no cadastro e mover o DNS do domínio; o TLS termina na Cloudflare, que abre o tráfego |
| Teste gratuito do Google Cloud | VM de 16 GiB em São Paulo, independente do Mac | Exige cartão; dura cerca de 7 semanas; depois custa cerca de R$ 1.090 por mês |

## Decisão

**Escolhida:** o Mac com Tailscale Funnel.

O autor respondeu às duas perguntas em 15/12:

- o teste **pode receber orçamento sigiloso real**;
- o Mac **fica ligado o tempo todo** durante o período do teste.

## Justificativa

Com orçamento sigiloso em jogo, o ponto que pesa mais é onde o TLS termina. No
Funnel, ele termina no próprio Mac. Pela documentação, o relé da Tailscale não
consegue decifrar o tráfego. No Cloudflare Tunnel, a Cloudflare abre o tráfego.
No Google Cloud, os dados saem do Mac para a infraestrutura de terceiro.

O Funnel também é o único caminho sem custo, sem cartão lido e sem mexer no DNS.
Ele usa o mesmo SSD em que a coleção nacional foi medida e construída.

## Consequência

- **Os dados ficam no Mac.** O banco relacional e a coleção nacional rodam no
  Mac do autor, no Brasil. O orçamento sigiloso que a servidora digitar fica
  só nesse banco: não aparece em log, não é versionado, não vai para cópia em
  nuvem e não sai do Mac em exportação de teste.
- **O login do Django é a única barreira.** Antes do ensaio, o sistema precisa
  de endurecimento:
  - `DEBUG` desligado e `ALLOWED_HOSTS` restrito ao nome completo da máquina
    na Tailscale;
  - cookies seguros e senha forte;
  - limite de tentativas de login;
  - o Qdrant e o PostgreSQL abertos só para o próprio Mac.

  Os oito pontos do endurecimento foram decididos depois, em
  [[2026-12-15-endurecimento-e-cadastro-para-o-teste-de-campo]].
- **O Mac fica ligado e sem suspensão** durante todo o teste, na tomada e na
  rede.
- **Antes do teste, um ensaio de um dia**, feito da rede da servidora. É preciso
  conferir qual variante do aplicativo da Tailscale está instalada, porque a
  documentação diz coisas diferentes sobre o macOS.
- **A orientação é informada** em 22/12. O dado sigiloso de uma prefeitura vai
  ficar guardado no computador pessoal do autor, e isso é política de dados.

## Critério de revisão

- O ensaio falhar a partir da rede da servidora, ou a banda do Funnel não dar
  conta do uso.
- A Tailscale exigir cartão ou documento que o autor não queira dar.
- O teste de campo passar de janeiro e o Mac não puder seguir ligado: aí entra
  o teste gratuito do Google Cloud, aberto só no dia da necessidade, e com outra
  conversa sobre o dado sigiloso, que então sairia do Mac.
- A orientação objetar a guardar orçamento sigiloso fora da prefeitura: o
  teste passa a usar só valores públicos ou sintéticos.

## Backlinks

- `docs/pesquisas/hospedagem-para-uso-remoto.md`, complemento 4
- [[2026-12-15-armazenamento-da-colecao-nacional]]
- [[2026-12-15-modelo-do-sistema]]
- [[2026-12-15-endurecimento-e-cadastro-para-o-teste-de-campo]]
