---
tipo: pesquisa
titulo: "Como medir o tempo em janeiro: no dia a dia ou num fim de semana controlado"
status: recomendação pronta; decisão do autor em aberto (C52)
criado: 2026-12-29
relacionado:
  - docs/tasks/backlog.md (C19, C40, C52)
  - docs/pesquisas/protocolo-do-teste-de-tempo.md
  - docs/pesquisas/repeticao-de-itens-na-sessao-do-r3.md
---

# A medição de janeiro

> **Pergunta do autor, em 29/12:** vale medir no dia a dia, ou é melhor um teste controlado
> num fim de semana, com o mesmo processo nas duas ferramentas? `[Inf.]` marca inferência
> minha, e `[Sim.]`, simulação.

## O que muda desde 08/12

O protocolo da C19 deixou o campo com um processo em cada ferramenta, alternado. O autor
apontou três problemas:

1. **A interrupção entra em todos os tempos do dia a dia.** A pesquisa de 08/12 já dizia
   isso: com dois ou três processos abertos, o tempo corrido mede sobretudo a semana dela.
2. **Repetir o processo no trabalho custa tempo** a quem tem prazo.
3. **Usar só o sistema num processo real** depende de o jurídico aceitar o mapa (C50).

## O que as fontes dizem

| Afirmação | Fonte | Leitura |
|---|---|---|
| Num mesmo sistema, avaliado por seis enfermeiras no laboratório e seis no hospital, o laboratório achou 36 dos 37 problemas de uso, e o campo, 23. O campo custou 65 horas de trabalho, contra 34. O único problema que só apareceu no campo foi a dúvida se o dado tinha sido mesmo gravado, no trabalho real | Kjeldskov et al. (2004) [1] | inteira, na versão dos autores |
| Teste em campo e em laboratório deram o mesmo resultado em condição favorável, e diferiram quando a pessoa fazia duas tarefas ao mesmo tempo | Sauer et al. (2018) [2] | só resumo |
| Experimento em que a mesma pessoa usa os dois tratamentos, em ordens trocadas, dá resultado válido se bem desenhado e analisado; o arrasto de um para o outro não é pior que outras ameaças | Vegas, Apa e Juristo (2015) [3] | só resumo |
| Com arrasto de comportamento, a diferença pode sair maior ou menor que a real, conforme o sentido dele | Shi e Ye (2024) [4] | resumo e trechos |
| Ter visto o objeto antes não acelerou a busca; ter **procurado** o mesmo objeto antes acelerou muito | Võ e Wolfe (2012) [5], busca visual em cenas, tarefa de segundos | só resumo |

**Para o nosso caso `[Inf.]`:** passar o olho na planilha deve ajudar pouco. O que ajuda é já
ter pesquisado o item, porque ela fica com o preço e o critério na cabeça. Item comum, de
preço que ela já conhece, sofre menos com isso.

## A conta de cada desenho `[Sim.]`

Fração das vezes em que o intervalo de 95% fica inteiro abaixo da margem de 0,80, em 40.000
repetições (semente 20261229). O desvio do logaritmo do tempo é **suposto**: 0,5 no total, como
em `intervalo-do-r3.md`, com metade da variância vindo do item, ou mais.

| Desenho | Vezes em que ela cota um item | Se a razão real for 0,60 | Se for 0,70 | Intervalo |
|---|---|---|---|---|
| Sessão do R3: 40 itens, cada um numa ferramenta | 40 | 43% | 13% | × ou ÷ 1,37 |
| Fim de semana: 20 itens, cada um nas duas | 40 | 69% a 89% | 21% a 32% | × ou ÷ 1,19 a 1,26 |
| Dois fins de semana: 40 itens, cada um nas duas | 80 | 95% a 100% | 38% a 58% | × ou ÷ 1,13 a 1,17 |

Com o mesmo esforço dela, repetir o item mede melhor, porque compara cada item com ele
mesmo. **O preço é o viés da segunda vez**, com razão real de 0,70:

| Quem começa | Quanto a segunda vez ajuda | Razão que apareceria |
|---|---|---|
| Sempre o banco | 20% | 0,56, falsamente a favor do sistema |
| Metade cada um | 20% nos dois sentidos | 0,70, certa |
| Metade cada um | 30% no banco e 10% no sistema | 0,79 |
| Metade cada um | 10% no banco e 30% no sistema | 0,62 |

