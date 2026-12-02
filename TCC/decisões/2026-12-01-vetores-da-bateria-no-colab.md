---
tipo: decisão
data: 2026-12-01
status: aceita
tags: [decisão, índice-semântico, bateria, c20, c3, infraestrutura]
---

# Os vetores da bateria de modelos são calculados no Colab

## Contexto

A orientação pediu, em 01/12, que o E5 seja comparado com mais dois ou três
modelos até meados de dezembro (C3). O espaço de busca deve chegar a cerca de
16 milhões de itens, com uns 10 milhões de descrições distintas.

Medido em 01/12, no MacBook Air sem ventoinha:

- a vazão do modelo cai de ~200 itens/s, com a máquina fria, para 40 a 70
  itens/s em poucos minutos de carga contínua;
- no regime contínuo, cada modelo do porte do E5 leva cerca de 48 h;
- o E5 e mais três modelos somam ~8 dias de máquina, de 05/12 a 13/12, sem
  folga.

A conta do autor no Google Colab tem saldo de 400 unidades de computação.
Para decidir, rodou-se um piloto na mesma noite.

## O piloto

- **Entrada.** 100 mil descrições públicas distintas do PNCP, escolhidas pela
  ordem do resumo MD5 de cada descrição, o que equivale a um sorteio. São 7,5 MB
  comprimidos.
- **Configuração.** O mesmo E5 do Mac, com a mesma revisão fixada, o prefixo
  `passage: `, vetores normalizados e FP32. As versões das bibliotecas de
  modelo foram igualadas às do Mac. A placa foi uma NVIDIA L4.
- **Vazão.** 525 itens/s, estável do começo ao fim: cada bloco de 10 mil itens
  levou entre 17 e 20 s.
- **Custo.** 0,76 unidade pelo piloto inteiro, a uma taxa de 2,33 unidades por
  hora.
- **Download.** Os 307 MB de vetores desceram em 63 s, a 4,9 MB/s. A máquina
  foi alocada em Singapura.
- **Equivalência.** Nas primeiras 1.000 descrições, os vetores do Colab foram
  comparados com os calculados no Mac:
  - a maior diferença absoluta foi de 7×10⁻⁷, e o menor cosseno entre os pares,
    0,9999999;
  - buscadas contra as 100 mil descrições, as duas versões de cada consulta
    devolveram os mesmos 10 vizinhos em 100% dos casos;
  - a ordem foi idêntica em 99,8% das consultas. Nas outras 0,2%, trocaram de
    lugar candidatos empatados.

**O que complicou:**

1. O primeiro pedido da placa L4 voltou com erro 503. O segundo funcionou.
2. A execução de código pelo kernel da ferramenta de linha de comando travou sem
   resposta. A causa não foi descoberta. O piloto rodou por SSH, com uma chave
   descartável, fora do repositório.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Vetores no Colab, consultas e avaliação no Mac | ~7 h por modelo, contra ~48 h; o Mac fica livre para a coleta e a construção | Cerca de 16 unidades por modelo; dependência externa; o download leva ~1,75 h por modelo; a máquina pode ser recolhida no meio da rodada |
| B. Tudo no Mac | Sem dependência externa; custo zero | ~8 dias de máquina sem folga, com o Mac quente o tempo todo |
| C. E5 no Mac, candidatos no Colab | Meio-termo; o modelo em produção não sai da máquina | ~2 dias de Mac e ~50 unidades; dois caminhos de execução para manter |

## Decisão

**Escolhida: A.** Decidida pelo autor em 01/12/2026, depois do piloto.

- Sobem só as descrições **públicas** distintas, cerca de 0,75 GB comprimidos.
- A rodada salva em blocos e retoma do último bloco salvo se a máquina for
  recolhida.
- Os vetores descem e entram no Qdrant local.
- As consultas dos relatórios reais são calculadas no Mac. A avaliação também
  roda no Mac, com o arnês testado.

## Justificativa

- O critério do autor, dado antes do piloto: manter no Mac se a nuvem fosse
  complicada demais ou mais lenta que o Mac ligado o dia inteiro. A nuvem saiu
  cerca de sete vezes mais rápida de ponta a ponta, contando o download, e as
  complicações tiveram contorno.
- A medição não muda: vetor calculado no Colab e vetor calculado no Mac são o
  mesmo vetor, salvo ruído de ponto flutuante, e devolvem os mesmos vizinhos.
- A política de dados se mantém: o que sobe é dado público do PNCP. Os
  relatórios de cotação e as descrições dos itens demandados não saem da
  máquina.

## Consequência

- Os quatro modelos levam cerca de 1,2 dia de máquina e uns 65 das 399
  unidades restantes. A bateria deixa de depender de 05/12 a 13/12 com o Mac
  ligado.
- O ponto (2) da C20, um vetor por descrição distinta, fica resolvido por esta
  decisão. Os pontos (1), a forma de busca na medição, e (3), o BM25 nesse
  volume, continuam abertos.
- A estimativa de 16 unidades por modelo vale para o porte do E5, com 278
  milhões de parâmetros. Modelo maior custa mais. A vazão de cada candidato é
  medida no próprio Colab antes da rodada completa.
- Para cada modelo novo, repete-se a contraprova de equivalência contra o Mac,
  em 1.000 descrições, antes de usar os vetores.

## Critério de revisão

- Se a contraprova de equivalência falhar para algum modelo, os vetores dele
  são calculados no Mac.
- Se a máquina for recolhida com frequência, ou o custo passar de ~120
  unidades, volta-se à opção C.

## Backlinks

- [[../sessões/2026-12-01]]
- [[2026-11-27-indexacao-apos-a-coleta]]
- [[2026-11-24-modelo-provisorio-da-busca]]
