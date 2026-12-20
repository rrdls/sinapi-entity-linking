# Apuração integrada dos resultados da dissertação

O melhor resultado da avaliação definitiva foi **766 acertos em 862 serviços (88,86%)**, do **CostLink-KG com Gemini 3.1 Flash-Lite e \(k=10\)**. O método ficou à frente em **55 dos 60 contrastes pareados**. Os cinco desfavoráveis envolvem o GPT‑5.4 nano. Nas 80 condições, a falta de candidatos aceitáveis foi mais frequente que o insucesso com um candidato aceitável disponível. O CostLink-KG consumiu mais tokens em todos os contrastes.

A auditoria dos apêndices guiou a localização das passagens, das tabelas e das figuras. A apuração usa exclusivamente os resultados, as referências, os rastros e os recibos da avaliação definitiva e a exportação do grafo identificada nessa campanha. A consulta ao acervo de desenvolvimento serviu à análise de coincidência de trechos-alvo. A conferência foi feita sobre os registros existentes. [Guia dos arquivos](LEIA-ME.md) · [Manifestos e resumos SHA-256](fontes-manifestos-sha256.csv) · [Verificações](verificacao.json) · [Passagens a atualizar](Passagens-a-atualizar.md)

## 7.1 — Panorama da avaliação

A matriz contém os **68.960 resultados concluídos** previstos, com 862 serviços em cada uma das 80 condições. Os serviços provêm de 30 obras, sendo 601 de memoriais ou especificações e 261 de documentos de quantitativos. Há 351 referências unitárias e 511 múltiplas, que somam 4.062 associações serviço–código e 1.561 códigos distintos. O acervo abrange 11 classes, com 358 serviços em INHI e 214 em INEL. Os manifestos, as referências, os resultados individuais e os relatórios de avaliação foram reconciliados preservando esses denominadores. [Matriz](matriz-80.csv) · [Base individual](base-individual.csv.gz) · [Classes](Tabela-57.csv)

Foram registradas **12.090 saídas finais vazias**, zero seleções finais inadmissíveis e zero falhas técnicas ou condições pendentes nos resultados finais. Uma saída vazia inclui encerramento regular em etapa intermediária, ausência de candidatos ou abstenção do decisor. A matriz traz acertos, disponibilidade, escolhas válidas e incorretas, vazias e inadmissíveis, insucessos com e sem candidatos aceitáveis, além das duas taxas condicionais. O acerto condicionado à disponibilidade usa como denominador os serviços com candidato aceitável. A precisão entre escolhas válidas usa as escolhas aceitas pelo programa.

| Modelo | Melhor CostLink-KG | Melhor híbrida | Melhor semântica | Melhor lexical |
| --- | ---: | ---: | ---: | ---: |
| Gemini 3.1 Flash-Lite | 766 · k=10 | 695 · k=25 | 680 · k=25 | 620 · k=25 |
| GPT‑5.4 nano | 656 · k=25 | 681 · k=25 | 674 · k=25 | 616 · k=25 |
| Qwen | 759 · k=20 | 713 · k=25 | 701 · k=25 | 639 · k=25 |
| Inkling | 742 · k=20 | 709 · k=25 | 695 · k=25 | 634 · k=25 |

A híbrida foi o melhor comparador em Hit@1 em todos os pares de modelo e limite. Sua melhor condição foi Qwen em \(k=25\), com 713 acertos (82,71%). O melhor Candidate Recall@k foi de 794/862 (92,11%) com CostLink-KG e Gemini, em \(k=20\) e 25. [Tabela 25](Tabela-25.csv) · [Melhores condições, incluindo empates](melhores-condicoes.csv) · [Tabelas 43](Tabela-43.csv), [44](Tabela-44.csv), [45](Tabela-45.csv) e [46](Tabela-46.csv) · [Figura 31](Figura-31.csv)

## 7.2 — Qualidade da vinculação final (QP1)

