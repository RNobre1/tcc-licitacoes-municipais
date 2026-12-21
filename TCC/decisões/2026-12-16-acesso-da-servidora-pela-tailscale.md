---
tipo: decisão
data: 2026-12-16
status: aceita
tags: [c35, a8, tailscale, rede, sessao-r3, teste-de-campo]
---

# Acesso da servidora: o notebook dela na rede privada da Tailscale

## Contexto

Na revisão do guia da sessão do R3, em 15/12, apareceu um conflito. O guia
supunha o notebook da servidora abrindo o sistema pela rede da casa do autor.
O servidor do endurecimento (A8), porém, só escuta no próprio Mac e só manda o
cookie de sessão por HTTPS. Pela rede local, em http, o sistema não abre. A
questão ficou registrada como C35.

A escolha muda o que o R3 mede, porque o caminho da rede entra no tempo da
condição "com o sistema".

O notebook dela tem Windows e é de uso pessoal: ela o leva ao trabalho e o usa
em casa. É o mesmo computador do teste de campo.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| Endereço público do Funnel, o mesmo do teste de campo | Não muda o código e ensaia a rede de janeiro | O endereço fica público; a documentação da Tailscale só lista o Funnel no macOS para a variante de código aberto do `tailscaled` |
| Notebook dela na rede privada da Tailscale, sem Funnel | Nenhum endereço público; o tráfego só existe entre as duas máquinas da rede | Exige instalar e configurar o programa no notebook dela |
| Ela usa o Mac do autor | Nada a instalar | Põe cada condição numa máquina diferente, e a máquina entra no tempo |

Abrir o servidor para a rede local em http ficou fora, porque reabriria o que o
endurecimento fechou.

## Decisão

**Escolhida:** o notebook dela na rede privada da Tailscale, decidido pelo
autor em 16/12. A configuração é feita por volta de 24/12, quando o autor terá
acesso ao notebook.

## Justificativa

A sessão do R3 e o teste de campo passam a usar o mesmo caminho, a partir do
mesmo computador. Nenhum endereço do sistema fica público, o que reduz a
exposição que motivou o endurecimento. O custo continua zero.

Na documentação da Tailscale, lida em 16/12:

- a chave de cada dispositivo expira em 180 dias por padrão, e a expiração
  pode ser desligada por dispositivo, na página das máquinas;
- o Serve, que publica o sistema só dentro da rede privada, exige ligar os
  certificados HTTPS da rede;
- no Windows, o programa roda na sessão do usuário, e a opção de rodar sem
  sessão aberta o mantém conectado depois de sair ou reiniciar;
- o Funnel no macOS só é suportado pela variante de código aberto do
  `tailscaled`, e não pelas da App Store nem pela autônoma.

## Consequência

- **No dia 24/12, no notebook dela:** instalar a Tailscale, entrar na rede,
  desligar a expiração da chave do dispositivo, ligar a execução sem sessão e
  criar o perfil próprio do navegador
  ([[2026-12-16-pontos-da-auditoria-e-da-triagem]]).
- **No Mac:** ligar os certificados HTTPS da rede, publicar o sistema pelo
  Serve e pôr o nome da máquina na rede em `ALLOWED_HOSTS` e
  `CSRF_TRUSTED_ORIGINS`. Conferir antes se a variante instalada no Mac faz o
  Serve com proxy de porta, porque a documentação não diz isso para as
  variantes da App Store e autônoma.
- **Antes de 24/12:** conferir na documentação como o notebook dela entra na
  rede do autor, por convite ou por chave de autenticação. O compartilhamento
  de um nó só serve se ela for dona ou administradora de outra rede.
- **Na A8, a confirmar pelo autor:** com o notebook dela na rede privada, o
  Funnel deixa de ser necessário também no teste de campo, e a decisão firme
  passa de Funnel para Serve. Fica registrada como proposta até ele confirmar,
  porque altera a tabela de decisões firmes. Confirmada pelo autor em 21/12:
  [[2026-12-21-serve-no-lugar-do-funnel]].
- O ensaio de um dia na rede da prefeitura continua necessário.

## Critério de revisão

Reabrir se a rede da prefeitura bloquear a Tailscale no ensaio, se o notebook
dela não puder receber o programa, ou se a servidora passar a usar outro
computador no trabalho.

## Backlinks

- [[2026-12-15-hospedagem-do-teste-de-campo]]
- [[2026-12-15-endurecimento-e-cadastro-para-o-teste-de-campo]]
- [[2026-12-08-protocolo-do-teste-de-tempo]]
