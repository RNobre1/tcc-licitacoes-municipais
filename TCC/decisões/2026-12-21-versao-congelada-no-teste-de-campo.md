---
tipo: decisão
data: 2026-12-21
status: aceita
tags: [c38, teste-de-campo, r3, avaliacao, versao]
---

# A versão do sistema fica congelada durante o teste de campo

## Contexto

Durante o teste de campo de janeiro, o desenvolvimento continua em outra
branch: a geração do ETP e do TR e a trilha completa
([[2026-12-16-fechar-a-pesquisa-antes-do-teste-de-campo]]). O campo alterna
"como hoje" e "com o sistema" por processo inteiro. Se a versão que a
servidora usa mudar no meio, o "com o sistema" de um processo deixa de ser o
mesmo de outro, e a comparação mistura versões.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| Congelar a versão numa tag, com exceção só para defeito que a impeça de trabalhar | Todos os processos "com o sistema" medem a mesma versão; a exceção fica registrada | Uma melhoria pronta no meio do campo espera o fim dele |
| Atualizar durante o campo | Ela recebe as melhorias antes | Cada processo pode ser medido numa versão diferente, e o resultado deixa de dizer de qual versão fala |

## Decisão

**Escolhida:** congelar a versão.

## Justificativa

O teste de campo mede o tempo da pesquisa de preços com e sem o sistema. A
condição "com o sistema" precisa ser a mesma em todos os processos para que a
comparação tenha sentido. Um defeito que a impeça de trabalhar é a única
exceção, porque deixar o defeito também mudaria a condição.

## Consequência

- Antes do primeiro processo do campo, a versão em uso ganha uma tag, e o Mac
  roda essa tag até o fim do campo.
- O desenvolvimento segue em outra branch, com banco próprio, fora do horário
  de trabalho dela.
- Cada correção de defeito bloqueante entra com data, processo afetado e o
  motivo, e a validação do campo relata as correções.

## Critério de revisão

- Um defeito que não a impeça de trabalhar, mas que distorça a medição, por
  exemplo um tempo de resposta muito pior: decidir na hora, com o mesmo
  registro.

## Backlinks

- [[2026-12-16-fechar-a-pesquisa-antes-do-teste-de-campo]]
- [[2026-12-08-protocolo-do-teste-de-tempo]]