Dos 60 contrastes pareados pelo serviço, modelo e limite, 55 favoreceram o CostLink-KG, cinco favoreceram os comparadores e nenhum terminou com saldo zero. Gemini, Qwen e Inkling favoreceram o CostLink-KG em todos os limites contra os três comparadores. Para esses modelos, o método em \(k=5\) superou inclusive sua melhor condição híbrida em \(k=25\). Com o nano, os três contrastes favoreceram o CostLink-KG em \(k=5\) e 10. As cinco exceções foram a híbrida em \(k=15,20,25\) e a semântica em \(k=20,25\).

| Modelo em k=15 | Acertos comuns com a híbrida | Só CostLink-KG | Só híbrida | Saldo | Diferença por serviço | Diferença por obra |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemini | 623 | 139 | 57 | +82 | +9,51 p.p. | +9,48 p.p. |
| Nano | 538 | 116 | 129 | −13 | −1,51 p.p. | −1,47 p.p. |
| Qwen | 617 | 138 | 65 | +73 | +8,47 p.p. | +8,15 p.p. |
| Inkling | 605 | 130 | 76 | +54 | +6,26 p.p. | +5,73 p.p. |

A diferença frente à híbrida caiu sucessivamente com \(k\) nos quatro modelos. De 5 a 25, passou de +19,37 a +7,77 p.p. para Gemini, +7,19 a −2,90 para nano, +16,47 a +4,76 para Qwen e +15,89 a +3,48 para Inkling. As 12 séries dos comparadores cresceram a cada ampliação de limite no acervo. O CostLink-KG teve picos ou recuos, com máximo em limites diferentes conforme o modelo. [Tabela 26](Tabela-26.csv) · [Tabela 52](Tabela-52.csv) · [Diferenças entre limites](ganho-diferenca-por-k.csv)

**Estabilidade por obra.** Foram feitas 10.000 reamostragens de 30 obras com reposição, com faixas entre os percentis 2,5% e 97,5%. Na ponderação por serviço, cada serviço tem o mesmo peso. Na ponderação por obra, cada proporção de obra tem o mesmo peso. Os dois esquemas deram o mesmo sinal nos 60 contrastes. As faixas foram inteiramente positivas em 52 contrastes por serviço e 49 por obra. As demais incluíram zero. Por serviço, a retirada individual de obras preservou o sinal em todos os contrastes. Por obra, houve mudança de sinal em pelo menos uma retirada para nano × semântica em \(k=15\) e 20. Em \(k=15\), as faixas por obra que incluem zero são nano × híbrida e nano × semântica. As faixas descrevem a estabilidade das previsões no acervo observado. [Tabela 27](Tabela-27.csv) · [Tabela 53](Tabela-53.csv) · [1.800 retiradas individuais](retirada-obra-a-obra.csv)

**Origem, extensão, cardinalidade e classe.** Em \(k=15\), a diferença frente à híbrida foi mais favorável ao CostLink-KG nos memoriais e especificações que nos quantitativos para os quatro modelos. Nos quantitativos, as diferenças para Gemini, nano, Qwen e Inkling foram +3,83, −6,13, −0,77 e −1,15 p.p. Nos memoriais variaram de +0,50 p.p. para nano a +12,48 p.p. para Qwen. As medianas de extensão são 66 unidades textuais nos memoriais e 26 nos quantitativos, com 307/294 e 134/127 serviços até/acima da mediana. A diferença foi mais favorável acima da mediana dos memoriais em 60/60 contrastes, e acima da mediana dos quantitativos em 41/60. Também foi mais favorável nas referências múltiplas em 60/60. Em PARE, com 13 serviços, a híbrida acertou 12 nos quatro modelos em \(k=15\), enquanto o CostLink-KG acertou 12 com Gemini e 11 em cada um dos outros três. Os recortes têm denominadores distintos e características que podem variar conjuntamente. [Tabelas 28](Tabela-28.csv), [29](Tabela-29.csv), [30](Tabela-30.csv), [54](Tabela-54.csv), [55](Tabela-55.csv), [56](Tabela-56.csv), [57](Tabela-57.csv), [58](Tabela-58.csv) e [59](Tabela-59.csv) · [Contrastes por classe](contrastes-por-classe.csv) · [Figura 32](Figura-32.csv)

