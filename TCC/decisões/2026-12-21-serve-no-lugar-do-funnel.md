---
tipo: decisão
data: 2026-12-21
status: aceita
tags: [a8, hospedagem, tailscale, teste-de-campo, politica-de-dados]
---

# O sistema fica só na rede privada da Tailscale, pelo Serve

## Contexto

A A8, decidida em 15/12, expunha o sistema na internet pelo Tailscale Funnel,
com o Mac do autor como servidor. Em 16/12 ficou decidido que a servidora
entra pela rede privada da Tailscale, no notebook dela
([[2026-12-16-acesso-da-servidora-pela-tailscale]]). Com isso, o endereço
público deixou de ser necessário, e a troca do Funnel pelo Serve ficou como
proposta, porque altera uma decisão firme. O autor confirmou em 21/12.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| Serve: o sistema só aparece para as máquinas da rede privada do autor | Nenhum endereço público; menos superfície de ataque; a variante autônoma do aplicativo no macOS faz o Serve de uma porta | Só funciona em máquina que está na rede; cada computador novo precisa ser adicionado |
| Funnel: endereço público na internet, como estava decidido | Abre de qualquer aparelho dela, sem instalar nada | Endereço público, com o login do Django como única barreira; no macOS, o Funnel só existe na variante de código aberto do `tailscaled` |

## Decisão

**Escolhida:** Serve.

## Justificativa

O notebook dela já entra na rede privada, então o Funnel não acrescenta acesso
e só acrescenta exposição. Na documentação da Tailscale, lida em 21/12, as
variantes da App Store e autônoma fazem o Serve de portas, e não de arquivos
nem de pastas. O sistema roda numa porta local (`make serve`), que é o caso
suportado. O Funnel, ao contrário, só existe na variante de código aberto, o
que obrigaria a trocar a instalação recomendada.

## Consequência

- O teste de campo e a sessão do R3 usam o mesmo caminho: o notebook dela na
  rede privada, e o Mac publicando o sistema pelo Serve.
- No Mac: instalar a variante autônoma do aplicativo, entrar com a conta do
  autor, ligar os certificados HTTPS da rede e pôr o nome da máquina na rede em
  `ALLOWED_HOSTS` e `CSRF_TRUSTED_ORIGINS`.
  **Feito em 21/12.** A variante autônoma, versão 1.106.7, publica pelo Serve
  com proxy para a porta local, o que a documentação não garantia. O endereço
  responde com certificado válido só dentro da rede privada, e um login pela
  rede passou pela proteção contra falsificação de requisição sem erro. A
  checagem de implantação do Django exigiu trocar a chave secreta do `.env`,
  que era fraca. A chave do Mac na rede expira em 19/06/2027, depois do teste
  de campo; desligar a expiração fica a critério do autor.
- O endurecimento de 15/12 continua valendo inteiro: o login do Django segue
  como barreira, agora atrás da rede privada.
- A tabela de decisões firmes de `docs/projeto.md` troca o Funnel pelo Serve.
- O ensaio de um dia na rede da prefeitura continua necessário.

## Critério de revisão

- A rede da prefeitura bloquear a Tailscale no ensaio.
- A servidora precisar usar um computador que não pode receber o programa.

## Backlinks

- [[2026-12-15-hospedagem-do-teste-de-campo]]
- [[2026-12-16-acesso-da-servidora-pela-tailscale]]
- [[2026-12-15-endurecimento-e-cadastro-para-o-teste-de-campo]]
