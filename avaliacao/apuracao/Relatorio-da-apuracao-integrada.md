# Apuração integrada dos resultados da dissertação

A avaliação reúne 862 serviços de 30 obras, quatro métodos, quatro modelos de linguagem e cinco limites de candidatos, totalizando 80 condições e 68.960 resultados. O melhor resultado foi de **767 acertos em 862 serviços (88,98%)**, com CostLink-KG, Gemini 3.1 Flash-Lite e limite de dez candidatos. O melhor comparador foi a busca híbrida com Qwen3.8-Flash e limite de 25 candidatos, com **713 acertos (82,71%)**. [Matriz das 80 condições](matriz-80.csv) · [Verificações](verificacao.json)

## 7.1 — Panorama da avaliação

A conferência da base individual identificou 51.440 acertos, 5.452 escolhas incorretas admissíveis, 12.068 saídas vazias e zero seleções finais inadmissíveis. Os 862 serviços tiveram resultados nas 80 condições. Há 601 serviços provenientes de memoriais ou especificações e 261 provenientes de quantitativos. As 351 referências unitárias e as 511 múltiplas somam 4.062 associações serviço–código e 1.561 códigos distintos. [Base individual](base-individual.csv.gz) · [Tabela 25](Tabela-25.csv) · [Tabela 57](Tabela-57.csv)

## 7.2 — Qualidade da vinculação final (QP1)

O CostLink-KG teve maior acerto em 55 dos 60 contrastes com os comparadores. Com Gemini 3.1 Flash-Lite, Qwen3.8-Flash e Inkling 2 Mini, o método teve maior acerto nos cinco limites. Os cinco contrastes desfavoráveis ocorreram com GPT-5.4 nano, frente à híbrida em 15, 20 e 25 candidatos e à semântica em 20 e 25 candidatos. [Tabela 52](Tabela-52.csv) · [Melhores condições](melhores-condicoes.csv) · [Figura 31](Figura-31.csv)

| Modelo, limite 15 | Acertos comuns com a híbrida | Só CostLink-KG | Só híbrida | Saldo |
| --- | ---: | ---: | ---: | ---: |
| Gemini | 624 | 139 | 55 | +84 |
| GPT nano | 541 | 116 | 126 | −10 |
| Qwen | 619 | 138 | 64 | +74 |
| Inkling | 604 | 129 | 79 | +50 |

Os sinais de 59 dos 60 contrastes coincidiram nas duas formas de agregação. A exceção ocorreu com GPT-5.4 nano frente à abordagem semântica em 20 candidatos. A retirada de cada uma das 30 obras preservou o sinal na ponderação por serviço. Na ponderação por obra, a retirada individual produziu mudança de sinal em três contrastes com GPT-5.4 nano, frente à híbrida em 15 candidatos e à semântica em 20 e 25 candidatos. As faixas de reamostragem descrevem a estabilidade das previsões arquivadas para o acervo observado. [Tabela 26](Tabela-26.csv) · [Tabela 53](Tabela-53.csv) · [Retiradas](retirada-obra-a-obra.csv)

Em 15 candidatos, a diferença entre CostLink-KG e a híbrida foi mais favorável nos memoriais e especificações que nos quantitativos com os quatro modelos. Entre os quantitativos, a diferença foi mais favorável ao CostLink-KG acima da mediana de extensão em 26 dos 60 contrastes. Entre os memoriais e especificações, isso ocorreu nos 60 contrastes. Entre serviços com referência unitária, a busca híbrida teve quatro acertos a mais que o CostLink-KG com Inkling em 15 candidatos. [Recortes](resultados-por-recorte.csv) · [Tabelas 28](Tabela-28.csv), [29](Tabela-29.csv), [30](Tabela-30.csv), [55](Tabela-55.csv) e [56](Tabela-56.csv) · [Figura 32](Figura-32.csv)

## 7.3 — Qualidade da recuperação (QP2)

Em 15 candidatos, o CostLink-KG recuperou ao menos uma opção aceitável para mais serviços que os três comparadores com os quatro modelos. Com GPT-5.4 nano, apesar da maior disponibilidade, a busca híbrida teve 10 acertos a mais. O saldo para o CostLink-KG foi de 14 acertos a menos no subconjunto com disponibilidade para ambos e quatro acertos a mais no subconjunto com disponibilidade para apenas um deles. O maior Candidate Recall observado foi 795 de 862 serviços (92,23%), com CostLink-KG e Gemini em 20 e 25 candidatos. [Tabela 31](Tabela-31.csv) · [Tabela 60](Tabela-60.csv) · [Figura 33](Figura-33.csv)