## 7.3 — Qualidade da recuperação de candidatos (QP2)

Nas 80 condições houve mais insucessos sem candidato aceitável que insucessos com um candidato aceitável disponível. Em \(k=15\), o CostLink-KG teve maior disponibilidade que os três comparadores para todos os modelos. A contribuição absoluta dos subconjuntos com disponibilidade exclusiva superou a do subconjunto comum em 56 dos 60 contrastes.

| Modelo em k=15 | Disponibilidade CostLink-KG / híbrida | Disponibilidade comum | Acertos no comum, CostLink-KG / híbrida | Saldo no comum | Saldo na disponibilidade exclusiva |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemini | 793 / 715 | 665 | 642 / 636 | +6 | +76 |
| Nano | 724 / 715 | 608 | 555 / 569 | −14 | +1 |
| Qwen | 783 / 715 | 656 | 633 / 632 | +1 | +72 |
| Inkling | 759 / 715 | 642 | 623 / 616 | +7 | +47 |

O saldo de −13 do nano diante da híbrida em \(k=15\) se concentra no subconjunto em que os dois métodos recuperaram um candidato aceitável. Os métodos podem apresentar listas e contextos diferentes mesmo nesse subconjunto. A nova apuração exige rever a interpretação que atribuía a desvantagem do nano principalmente à disponibilidade. [Tabela 31](Tabela-31.csv) · [Tabela 60](Tabela-60.csv) · [Figura 33](Figura-33.csv)

As listas semânticas foram idênticas entre os quatro modelos, para os 862 serviços nos cinco limites. Em \(k=15\), na híbrida, 851 serviços tiveram listas idênticas, cinco tiveram só mudanças de ordem e seis apresentaram mudanças no conjunto de códigos. Na lexical, foram 847, cinco e dez, respectivamente. Nenhuma variação em \(k=15\) mudou a disponibilidade de candidato aceitável. Na grade inteira, houve um serviço com disponibilidade divergente entre modelos na híbrida em \(k=5\) e um na lexical em \(k=10\). [Tabela 61](Tabela-61.csv)

| Método | Ganhos de disponibilidade | Perdas de disponibilidade | Ganhos de acerto | Perdas de acerto | Mudanças de acerto com lista ordenada idêntica |
| --- | ---: | ---: | ---: | ---: | ---: |
| CostLink-KG | 116 | 0 | 310 | 213 | 248 |
| Semântica | 592 | 0 | 704 | 186 | 0 |
| Lexical | 788 | 0 | 868 | 152 | 0 |
| Híbrida | 570 | 0 | 689 | 197 | 0 |

Essas contagens somam as transições entre limites consecutivos por serviço e modelo. Na híbrida, 838 transições deixaram para trás ao menos um código da lista menor, contra 572 na lexical. Isso coexistiu com a manutenção ou o aumento da disponibilidade. [Tabela 62](Tabela-62.csv)

**Leme.** As quatro listas híbridas arquivadas em \(k=15\) são idênticas e incluem a referência 103913 na posição 15. Três modelos a escolheram, e Qwen indicou 94995. O caso ilustra diferenças na decisão com a mesma lista. O ensaio anterior sobre empate pertencia a outra configuração. Na configuração definitiva, o desempate por identificador estabiliza a ordem para o mesmo conjunto de pontos e escores RRF. Os registros finais não permitem atribuir as variações observadas às buscas preliminares ou ao desempate. Uma verificação adicional poderia registrar as duas listas preliminares e a lista fundida, com identificadores e escores na fronteira, mantendo a coleção, os vetores, o filtro e \(k\). Essa verificação não foi executada. [Casos e rastros](Exemplos-experimentais.md)

## 7.4 — Desempenho das etapas intermediárias (QP3)

O acerto existencial indica que pelo menos uma opção corresponde ao padrão de referência da etapa. Cada medida existencial abaixo usa os 862 serviços. As médias principais de precisão, recuperação e F1 usam os 509 serviços com pelo menos um par de atributo de referência. Os 353 mapas explicitamente vazios são avaliados separadamente.

