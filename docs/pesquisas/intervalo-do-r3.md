---
tipo: pesquisa
titulo: "O intervalo do R3 cobre menos do que diz: reamostragem em células de cerca de três itens (C42)"
status: em andamento — medição feita em 22/12; a literatura foi encomendada no mesmo dia; a escolha é do autor, antes da sessão
criado: 2026-12-22
autor: Rafael Nobre de Souza
relacionado:
  - TCC/decisões/2026-12-14-limiar-do-r3.md
  - docs/pesquisas/limiar-do-r3.md
  - docs/pesquisas/margem-do-r3-na-literatura.md
  - docs/tasks/backlog.md
tags: [pesquisa, avaliação, r3, c42, intervalo, reamostragem, cobertura, amostra-pequena]
---

# O intervalo do R3 cobre menos do que diz

> **Como ler.** \[Sim.] é resultado de simulação feita para esta nota; \[Inf.] é inferência. A literatura ainda não entrou: a seção 5 está reservada para ela. Esta nota mede e recomenda; não decide.

## 1. Como apareceu

A C41 pediu para saber o que uma margem acima de 20% faria com o R3. Ao refazer a simulação de 14/12 com outras margens, a coluna de 20% mostrou um número que a nota de 14/12 também traz e não comenta: quando a redução verdadeira é de exatamente 20%, o R3 sai *aceito* em cerca de 7% das vezes. Com um intervalo de 95%, o esperado seria 2,5%.

## 2. Hipótese e teste

**Hipótese.** A reamostragem é feita dentro de cada processo e condição (`TCC/decisões/2026-12-14-limiar-do-r3.md`). Com 35 itens em 6 processos, cada célula tem cerca de três itens. Reamostrar *m* itens de uma célula de *m* reproduz a variância da célula multiplicada por (*m* − 1)/*m*: com três itens, dois terços do que deveria ser. O intervalo sai estreito demais.

**Teste.** Se a hipótese estiver certa, corrigir só esse fator tem de devolver a cobertura. Comparei três intervalos nos mesmos dados simulados \[Sim.]:

- **atual:** percentil da reamostragem dentro da célula, como a decisão de 14/12 e o código da análise fazem;
- **m − 1:** a mesma reamostragem, sorteando *m* − 1 itens por célula em vez de *m*;
- **t:** intervalo t sobre o logaritmo do tempo, com a variância conjunta de dentro das células e os graus de liberdade correspondentes (itens menos células).

| Itens | σ | Cobertura do intervalo "de 95%": atual | m − 1 | t |
|---|---|---|---|---|
| 30 | 0,5 e 0,8 | 84% a 85% | 92% a 93% | 94% a 95% |
| 35 | 0,5 e 0,8 | 86% a 88% | 93% a 94% | 94% a 95% |
| 40 | 0,5 e 0,8 | 87% a 89% | 93% a 94% | 94% a 95% |

A hipótese se confirmou: a correção do fator recupera quase toda a cobertura, e o intervalo t, o resto. O intervalo que o protocolo chama de 95% é, na prática, um de 84% a 89%.

O intervalo t também resistiu ao que mais se teme nele. Com o logaritmo do tempo assimétrico, e com a variância diferente entre as condições, a cobertura ficou entre 94% e 95%.

## 3. O que muda no R3

Chance de o R3 sair *aceito*, com 35 itens e 6 processos \[Sim.]:

| Redução verdadeira | Atual, σ = 0,5 | t, σ = 0,5 | Atual, σ = 0,8 | t, σ = 0,8 |
|---|---|---|---|---|
| 20% (não deveria aceitar) | 7% | 2% | 7% | 3% |
| 30% | 22% | 12% | 14% | 7% |
| 40% | 54% | 37% | 32% | 18% |
| 50% | 88% | 76% | 57% | 37% |
| 60% | 99% | 97% | 83% | 69% |

Com 40 itens, o intervalo t aceita uma redução de 50% em 82% (σ = 0,5) e 44% (σ = 0,8) das vezes, contra 76% e 37% com 35.

\[Inf.] O poder que a decisão de 14/12 anunciou vinha, em parte, desse intervalo estreito. O intervalo certo deixa o R3 mais exigente, e isso pesa em duas escolhas abertas: o número de itens da sessão, que passa a favorecer 40, e a margem da C41, porque uma margem acima de 20% custa ainda mais. Com 40 itens, o intervalo t e margem de 30%, uma redução verdadeira de 50% é aceita em 54% (σ = 0,5) e 24% (σ = 0,8) das vezes.

O R1 não tem esse problema: o intervalo dele vem da reamostragem do conjunto inteiro de itens, sem dividir em células, e são 139. A comparação com a servidora, de 7 itens, só descreve; o intervalo dela sai pelo menos 7% mais estreito do que deveria.

## 4. Alternativas

| Alternativa | A favor | Contra |
|---|---|---|
| **Intervalo t sobre o logaritmo, com a variância de dentro das células** (recomendada) | Cobertura de 94% a 95% em tudo o que foi simulado; combina com a média geométrica, que já é uma média de logaritmos; não depende de reamostragem | Troca o método que a orientação viu em 22/12; muda o texto e o código da análise; perde poder |
| Reamostragem com *m* − 1 por célula | Mantém a ideia da reamostragem; muda pouco o código | Ainda cobre menos que o nominal, 92% a 94%; célula com dois itens vira sorteio de um só |
| Manter o atual e declarar a cobertura real | Nada muda | Um intervalo chamado de 95% que cobre 87% é um erro conhecido no resultado principal da sessão |

O que faria a recomendação mudar: a literatura da seção 5 apontar um método melhor para bloco pequeno, ou o desenho da sessão passar a ter células bem maiores.

A troca só é legítima **antes** do primeiro item cronometrado. Depois dela, seria escolher o método depois de ver o dado.

## 5. Literatura

Encomendada em 22/12, pelo Consensus.

## 6. Verificação feita

- Simulação escrita e rodada fora do repositório, com o Python do projeto: 6 processos, itens divididos o mais por igual possível, metade em cada condição (a sobra sorteada), desvio entre processos de 0,3 no logaritmo, 4.000 repetições por célula e 2.000 reamostras. Sementes 20261223 (seção 2) e 20261224 (seção 3), gerador `numpy.random.default_rng`. O erro de simulação é de até 1,6 ponto para mais ou para menos.
- **Conferência contra a de 14/12:** o método atual, com 35 itens e margem de 20%, aceitou uma redução de 40% em 54% e 32% das vezes, contra 55% e 33% da nota anterior; de 60%, em 99% e 83%, contra 100% e 83%. Em 50% com σ = 0,5 a diferença é maior, 88% contra 91%, e não foi explicada: a nota de 14/12 não diz como dividiu os 35 itens entre os 6 processos.
- σ continua sendo suposição, sem medida. O tempo por item com outra dependência, como o cansaço ao longo da sessão, não foi simulado.