As tabelas de estabilidade de listas distinguem a ordem dos códigos, o conjunto de códigos, a disponibilidade de candidatos aceitáveis e a mudança no acerto final. No caso do piso de Leme, as quatro listas híbridas em 15 candidatos são idênticas e incluem a referência 103913 na 15ª posição, com decisões finais diferentes entre modelos. [Tabela 61](Tabela-61.csv) · [Tabela 62](Tabela-62.csv) · [Casos](Exemplos-experimentais.md)

## 7.4 e 7.5 — Etapas intermediárias e insucessos (QP3)

O acerto intermediário considera a ocorrência de pelo menos uma opção correspondente à referência da etapa em cada um dos 862 serviços. As médias principais de precisão, recuperação e F1 de atributos usam os 580 serviços que têm pares de referência. Os 282 mapas vazios são examinados separadamente. No limite 15, a apuração A02 obteve F1 de 84,47% (Gemini), 71,53% (GPT nano), 82,55% (Qwen) e 77,91% (Inkling). [Tabela 32 com a A02](../atributos-a02/Tabela-32.csv) · [Tabelas 63](../atributos-a02/Tabela-63.csv) e [64](../atributos-a02/Tabela-64.csv) · [Manifesto da A02](../atributos-a02/manifesto-atributos-a02.json)

| Modelo, limite 15 | Seleções iniciais | Recuperação posterior | Decisão final | Insucessos |
| --- | ---: | ---: | ---: | ---: |
| Gemini | 55 | 13 | 31 | 99 |
| GPT nano | 118 | 17 | 70 | 205 |
| Qwen | 64 | 13 | 28 | 105 |
| Inkling | 79 | 25 | 25 | 129 |

As quatro seleções iniciais concentraram mais da metade dos insucessos em cada modelo. A categoria localiza a perda observável na execução e a análise não isola o efeito causal de cada etapa. Em 15 candidatos, 1.553 das 4.015 ramificações abrangiam ao menos uma composição com múltiplos rótulos para o mesmo predicado. Ao menos um modelo expôs 417 serviços a essa condição. [Tabela 33](Tabela-33.csv) · [Tabela 65](Tabela-65.csv) · [Figura 34](Figura-34.csv) · [Exposição por ramificação](exposicao-multirrotulo-resumo.csv)

## 7.6 — Respostas em chamadas repetidas

A apuração identificou 3.113 grupos elegíveis e 13.841 respostas individuais. Os grupos reúnem respostas regulares distintas da decisão final do CostLink-KG com o mesmo serviço, modelo solicitado e corpo completo da requisição. Entre as transições entre limites consecutivos, 256 apresentaram mudança de acerto com lista ordenada idêntica. O vínculo estrito identificou 150 dessas transições, e em 139 delas também coincidiam o provedor e o modelo retornado. [Tabela 34](Tabela-34.csv) · [Grupos](C3-2-grupos.csv) · [Respostas](C3-2-respostas.csv) · [Transições](C3-2-transicoes-resumo.csv)

## 7.7 a 7.9 — Consumo e alcance dos resultados (QP4)

Foram contabilizadas 87.349 requisições externas concluídas, das quais 35.502 correspondem ao CostLink-KG e 51.847 aos comparadores. Os resultados finais registram 157.090 eventos de conclusão atribuídos, contando o consumo das operações iniciais compartilhadas do CostLink-KG em cada condição a que se aplicam. Em 15 candidatos, os tokens atribuídos ao CostLink-KG foram de 6,27 a 6,63 vezes os da híbrida. Os 60 contrastes apresentaram maior consumo atribuído para o CostLink-KG. [Tabelas 35](Tabela-35.csv), [47](Tabela-47.csv), [48](Tabela-48.csv), [49](Tabela-49.csv) e [66](Tabela-66.csv) · [Figura 35](Figura-35.csv)

Os resultados caracterizam o acervo, as referências anotadas e as configurações avaliadas. As apurações sobre previsões e recibos arquivados podem ser reexecutadas localmente. Novas inferências dependem da disponibilidade e do comportamento dos serviços externos. As contagens de tokens não mensuram o custo computacional ou financeiro integral, a latência de ponta a ponta nem o esforço profissional de revisão. [Guia de arquivos](LEIA-ME.md) · [Versão da dissertação](../../dissertacao/Dissertacao_Renato_Ramos.pdf)