| Modelo em k=15 | Classe | Grupo | Caderno | Componente | Precisão de atributos | Recuperação de atributos | F1 de atributos |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemini | 844 | 828 | 826 | 812 | 82,87% | 92,11% | 85,58% |
| Nano | 811 | 797 | 774 | 762 | 75,25% | 76,13% | 74,44% |
| Qwen | 847 | 839 | 819 | 804 | 80,83% | 89,16% | 83,23% |
| Inkling | 839 | 822 | 800 | 795 | 78,44% | 85,20% | 80,32% |

O nano teve o menor acerto existencial nas quatro etapas e a menor recuperação de atributos. Nos 353 mapas de referência vazios, houve previsão excedente em 134, 101, 133 e 121 serviços, respectivamente. A medida condicionada à primeira hipótese de componente correta tem 478, 452, 481 e 473 serviços elegíveis, com F1 de 88,28%, 81,71%, 87,36% e 85,31%. As populações diferem da medida principal. O F1 principal variou 0,59 p.p. entre limites para Gemini, 0,10 p.p. para nano e ficou constante na precisão exibida para Qwen e Inkling. [Tabela 32](Tabela-32.csv) · [Tabela 63](Tabela-63.csv) · [Tabela 64](Tabela-64.csv)

## 7.5 — Diagnóstico dos insucessos da vinculação (QP3)

A reconstrução cruza o grafo congelado com as seleções, listas locais, conflitos registrados e lista global. Se a lista final disponibilizou um código aceitável, o insucesso é classificado em decisão final. Nos outros serviços, procura-se a primeira seleção que eliminou a última rota aceitável. Quando uma rota permanece, a presença de código aceitável na lista local indica corte global. Em seguida, distinguem-se o conflito observado e a recuperação sem motivo individualizado no rastro. Cada insucesso recebe uma categoria. Essa classificação localiza a perda observável e pode dispor de evidência parcial sobre os cortes e filtros.

| Modelo em k=15 | Seleções iniciais | Recuperação posterior | Decisão final | Insucessos |
| --- | ---: | ---: | ---: | ---: |
| Gemini | 56 | 13 | 31 | 100 |
| Nano | 121 | 17 | 70 | 208 |
| Qwen | 66 | 13 | 28 | 107 |
| Inkling | 80 | 23 | 24 | 127 |

As quatro seleções iniciais juntas concentram mais da metade dos insucessos em cada modelo. Para nano, 51 perdas foram diagnosticadas na classe: 44 com classes aceitas que excluíram a última rota e sete com saída vazia. A conferência das respostas concluídas não encontrou código de classe fora das opções. A decisão final foi a maior categoria individual para Gemini, nano e Qwen e empatou com caderno para Inkling. A recuperação posterior do nano passou de 47 perdas em \(k=5\) para 16 em \(k=25\), e a decisão final, de 61 para 69. As contagens por seleção inicial permaneceram constantes entre limites. Em \(k=15\), 37 serviços ficaram sem acerto nos quatro modelos do CostLink-KG, dos quais 18 tiveram mudança de categoria entre modelos. [Tabela 33](Tabela-33.csv) · [Tabela 65](Tabela-65.csv) · [Perdas na classe](perdas-de-classe.csv) · [Insucessos nos quatro modelos](KG-insucessos-nos-quatro-modelos-com-categorias.csv) · [Figura 34](Figura-34.csv)

**Multiplicidade de rótulos.** Em \(k=15\), 1.549 das 4.002 ramificações avaliadas abrangiam pelo menos uma composição com múltiplos rótulos para um mesmo predicado. Foram 433/1.126 para Gemini, 358/935 para nano, 375/962 para Qwen e 383/979 para Inkling, com 415 serviços expostos em pelo menos um modelo. A exposição foi reconstruída com caderno, componente e filtro de grupo quando aplicado. O efeito de conservar um único rótulo no dicionário resumido sobre os insucessos não foi isolado. [Exposição por ramificação](exposicao-multirrotulo.csv) · [Totais](exposicao-multirrotulo-resumo.csv)