## Recomendação

**Tirar o cronômetro do dia a dia e medir em fins de semana controlados.** Em cada um, 20
itens de um processo, divididos em duas metades sorteadas:

| | Metade A | Metade B |
|---|---|---|
| Sábado | banco de preços | sistema |
| Domingo | sistema | banco de preços |

- **O que se mede:** o tempo ativo por item, com a página de cronômetro que já existe. Fechar a
  pesquisa e emitir o documento são observados, sem comparar tempo.
- **Quantos fins de semana:** dois, com processos de materiais diferentes, para o resultado não
  depender de um tipo só. O número é fixado antes, e não muda conforme o resultado. Um terceiro
  fica só de reserva, para o caso de um dos dois não acontecer.
- **Que processo:** o próximo que ela teria de cotar na semana seguinte, sem escolher o mais
  fácil. Com mais de 20 itens, **sorteiam-se 20**: os primeiros da lista costumam ser do mesmo
  tipo. O resto ela cota no banco durante a semana, na mesma cotação. Com menos de 20, entram
  todos, e completa-se com o processo seguinte da fila.
- **À distância:** o autor acompanha por chamada de vídeo e mostra a página do cronômetro na
  tela compartilhada. Os itens já entram cadastrados nas duas ferramentas na véspera.
- **O que mais sai daí:** a comparação do resultado nos mesmos itens (preços aceitos, itens
  com três ou mais, valor estimado) e um processo completo sob observação, que serve ao R6 e
  ao R7.
- **De onde vem a lista:** de preferência, uma demanda real ainda não cotada. A parte do banco
  fica pronta para ela usar na segunda-feira, e o trabalho a mais é só o do sistema.
- **A sessão do R3 não muda** e continua decidindo o R3 sozinha. O fim de semana entra como
  segunda medida, com a análise escrita **antes** da sessão, para o resultado de uma não
  escolher a regra da outra.
- **No dia a dia**, ela usa o sistema se quiser, sem relógio. O que travar é anotado.

**O que se perde:** a evidência de tempo na rotina real. O texto passa a dizer isso como
limitação. O estudo lido sugere que o campo mostra um tipo de problema que o laboratório não
mostra, o da confiança no dado, e o uso livre cobre essa parte sem medir tempo.

**O que faria a recomendação mudar:** se ela não puder ceder dois dias, fica só a sessão do R3.
Se a segunda vez ajudar muito mais num sentido que no outro, a razão do fim de semana é
relatada em separado para cada dia, e não junta.

## Consequências, se for aceita

- A C40, a média geométrica do tempo corrido no campo, deixa de ser usada.
- O uso remoto pelo Mac (A8) e a aceitação do mapa pelo jurídico (C50) deixam de segurar
  janeiro.
- A metodologia do texto muda no parágrafo das cotações de janeiro e no do limite de validade.
- Vai à orientação antes, porque muda o método.

## Fontes

Consultadas no Consensus em 29/12/2026. Só entram no texto do TCC depois de lidas inteiras.

1. KJELDSKOV, J.; SKOV, M. B.; ALS, B. S.; HØEGH, R. T. Is it worth the hassle? 2004. DOI
   10.1007/978-3-540-28637-0_6.
2. SAUER, J.; SONDEREGGER, A. et al. Extra-laboratorial usability tests. *Applied Ergonomics*,
   2018. DOI 10.1016/j.apergo.2018.08.011.
3. VEGAS, S.; APA, C.; JURISTO, N. Crossover designs in software engineering experiments.
   *IEEE Transactions on Software Engineering*, 2015. DOI 10.1109/tse.2015.2467378.
4. SHI, D.; YE, T. Behavioral carry-over effect and power consideration in crossover trials.
   *Biometrics*, 2024. DOI 10.1093/biomtc/ujae023.
5. VÕ, M. L.-H.; WOLFE, J. M. When does repeated search in scenes involve memory? *Journal of
   Experimental Psychology: Human Perception and Performance*, 2012. DOI 10.1037/a0024147.
