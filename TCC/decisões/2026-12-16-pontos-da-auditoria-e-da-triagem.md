---
tipo: decisão
data: 2026-12-16
status: aceita
tags: [a8, auditoria, politica-de-dados, rf40, django, navegador]
---

# Pontos da auditoria de segurança e da triagem no banco

## Contexto

A auditoria de segurança do `master`, em 15/12, não achou falha explorável no
código novo, mas deixou três pontos para o autor antes do teste de campo. A
integração das decisões da triagem no banco (RF40), no mesmo dia, deixou mais
dois. O autor decidiu os cinco em 16/12.

## Opções consideradas

| Ponto | Opções | Escolhida |
|---|---|---|
| Versão do Django | Atualizar de 6.1.3 para 6.1.4, que corrige sete avisos, nenhum alcançável hoje, movendo a quarentena do `exclude-newer`; ou manter | Manter a 6.1.3 |
| Histórico do navegador sincronizado | Janela privada; perfil próprio do navegador, sem conta, com atalho; ou nada | Perfil próprio, com atalho, e o campo do preço com `autocomplete` desligado |
| Tamanho da descrição do item | Teto que recusa; aviso sem recusar; nada | Sem teto: acima de um teto alto, só aviso |
| Decisões nos itens de demonstração | Manter gravadas e documentar como reiniciar; impedir decisão neles | Manter e documentar |
| Autoria e trilha das decisões (RF32, RNF08) | Implementar agora; deixar para depois | Basta o RF40 por ora |

## Decisão

1. **Django:** fica na 6.1.3.
2. **Navegador:** no notebook da servidora, um perfil próprio do navegador, sem
   conta conectada e sem sincronização, aberto por um atalho na área de
   trabalho, montado junto com a Tailscale
   ([[2026-12-16-acesso-da-servidora-pela-tailscale]]). No sistema, o campo do
   preço esperado ganha `autocomplete` desligado.
3. **Descrição do item:** sem teto. Acima de um limite alto, a tela mostra um
   aviso, sem recusar e sem erro.
4. **Demonstração:** as decisões nos itens de demonstração continuam gravadas,
   e o modo de reiniciar a demonstração fica documentado.
5. **Trilha:** o RF40 basta por ora. Autoria e trilha das decisões ficam para
   depois.

## Justificativa

- **Django:** nenhum dos sete avisos é alcançável pelas rotas que o sistema
  usa, segundo a auditoria, e a atualização exige mexer na quarentena de
  pacotes, cuja rotina está parada (D15).
- **Navegador:** o problema existe pela política de dados. O preço esperado
  continua no endereço, por decisão da A8, e o orçamento sigiloso não pode ir
  para cópia em nuvem. Um navegador conectado a uma conta sincroniza o
  histórico, e o endereço com o preço iria junto. O perfil sem conta fecha esse
  caminho sem mudar o código da busca. O `autocomplete` desligado evita que o
  valor fique guardado no preenchimento automático.
- **Descrição:** a servidora cola descrições longas de editais, e recusar uma
  descrição legítima custaria mais do que o risco que o teto evitaria.
- **Demonstração e trilha:** são escolhas de uso, sem efeito na avaliação.

## Consequência

- Três trabalhos pequenos de implementação, antes do teste de campo:
  - o `autocomplete` desligado no campo do preço esperado;
  - o aviso de descrição longa, com o limite tirado das descrições do conjunto
    de avaliação, e a conferência de que uma descrição longa chega à busca sem
    nenhum passo responder com erro;
  - a documentação do reinício da demonstração.
- O perfil do navegador entra no roteiro de 24/12.
- A autoria e a trilha das decisões (RF32, RNF08) seguem abertas no backlog.

## Critério de revisão

- Django: atualizar se surgir aviso que alcance uma rota usada pelo sistema.
- Navegador: rever se o preço esperado deixar de ir no endereço.
- Descrição: pôr teto se uma descrição real derrubar a busca ou a tela.
- Trilha: entra quando o teste de campo precisar saber quem decidiu cada
  candidato.

## Backlinks

- [[2026-12-15-endurecimento-e-cadastro-para-o-teste-de-campo]]
- [[2026-12-15-hospedagem-do-teste-de-campo]]
- [[2026-12-16-acesso-da-servidora-pela-tailscale]]