**Exemplos.** Permanecem documentáveis a perda de grupo na pavimentação da CEASA, a perda anterior à lista global no eletroduto de Moju, o corte global do cavalete em Arapeí e a abstenção em Avanhandava com candidato aceitável. O vidro de Arapeí agora é acerto. O chapisco de Avanhandava já não ilustra o conflito narrado, e o eletroduto do TCE de Goiás não repete o ganho de \(k=10\) para 15. A entrega identifica alternativas onde os registros as sustentam e confere Cubatão, Curitiba e Itapuranga. [Tabela 51](Tabela-51.csv) · [Casos e alternativas](Exemplos-experimentais.md)

## 7.6 — Variabilidade da resposta do decisor em chamadas repetidas

O grupo elegível reúne ao menos duas respostas regulares da decisão final do CostLink-KG, com identificadores de resposta distintos e mesmo serviço, modelo solicitado e hash do corpo completo. Os grupos têm de 2 a 18 respostas e podem incluir chamadas de condições posteriormente executadas novamente. O acerto bruto compara a saída do modelo com os códigos anotados antes da validação final.

| Modelo | Grupos | Respostas | Mudou código | Mudou acerto bruto | Mudou código com acerto constante | Mesmo provedor e modelo retornado | Mudou acerto nesses grupos |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemini | 760 | 3.372 | 13 | 4 | 9 | 568 | 0 |
| Nano | 750 | 3.295 | 185 | 80 | 105 | 750 | 80 |
| Qwen | 779 | 3.499 | 182 | 47 | 135 | 779 | 47 |
| Inkling | 822 | 3.668 | 94 | 23 | 71 | 64 | 5 |
| **Total** | **3.111** | **13.834** | **474** | **154** | **320** | **2.161** | **132** |

Em 260 dos 320 grupos com mudança de código e acerto constante, todas as respostas foram corretas. Nos outros 60, todas permaneceram sem acerto. O subconjunto de identificação de provedor e modelo exige que ambos estejam preenchidos e coincidam em todo o grupo. [Tabela 34 e distribuição de tamanhos](Tabela-34.csv) · [Grupos](C3-2-grupos.csv) · [Respostas](C3-2-respostas.csv)

**Transições.** Entre 13.792 transições adjacentes do CostLink-KG, o vínculo estrito identificou 7.206 pares de resultados finais com respostas distintas para corpos idênticos. O critério exige correspondência única por texto da requisição reproduzido no rastro e conteúdo JSON da resposta em cada limite. Das 248 transições com lista ordenada idêntica e mudança no acerto, 146 satisfazem esse vínculo, e 136 também têm provedor e modelo coincidentes. O cruzamento complementar com as quatro contagens de tokens recupera vínculo único em 238 das 248, com 222 de provedor e modelo coincidentes. Restam dez sem vínculo único pelo critério complementar e 102 pelo estrito. Grupos de repetição, respostas individuais e transições têm unidades distintas. Esses dados não estimam a variabilidade de campanhas completas.

O reservatório de Cafelândia permanece sem acerto nos dois limites do exemplo original. A transição de Arapeí, do serviço ind-arapei-cem-mem-S16_2_2_3-U01, com nano em \(k=10\) e 15, tem corpo idêntico, provedor e modelo coincidentes e muda de 89710 incorreto para 89709 aceitável. [Resumo por modelo e par de limites](C3-2-transicoes-resumo.csv) · [Transições](C3-2-transicoes.csv) · [Vínculos](C3-2-vinculo-ao-rastro.csv) · [Caso alternativo](Exemplos-experimentais.md)

## 7.7 — Consumo operacional (QP4)

