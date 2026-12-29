---
tipo: decisão
data: 2026-12-15
status: aceita
tags: [a8, rf42, endurecimento, login, politica-de-dados, teste-de-campo, r3]
---

# Endurecimento do sistema e cadastro dos itens para o teste de campo

## Contexto

A [[2026-12-15-hospedagem-do-teste-de-campo]] pôs o sistema na internet, pelo
Tailscale Funnel, com o login do Django como única barreira. Uma auditoria do
código, feita no mesmo dia, mostrou que o sistema ainda não podia ser exposto:

- nenhuma tela pede login, e não há rota de login;
- o servidor é o de desenvolvimento, que só serve o CSS e o HTMX com `DEBUG`
  ligado e registra cada endereço pedido;
- o preço esperado, que pode ser orçamento sigiloso, vai no endereço da página
  (GET), e por isso pode parar em log, em cache e no histórico do navegador;
- o sistema só conhece os 11 itens de demonstração escritos no código. A sessão
  do R3 e o teste de campo precisam dos itens reais da servidora.

Cada um desses pontos tinha mais de um caminho. O autor decidiu os oito em 15/12.

## Opções consideradas

| Ponto | Escolhida | Alternativas recusadas |
|---|---|---|
| Como os itens reais entram | Tela de cadastro de processo e itens, já para o R3 | Carga por comando, que era a recomendação e o caminho mais curto; carga agora e tela antes do teste de campo |
| Caminho do preço esperado | Continua no endereço (GET), com o log de acesso desligado e cabeçalhos que proíbem cache | POST sem gravar o valor, que era a recomendação; POST com o valor guardado na sessão |
| Servidor | `waitress` com `whitenoise` | `gunicorn` com `whitenoise`; o servidor de desenvolvimento |
| Funnel | Aberto o tempo todo durante o teste | Aberto só nas janelas combinadas com a servidora, que era a recomendação |
| Limite de tentativas de login | Código próprio: atraso crescente por IP, sem trancar a conta | `django-axes`, que tranca a conta por padrão |
| Criação da conta | O autor define a senha, com os comandos do próprio Django | Comando que gera uma senha aleatória de 24 caracteres, que era a recomendação |
| Duração da sessão | Expira com 4 h sem uso, não acaba ao fechar o navegador, botão Sair visível | 1 h sem uso; até o fim do dia |
| Admin e segundo fator | Admin continua sem rota; sem segundo fator | Segundo fator com `django-otp`; admin só pela rede privada |

## Decisão

**Escolhidas:** as oito da coluna "Escolhida" da tabela acima.

## Justificativa

- **Tela de cadastro.** É o mais próximo do uso real: o banco de preços que a
  servidora usa começa pelo cadastro da cotação, digitado na tela. Com ela, a
  servidora não depende do autor para começar cada cotação no teste de campo.
  O custo é o mais alto dos três antes de janeiro.
- **Preço esperado por GET.** Mantém a página como está e permite recarregar
  sem reenviar formulário. O `waitress` não grava o tráfego em arquivo, então o
  endereço não chega a log nenhum; os cabeçalhos tiram a página do cache.
- **`waitress` com `whitenoise`.** Um processo só, com uma única cópia do
  modelo na memória, e nenhum log de acesso. São dois pacotes novos, aprovados
  pelo autor.
- **Funnel aberto.** A servidora usa quando quiser, sem avisar.
- **Atraso por IP.** Com uma conta só, trancar a conta deixaria qualquer pessoa
  bloquear a servidora. O atraso crescente torna inviável adivinhar a senha sem
  dar esse poder a terceiros, e não exige pacote novo.
- **Senha do autor.** É o caminho mais simples. A senha passa pelos validadores
  de senha do Django. O tamanho mínimo, que era de 12 caracteres, passou a 8 em
  29/12, pelo autor: desde 21/12 o endereço só existe na rede privada.
- **4 h sem uso.** As decisões de aceitar ou descartar preço vivem na sessão:
  se ela expira, o trabalho em andamento se perde. Quatro horas equilibram isso
  com o risco do computador aberto.
- **Admin fora, sem segundo fator.** Nenhum pacote novo e nenhum aplicativo no
  celular da servidora.

## Consequência

- **Novo requisito: RF42**, cadastrar pela tela um processo e seus itens, com
  descrição resumida, descrição completa, quantidade e unidade de fornecimento
  do vocabulário fechado. Entra no UC01, importar demanda. A tela precisa estar
  pronta antes da sessão do R3, no início de janeiro.
- **A busca do sistema passa a compor a consulta como a avaliação compôs** (C22):
  nome do item seguido da especificação. Hoje a triagem usa só a descrição. Sem
  isso, o sistema que a servidora usa no R3 seria diferente do que o R1 mediu.
- **O preço esperado fica no histórico do navegador** do computador em que a
  servidora trabalha. Log e cache ficam fechados; o histórico, não. Se a
  orientação objetar, o caminho passa a ser o POST sem gravar o valor.
- **A URL fica exposta o período inteiro**, protegida só pelo login e pelo
  atraso por IP. Atrás do Funnel, todo pedido chega ao Django vindo do próprio
  Mac. O IP de origem vem do cabeçalho que o Funnel acrescenta, e ele só é lido
  quando o pedido chega pelo endereço local.
- **A conta pode nascer com mais poder do que precisa**, se for criada como
  superusuária. Como o admin não tem rota, esse poder não se alcança pela web.
- **O endurecimento inteiro**, com estes oito pontos, está no ticket da A8. O
  `ALLOWED_HOSTS` recebe o nome completo da máquina na Tailscale, e não o
  domínio `.ts.net` inteiro.
- **A sessão já está no banco** desde que o PostgreSQL entrou, o que fecha o
  D10 do backlog.

## Critério de revisão

- O ensaio mostrar tentativas de login de fora: o Funnel passa a abrir só nas
  janelas combinadas.
- A orientação objetar a deixar o valor sigiloso no histórico do navegador: o
  preço esperado passa a ir por POST, sem ser gravado.
- A tela de cadastro não ficar pronta a tempo da sessão do R3: os itens da
  sessão entram por um comando de carga, e a tela fica para o teste de campo.

## Backlinks

- [[2026-12-15-hospedagem-do-teste-de-campo]]
- [[2026-12-15-desenho-da-observacao-do-banco-de-precos]]
- `docs/requisitos/README.md`, RF42
- `docs/casos-de-uso/README.md`, UC01