Os resultados finais somam **156.945 eventos de conclusão atribuídos**, todos com metadados de uso. Cada limite processado em conjunto recebe integralmente o consumo inicial compartilhado do CostLink-KG. Entrada, saída, raciocínio e total foram agregados a partir dos metadados registrados, sem acrescentar o raciocínio novamente ao total. O desvio-padrão é amostral, entre os 862 serviços de cada condição. Os comparadores tiveram uma chamada atribuída por serviço e condição. O CostLink-KG teve médias de 6,274, 5,978, 6,058 e 6,104 chamadas em \(k=15\), na ordem Gemini, nano, Qwen e Inkling. [Tabela 35](Tabela-35.csv) · [Tabela 47](Tabela-47.csv)

Foram recontadas **87.318 requisições externas concluídas**, cada uma representando um envio com resposta regularmente encerrada e interpretável como objeto JSON, inclusive quando a condição associada foi depois executada novamente. Uma requisição é contada uma vez. Os 156.945 eventos atribuídos podem repetir o mesmo consumo compartilhado em condições distintas.

| Modelo | CostLink-KG | Comparadores | Total externo concluído |
| --- | ---: | ---: | ---: |
| Gemini | 8.833 | 12.946 | 21.779 |
| Nano | 8.557 | 12.979 | 21.536 |
| Qwen | 8.656 | 12.973 | 21.629 |
| Inkling | 9.421 | 12.953 | 22.374 |
| **Total** | **35.467** | **51.851** | **87.318** |

A reconciliação encontrou 88.959 recibos, dos quais 1.641 ficaram fora da contagem regular. Reservas desacompanhadas de recibo não contam como requisições concluídas. A Tabela 48 da dissertação pode apresentar somente os envios concluídos. [Tabela 48](Tabela-48.csv)

Em \(k=15\), grupos funcionais concentraram de 52,73% a 55,93% dos tokens atribuídos ao CostLink-KG. Com o nano, 855 serviços chegaram à seleção de grupo e 823 à extração de atributos, frente a pelo menos 857 e 839 para os demais modelos. De \(k=5\) a 25, os totais subiram de 2,62% a 3,15% no CostLink-KG e de 229,55% a 263,95% nos comparadores. A entrada representou 86,73% a 96,27% dos tokens totais em \(k=15\). [Tabela 49](Tabela-49.csv) · [Operações em todos os limites](consumo-etapas-todos-limites.csv)

| CostLink-KG × híbrida em k=15 | Razão de tokens | Excedente de tokens | Saldo de acertos | Tokens por acerto líquido |
| --- | ---: | ---: | ---: | ---: |
| Gemini | 6,52× | 39.931.628 | +82 | 486.971 |
| Nano | 6,52× | 36.752.471 | −13 | — |
| Qwen | 6,26× | 40.508.038 | +73 | 554.905 |
| Inkling | 6,63× | 42.280.484 | +54 | 782.972 |

O quociente usa o excedente de tokens e o saldo líquido positivo, com totais inteiros antes do arredondamento. Em 43 transições entre limites consecutivos com saldo positivo nos dois, a razão de consumo caiu em todas e o excedente de tokens por acerto líquido subiu em 41. Com nano, a híbrida em \(k=15\) e a semântica em \(k=20\) e 25 dominam as cinco condições do CostLink-KG, com mais acertos e menos tokens. Para Gemini, o CostLink-KG em \(k=10\) domina suas condições em \(k=15,20,25\). O arquivo de dominância compara condições com o mesmo modelo, exigindo ao menos um critério estritamente favorável. [Tabela 66](Tabela-66.csv) · [Dominância](dominancia.csv) · [Figura 35](Figura-35.csv)

## 7.8 — Síntese das questões de pesquisa

| Questão | Permanece sustentado | Interpretação a atualizar |
| --- | --- | --- |
| QP1 — Acerto final | O CostLink-KG favorece Gemini, Qwen e Inkling em toda a grade pareada. A vantagem frente à híbrida cai com \(k\). | O máximo é Gemini em \(k=10\). O nano é competitivo nos dois menores limites e perde cinco dos seus 15 contrastes. |
| QP2 — Recuperação | A falta de candidatos aceitáveis é a forma mais frequente de insucesso. O saldo de disponibilidade exclusiva tem maior magnitude em 56 contrastes. | Nano em \(k=15\) tem mais disponibilidade que a híbrida e menos acerto no subconjunto com disponibilidade comum. Leme teve listas idênticas na campanha definitiva. |
| QP3 — Etapas | Mais da metade dos insucessos se concentra nas quatro seleções iniciais em conjunto. | A classe do nano ainda gera perdas, sobretudo após aceitar hipóteses fora da rota. A decisão final é a maior categoria individual nesse modelo. Retirar a narrativa de códigos de classe inadmissíveis como resultado observado. |
| QP4 — Utilização | O CostLink-KG consome mais tokens em todos os contrastes. Grupos funcionais concentram a maior parcela do consumo. | Atualizar as razões, as condições dominadas e as exceções de crescimento dos tokens por acerto líquido. |

O resumo, o abstract e a conclusão podem preservar a caracterização do problema, o delineamento, a distinção entre recuperação e decisão e a vantagem observada em três modelos. Precisam atualizar o melhor resultado, as exceções do nano e a relação entre acerto e consumo. As concentrações de perda e consumo sustentam investigar a seleção inicial, o contexto enviado na seleção de grupos e a contribuição de operações específicas em estudos controlados. Os dados atuais avaliam métodos completos, com configurações e distribuição de serviços definidas. [Inventário de atualização](Passagens-a-atualizar.md)

## 7.9 — Ameaças à validade e alcance dos resultados

**Separação dos acervos.** A conferência não encontrou coincidências em identificadores de obra e serviço, hashes de documentos ou textos integrais normalizados. Entre 826 entradas reservadas com trecho-alvo identificável, 22 serviços compartilharam trechos com o desenvolvimento, correspondentes a 18 trechos distintos. A retirada preservou 840 serviços e 30 obras. Após o recálculo das 80 condições sobre as previsões arquivadas, os 60 contrastes mantiveram o sinal. A maior mudança foi de **0,71 p.p.**, no nano contra semântica em \(k=5\), de +9,28 a +8,57 p.p. [Tabela 67](Tabela-67.csv) · [80 condições na sensibilidade](sensibilidade-80-condicoes.csv) · [Separação dos acervos](separacao-dos-acervos.json)

**Desenho experimental.** A seleção intencional de obras, a concentração em INHI e INEL, os quatro modelos e o catálogo delimitam a generalização. Recortes pequenos e características associadas limitam interpretações por classe, origem, extensão e cardinalidade. A avaliação não separa os efeitos causais das enumerações, do filtro de conflitos, das operações intermediárias ou do processamento lexical. Os diagnósticos dependem da cobertura dos rastros, especialmente antes da filtragem e dos cortes.

O padrão de referência delimita o que é considerado acerto, disponibilidade e rota aceitável. Os serviços já estavam delimitados, e todos tinham pelo menos um código aceitável anotado. Avaliar a identificação automática em documentos completos e a rejeição de serviços sem correspondência exige outro desenho experimental. O indicador operacional mede uso dos modelos de linguagem. Latência de ponta a ponta, computação local, energia, custos financeiros totais e esforço de revisão profissional permanecem fora dessa medida.

**Limitações observadas e efeitos em aberto.** Persistem mudanças nas respostas com corpo idêntico, inclusive com os mesmos metadados de provedor e modelo. Houve variação residual nas listas lexicais e híbridas entre consultas arquivadas sob configurações comuns. Os dados não atribuem essa variação a empates da RRF. A configuração observada do Ollama tem janela de 4.096 tokens, mas a incidência individual do truncamento e seu efeito no acerto não foram determinados. O dicionário resumido conserva um rótulo, e a exposição a múltiplos rótulos foi quantificada sem isolar seu efeito causal.

**Reprodução.** A recontagem das métricas depende das entradas, do padrão de referência e das previsões. Os diagnósticos e indicadores adicionais usam o grafo congelado, os rastros e os recibos. Os identificadores da futura versão pública seguem pendentes. Os caminhos e os resumos SHA-256 na entrega identificam as fontes atualmente disponíveis. [Base individual](base-individual.csv.gz) · [Manifestos e fontes](fontes-manifestos-sha256.csv)
