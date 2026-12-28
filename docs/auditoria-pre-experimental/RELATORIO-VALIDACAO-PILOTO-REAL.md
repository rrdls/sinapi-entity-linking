# Validação do piloto real do CostLink-KG

**Piloto concluído com 160 de 160 resultados.** A execução inicial e a retomada totalizaram 202 chamadas físicas, com custo conciliado de **US$ 0,221285574** e saldo final de **US$ 2,874359070**. A campanha integral permanece suspensa.

## Primeira execução, antes da retomada

A primeira execução utilizou o commit público `ff14f87830ab009b065b9aae6b0f03dcf31abc7a`. A conferência dos primeiros resultados identificou dois falsos negativos no validador que as simulações ainda não haviam reproduzido. O piloto foi interrompido para preservar o orçamento e as evidências. Os dados desta etapa estão separados dos resultados acumulados da retomada. [Revisão executada](https://github.com/rrdls/sinapi-entity-linking/tree/ff14f87830ab009b065b9aae6b0f03dcf31abc7a) · [Fechamento dos falsos negativos](RELATORIO-FECHAMENTO-FALSOS-NEGATIVOS-PILOTO.md)

### Execução e escopo

O diretório foi congelado como piloto de dois serviços, 80 condições e 160 resultados, com os quatro modelos, quatro métodos e cinco valores de k. Os serviços previstos foram iluminação de emergência em memorial de Lins (`ind-lins-escola-mem-S18-U01`, classe INEL) e luva PVC soldável com rosca em quantitativo de Parnaíba (`indep-parnaiba-joaz-rabelo-quant-hidro-af-16`, classe INHI). A execução chegou apenas ao serviço de Lins.

A pré-checagem identificou os insumos da publicação definitiva, os 80 manifestos com 862 serviços cada, o grafo e a coleção congelados. O escopo persistido limitou a execução ao piloto e registrou quatro processos com um trabalhador por modelo, teto de US$ 2,00, piso de crédito de US$ 1,10 e margem local de 8 GiB. O backup da pré-checagem foi conferido em volume separado, e a restauração de controle reproduziu os 160 resultados do piloto sintético.

| Modelo | Resultados funcionais gravados | Arquivos de erro após a interrupção | Resultados aceitos pelo gate parcial | Resultados funcionais rejeitados pelo gate |
|---|---:|---:|---:|---:|
| Gemini 3.1 Flash-Lite | 16 | 0 | 8 | 8 |
| GPT-5.4 nano | 9 | 0 | 3 | 6 |
| Qwen3.8-Flash | 0 | 5 | 0 | 0 |
| Inkling 2 Mini | 10 | 0 | 9 | 1 |
| **Total** | **35** | **5** | **20** | **15** |

Os 35 resultados funcionais contêm 34 acertos e uma abstenção segundo o padrão de referência. Essas contagens descrevem somente os resultados gravados de Lins. Os cinco arquivos de erro do Qwen correspondem a variantes do mesmo serviço cujo diário ficou incompleto durante a parada. O rastro contém respostas já persistidas para etapas desse processamento. Não houve inferência para o serviço de Parnaíba. O validador independente recusou a aprovação global por ausência de resultados do lote. A conferência das chaves já gravadas identificou, separadamente, os falsos negativos abaixo.

### Problemas observados no ambiente real

| Problema | Evidência | Consequência e correção a avaliar |
|---|---|---|
| Validação de HTTP auxiliar do Qdrant | `campaign_integrity.baseline_retrieval` trata todo evento HTTP do diário como parte de `query_points`. Em cinco condições rejeitadas, a consulta POST tinha seu identificador e sua resposta HTTP 200 completos. O diário também continha um GET HTTP 200 para metadados da coleção. O GET antecedia a busca e não tinha `qdrant_query_id`, como esperado para a consulta de metadados. | O gate rejeitou evidência válida de recuperação em Gemini nas três baselines e na híbrida com Nano e Inkling. Distinguir as consultas auxiliares de coleção das chamadas de recuperação, preservando a exigência de vínculo entre a consulta de pontos e sua resposta. |
| Representação dupla de grupo funcional | A resposta de classificação de grupo do Gemini e do Nano registrou o mesmo grupo em `groups[]` e no campo singular `group`. `_merge_functional_group_results` reuniu as duas indicações, registrou ambas e deduplicou a alternativa aceita. `campaign_integrity.validate_selection` leu somente `groups[]` ao conferir as indicações. | O gate rejeitou dez resultados funcionais, cinco limites de cada modelo, devido à decisão inicial compartilhada. Conferir as indicações segundo a mesma composição dos dois campos usada pelo processamento funcional, incluindo a operação de deduplicação. |
| Referências diagnósticas imprecisas | Em três respostas, referências foram preservadas, mas a sua forma não correspondia às alternativas disponibilizadas. Houve listas de vários códigos representadas como um único identificador e referências com um campo adicional vazio. No Qwen, duas indicações de atributo com valor nulo não tinham trecho associado. | O diagnóstico continua auditável e a seleção funcional deve ser preservada. A eventual revisão da interpretação dessas referências exige decisão do pesquisador. A qualidade diagnóstica precisa ser reavaliada após corrigir o gate. |

Ao identificar os falsos negativos, foi sinalizado apenas o processo executor principal. A parada compartilhada conteve novas admissões. As 56 reservas correspondem a 56 respostas persistidas com término `stop`. Não restou envio físico indeterminado, não houve repetição de uma resposta funcional e não foi feita retomada paga. Os registros existentes permitem reproduzir offline os dois falsos negativos, sem solicitar novamente as respostas preservadas.

### Diagnósticos e telemetria

A tabela informa **diagnósticos formalmente válidos no corpo original / respostas interpretáveis**, com chamadas compartilhadas contadas uma vez. As 56 respostas continham diagnóstico e passaram na interpretação funcional. As 52 respostas das etapas de seleção contêm justificativa geral não vazia. A etapa de atributos usa evidências estruturadas em vez desse campo de justificativa.

| Etapa | Gemini | Nano | Qwen | Inkling |
|---|---:|---:|---:|---:|
| Classe SINAPI | 1/1 | 1/1 | 1/1 | 1/1 |
| Grupo funcional | 1/1 | 1/1 | 1/1 | 1/1 |
| Caderno técnico | 1/1 | 1/1 | 1/1 | 1/1 |
| Componente normalizado | 1/1 | 1/1 | 1/1 | 1/1 |
| Atributos | 1/1 | 1/1 | 1/1 | 1/1 |
| Decisão final CostLink-KG | 5/5 | 5/5 | 1/1 | 5/5 |
| Decisão final nas baselines | 11/11 | 4/4 | — | 5/5 |
| **Total observado** | **21/21** | **14/14** | **6/6** | **15/15** |

A classificação extraída do rastro marcou 55/56 como formalmente válidos. A diferença é uma resposta Qwen de atributos formalmente aceita pelo esquema, com duas indicações nulas sem evidência nos controles semânticos. O limiar de 95% foi superado no recorte disponível, mas a interrupção impede uma aprovação de cobertura para os dois serviços, os quatro métodos e as etapas previstas.

Foram contadas 432 ocorrências de alternativas ofertadas nas etapas de seleção avaliáveis. Em 190 houve avaliação individualizada segundo o registro, enquanto 242 permaneceram sem avaliação individualizada. Das 241 referências declaradas, 234 correspondiam a identificadores oferecidos. Dos 160 trechos ou referências textuais declarados, 18 foram localizados textualmente na unidade de entrada após normalização. Uma referência também pode apontar a descrição de uma composição ou outra informação efetivamente apresentada. A não localização na entrada não prova que o elemento esteja ausente do prompt. A revisão substantiva distinguiu citações, paráfrases, informações de candidatos e afirmações sem suporte explícito.

Por exemplo, a entrada de Lins especifica a função de iluminação de emergência e não detalha refletores, número de lâmpadas ou autonomia. Para k = 10, Inkling explicitou que as duas composições da lista CostLink-KG eram tecnicamente compatíveis e preferiu o bloco autônomo. A justificativa do Nano em k = 15 menciona a ausência de suporte para 30 LEDs na alternativa preterida, mas essa ausência tampouco demonstra dois refletores na alternativa selecionada. O diagnóstico é útil para reconstituir a preferência declarada, preservada a distinção entre justificativa do modelo e evidência técnica da entrada.

As 56 respostas informaram tokens de entrada, saída e total. Os campos de raciocínio apresentaram soma observada de 14.698 tokens, contidos na saída, e nove respostas informaram leitura positiva de cache. Não houve resposta truncada, recusa ou JSON tecnicamente inválido entre os recibos desta execução. A API registrou o mesmo identificador de modelo solicitado nos 56 casos. Os provedores reportados foram Google AI Studio e Google para Gemini, OpenAI para Nano, Alibaba para Qwen e PrimeIntellect e DeepInfra para Inkling. O processo local do codificador reportou `qwen3-embedding:4b` com janela de **4.096 tokens** e o digest congelado. A coleção reportou vetores densos de **1.024 dimensões**. Esse registro de janela é uma observação do processo ativo. Isoladamente, não demonstra ausência de truncamento de cada unidade textual.

### Custos e conciliação

As 56 gerações registradas foram consultadas pelo endpoint de metadados do OpenRouter. Todos os identificadores foram confirmados, com custo disponível. A soma desses metadados coincide com a diferença entre os saldos consultados após a atualização do provedor. Quatro valores individuais diferiram do recibo apenas em precisão decimal. A diferença acumulada entre as duas fontes foi de aproximadamente US$ 0,00000000217. [Metadados de geração do OpenRouter](https://www.openrouter.ai/docs/api/api-reference/generations/get-request-%26-usage-metadata-for-a-generation)

| Grandeza | Valor |
|---|---:|
| Saldo inicial confirmado | US$ 3,095644644 |
| Capacidade inicial com a margem exigida | US$ 1,995644644 |
| Custo efetivo conciliado | **US$ 0,049483072** |
| Saldo remanescente confirmado | **US$ 3,046161572** |

A tabela separa as tentativas físicas por método. Os custos por célula são somas dos recibos, antes do arredondamento dos metadados da conta. Os hífens representam métodos ainda não executados naquele modelo.

| Modelo | Chamadas físicas | Tokens totais | CostLink-KG | Híbrida | Semântica | Lexical | Total em US$ |
|---|---:|---:|---:|---:|---:|---:|---:|
| Gemini | 21 | 127.470 | 0,007065329 | 0,006391750 | 0,006886500 | 0,000795625 | 0,021139204 |
| Nano | 14 | 78.008 | 0,007748030 | 0,004268625 | — | — | 0,012016655 |
| Qwen | 6 | 41.514 | 0,008247900 | — | — | — | 0,008247900 |
| Inkling | 15 | 94.794 | 0,004962683 | 0,003116633 | — | — | 0,008079315 |
| **Total** | **56** | **341.786** | **0,028023942** | **0,013777008** | **0,006886500** | **0,000795625** | **0,049483074** |

| Etapa | Custo em US$ |
|---|---:|
| Classe SINAPI | 0,005032496 |
| Grupo funcional | 0,007690123 |
| Caderno técnico | 0,002522350 |
| Componente normalizado | 0,003515558 |
| Atributos | 0,001311550 |
| Decisão final CostLink-KG | 0,007951865 |
| Decisão final nas baselines | 0,021459133 |

A cobrança física conta cada geração uma vez. Na apuração por condição, as etapas compartilhadas são atribuídas a cada limite que efetivamente usou o resultado, de acordo com a Seção 6.5.4. No exemplo Inkling/CostLink-KG, cinco respostas iniciais foram usadas pelos cinco limites concluídos. As cinco decisões finais completaram dez chamadas físicas, com seis chamadas atribuídas a cada condição. A matriz parcial não sustenta médias financeiras representativas por método ou por serviço.

### Operação e backup da primeira execução

O piloto levou **114,15 segundos** de parede, incluindo a conferência inicial e a finalização. A soma de RSS observada dos processos teve pico de aproximadamente **3,85 GiB**, podendo contar páginas compartilhadas mais de uma vez. O diretório encerrado tinha **1.061 arquivos**, aproximadamente **336,65 MB** de conteúdo, dos quais **19,79 MB** foram adicionados após a pré-checagem. O backup local em segundo volume foi restaurado e conferido por SHA-256 arquivo a arquivo. O arquivo de backup tem **337.868.800 bytes**, SHA-256 `8f103208800146639d547e6bdaf83cb0b6455fed6ac8f577d065c0061f7d9438`. O backup não foi publicado.

Os dois falsos negativos foram reproduzidos a partir dos próprios registros arquivados e corrigidos antes de retomar o piloto. A análise acumulada usa as mesmas condições e o mesmo identificador de campanha.

## Retomada e resultado acumulado

A revisão `d817671e78a07971c980ac7d372d4713ad7d5482` retomou o mesmo diretório, com os mesmos dois serviços e as mesmas 80 condições. Foram concluídos 40 resultados do CostLink-KG e 40 de cada baseline. Cada modelo produziu 40 resultados. O validador independente conferiu o lote restaurado com os registros brutos. O estado geral do executor continua registrando a campanha integral como incompleta, conforme o escopo autorizado do piloto. A opção `--output` do validador falhou ao serializar valores monetários do tipo `Decimal` depois da conferência das evidências. A execução offline pela saída padrão concluiu a validação e preservou os valores monetários em texto no JSON.

Os 35 resultados funcionais anteriores tiveram a identidade e os hashes preservados. Os cinco resultados interrompidos do Qwen foram concluídos a partir das seis respostas previamente registradas, mais quatro decisões finais que ainda precisavam ser solicitadas. Os cinco rastros interrompidos foram arquivados com o sufixo `.retomada`. Os 80 manifestos, as 56 tentativas físicas iniciais e o congelamento mantiveram os mesmos hashes. A reconstituição dos vínculos confirmou uma única tentativa física por chamada lógica nesse piloto. Não houve envios indeterminados nem duplicações indevidas.

Em Lins, houve 76 acertos e quatro abstenções da baseline semântica em k = 5, uma por modelo. Em Parnaíba, houve 80 abstenções. Nas 84 abstenções a lista tinha candidatos, mas nenhum pertencia à referência. O piloto não produziu seleção incorreta admissível, indicação inadmissível ou lista vazia. As distinções foram cobertas offline. O acerto nos dois serviços é descritivo e não integra o critério para alterar o método.

### Conciliação financeira e consumo

Os metadados do OpenRouter confirmaram os 202 identificadores e os respectivos custos. Os 56 registros consultados na primeira execução foram conciliados com 146 da retomada. O débito acumulado de US$ 0,221285574 corresponde exatamente à variação do crédito. A soma dos recibos locais foi de US$ 0,221285584. A diferença de US$ 0,000000010 decorre da precisão registrada pelas duas fontes. [Consulta de gerações](https://openrouter.ai/docs/api/api-reference/generations/get-request-%26-usage-metadata-for-a-generation) · [Consulta de crédito](https://openrouter.ai/docs/api/api-reference/credits/get-remaining-credits)

| Grandeza | Valor |
|---|---:|
| Saldo antes da primeira execução | US$ 3,095644644 |
| Custo da primeira execução | US$ 0,049483072 |
| Saldo antes da retomada | US$ 3,046161572 |
| Custo da retomada | US$ 0,171802502 |
| **Custo acumulado conciliado** | **US$ 0,221285574** |
| **Saldo final confirmado** | **US$ 2,874359070** |

| Modelo | Chamadas físicas | Tokens totais | Custo nos recibos, US$ |
|---|---:|---:|---:|
| Gemini | 50 | 377.793 | 0,059031813 |
| Nano | 51 | 397.241 | 0,058829660 |
| Qwen | 50 | 410.647 | 0,071375098 |
| Inkling | 51 | 426.883 | 0,032049014 |
| **Total** | **202** | **1.612.564** | **0,221285584** |

O CostLink-KG consumiu cerca de US$ 0,082600 nos recibos, a híbrida US$ 0,045350, a semântica US$ 0,046123 e a lexical US$ 0,047213. Somando as etapas físicas, a seleção de grupos funcionais correspondeu a US$ 0,029728. A decisão final do CostLink-KG correspondeu a US$ 0,023457, e as decisões finais das três baselines, a US$ 0,138686. Os 202 recibos informaram entrada, saída e total, com 78.471 tokens de raciocínio incluídos na saída. Houve 37 leituras positivas de cache. O consumo atribuído às condições totalizou 370 chamadas e 3.538.508 tokens, considerando o compartilhamento previsto na Seção 6.5.4.

### Cobertura e qualidade dos diagnósticos

Todas as 202 respostas físicas tinham diagnóstico. A conformidade com o esquema foi de **201/202 (99,50%)**. A checagem operacional que também considera a correspondência entre indicações de atributos e suas evidências marcou **197/202 (97,52%)**. Os dois indicadores superaram a referência de 95%. Quatro respostas da etapa de atributos apresentaram inconsistência de vinculação entre indicação e evidência. Um diagnóstico da decisão final do Qwen em Lins usou `evidências` no lugar de `evidencias`. A resposta funcional foi preservada e a ocorrência ficou registrada, sem repetição. As 192 respostas de seleção continham justificativa geral não vazia.

| Etapa | Gemini | Nano | Qwen | Inkling |
|---|---:|---:|---:|---:|
| Classe SINAPI | 2/2 | 2/2 | 2/2 | 2/2 |
| Grupo funcional | 2/2 | 2/2 | 2/2 | 2/2 |
| Caderno técnico | 2/2 | 2/2 | 2/2 | 2/2 |
| Componente normalizado | 2/2 | 2/2 | 2/2 | 2/2 |
| Atributos | 2/2 | 3/3 | 2/2 | 3/3 |
| Decisão final CostLink-KG | 10/10 | 10/10 | 9/10 | 10/10 |
| Decisão final nas baselines | 30/30 | 30/30 | 30/30 | 30/30 |

A tabela usa conformidade com o esquema por resposta física. Das 988 referências diagnósticas declaradas, 951 apontavam para alternativas admissíveis. Houve 22 respostas com referências inconsistentes. Das 2.314 ocorrências de alternativas oferecidas, 726 receberam motivo em um grupo com mais de uma referência admissível, 123 receberam apenas motivo individual e 1.465 ficaram sem avaliação individualizada no registro. As contagens se referem a ocorrências por chamada. Uma alternativa oferecida novamente é contada novamente.

Entre 735 trechos declarados, a busca literal normalizada encontrou 54 no serviço-alvo, nove exclusivamente no contexto documental, 162 nos dados das composições e 16 em outras informações do prompt. Foram classificados 494 trechos sem coincidência literal. A localização deu prioridade ao serviço-alvo quando o mesmo trecho aparecia no contexto. Os resultados medem localizabilidade, e a leitura técnica dos exemplos separa paráfrases, menções não localizadas e afirmações cujo alcance excede as evidências.

No exemplo de Lins com Inkling/CostLink-KG, as composições aceitáveis 105555 e 97599 mantiveram a primeira e a segunda posição entre k = 5 e k = 10. Os corpos efetivamente enviados tiveram o mesmo hash. A seleção mudou de 97599 para 105555, ambas vinculadas corretamente pelo padrão de referência. Em k = 10, a híbrida também acertou 105555, que ocupava sua segunda posição. Já a baseline semântica com Gemini passou de uma abstenção sem candidato aceitável em k = 5 para o acerto de 97599 em k = 10, quando o código passou a constar da lista.

Em Parnaíba, o código aceitável 89374 corresponde a luva com bucha de latão, de PVC soldável, DN 20 mm × 1/2 pol. A unidade textual informa luva soldável com rosca nessa dimensão. Nos quatro modelos do CostLink-KG, a rota de 89374 foi preservada até o caderno técnico e perdida na seleção do componente. Nos exemplos Gemini e Inkling, a alternativa **LUVA COM BUCHA DE LATÃO** estava disponível e ficou ausente da lista aceita. Gemini vinculou textualmente o serviço a **LUVA COM ROSCA** e deixou a alternativa da referência sem uma avaliação individualizada. Inkling também aceitou **LUVA** e citou a falta de menção à bucha de latão, em uma avaliação que agrupava três alternativas distintas e que o próprio modelo marcou como não individualizada. Essa falta de menção é verificável no serviço-alvo. A escolha técnica declarada e a correspondência com o padrão de referência permanecem distinguíveis.

Na decisão final de Parnaíba em k = 15, Qwen apontou a composição 89385, de 25 mm × 3/4 pol., como alternativa dimensionalmente incompatível. A justificativa geral cita o código e a dimensão, embora o campo estruturado de referências tenha ficado vazio. O Nano agrupou quatro códigos em uma referência única, em vez de usar uma referência por alternativa. A distinção que declarou entre luva simples e luva com rosca é examinável nas descrições, mas a referência agrupada não corresponde a um identificador do esquema. Esses exemplos separam pertinência técnica de conformidade formal.

O Inkling concluiu que faltava no grafo um candidato de 20 mm com rosca. A evidência da decisão sustenta a ausência de um candidato aceitável na lista que o modelo recebeu. A reconstrução do grafo mostra que 89374 estava no catálogo e deixou de ser alcançado naquela execução. A formulação sobre o grafo inteiro ultrapassa o suporte observável da justificativa. Expressões como “luva soldável de PVC com rosca” em relação a “Luva soldável c/ rosca” ilustram paráfrases reconhecíveis na leitura técnica, independentemente da contagem de coincidências literais.

### Conferência acumulada dos 27 questionamentos

| Questão | Evidência do piloto e limite |
|---|---|
| Q01 | O vínculo por serviço, método, modelo e limite sustenta o cruzamento com a referência. O piloto confere o procedimento em dois serviços. |
| Q02 | As transições são calculáveis. O ganho de Gemini na baseline semântica em Lins entre k = 5 e k = 10 acompanhou a primeira aparição de 97599. |
| Q03 | O cruzamento com as listas distingue os desfechos funcionais. Casos raros, como indicação inadmissível e falha técnica, também têm cobertura na suíte offline. |
| Q04 | As posições são reconstituíveis. No exemplo Inkling/CostLink-KG em Lins, 105555 e 97599 mantiveram as posições 1 e 2. |
| Q05 | Ordem, pontuação, cortes e listas são comparáveis por limite. Os códigos ordenados permaneceram iguais no par Inkling analisado. |
| Q06 | Os corpos efetivamente enviados permitem verificar entradas, instruções, esquema e listas. O par Inkling em Lins teve o mesmo hash. |
| Q07 | As diferenças entre recuperação e decisão são observáveis. A atribuição de causas exigiria outro delineamento. |
| Q08 | O cruzamento com o grafo arquivado identificou a rota de 89374 e a perda na seleção de componente em Parnaíba. |
| Q09 | Oferta, indicação, aceitação e deduplicação estão separadas. Gemini e Inkling receberam a alternativa da referência em Parnaíba. |
| Q10 | Consultas, resultados, ramificações, ocorrências e candidatos apresentados podem ser ligados ao mesmo processamento. |
| Q11 | O diagnóstico de atributos informa valor, trecho e origem declarada. A ligação ao serviço-alvo e ao contexto é verificável no texto. |
| Q12 | Os rastros registram pontuação, regras de exclusão, deduplicação e limites. Os dois serviços exercitam apenas parte das combinações possíveis. |
| Q13 | É possível confrontar atributos e buscas anteriores e posteriores à correção dimensional. As situações ausentes do piloto foram exercitadas em simulação. |
| Q14 | Disponibilidade e acertos comuns ou exclusivos são verificáveis pelo pareamento. Em Lins, Inkling/CostLink-KG e híbrida acertaram 105555 em k = 10. |
| Q15 | Os campos apresentados para uma composição são comparáveis, incluindo descrição, subitens, atributos e posição. |
| Q16 | A resposta original, a validade formal e a pertinência técnica das justificativas são verificáveis separadamente. |
| Q17 | É possível relacionar posição e pontuação ao desfecho observado. Esse recorte é insuficiente para estimar seu efeito isolado. |
| Q18 | As três baselines preservaram a consulta, os pontos, a conversão e a lista final. Os metadados da coleção são validados separadamente. |
| Q19 | O ranking fundido está disponível. A interface não informa os rankings preliminares internos da RRF. |
| Q20 | As listas e decisões podem ser pareadas entre métodos, modelos e limites nos dois serviços. |
| Q21 | A janela do codificador, seu digest e a dimensão da coleção foram observados. Os indicadores de truncamento são limitados à telemetria disponível. |
| Q22 | Lins e Parnaíba demonstram os cruzamentos por obra, origem e classe. O piloto não representa a distribuição das 30 obras. |
| Q23 | O padrão A02, os registros intermediários e o grafo arquivado sustentam os diagnósticos por etapa e os cruzamentos de atributos. |
| Q24 | Recibos e metadados do OpenRouter sustentam a conciliação e a distinção entre consumo físico e atribuído. |
| Q25 | Tempo, memória, cache, armazenamento e tempo de validação foram medidos para dimensionar a operação. |
| Q26 | Provedor e modelo retornados estão associados a cada tentativa física. |
| Q27 | A retomada preservou a campanha, as tentativas físicas e os vínculos de reutilização, que foram conferidos com o backup. |

### Infraestrutura, backup e projeção

A retomada levou 668,03 segundos de parede. As duas execuções somaram 782,18 segundos, incluindo pré-checagens e finalizações. O pico de RSS agregado observado na retomada foi de 3,92 GiB. Páginas compartilhadas podem ter sido contadas mais de uma vez. Na apuração final, os diários associados aos resultados continham 120 POSTs de recuperação do Qdrant e 17 GETs auxiliares de metadados, todos HTTP 200. O grafo, a coleção e o codificador corresponderam ao congelamento. A janela efetiva observada do codificador foi de 4.096 tokens, com dimensão de 1.024 para os vetores densos. As 15 respostas HTTP do codificador ligadas aos resultados trouxeram contagens de 3 a 129 tokens processados e omitiram um indicador explícito de truncamento. No OpenRouter, as 202 respostas terminaram com `stop`, sem recusa ou truncamento registrado.

Os recibos preservaram os identificadores exatos de modelo solicitados. Gemini foi atendido por Google AI Studio e Google, Nano por OpenAI, Qwen por Alibaba e Inkling por PrimeIntellect, DeepInfra e Chutes. A variação de provedor é observável por tentativa.

O backup final foi salvo em segundo volume e restaurado em diretório separado. Os 3.795 arquivos somaram 377.223.481 bytes e foram comparados por SHA-256. O backup de 380.907.520 bytes tem SHA-256 `7231759cc68262480b6e35f0e36f482bc7dcf06805994e849ee91c643b4eeb64`. A gravação levou 33,59 segundos, a restauração com conferência dos arquivos levou 12,37 segundos e a validação independente do conteúdo restaurado levou 8,15 segundos. Os registros brutos e os backups foram mantidos no projeto e no volume de cópia, respectivamente.

Projetar o custo médio dos dois serviços para 862 produz **US$ 95,37**. Aplicar o custo médio por geração às 87.349 requisições externas concluídas na campanha anterior produz **US$ 95,69**. Projetar os aproximadamente 60,36 MB acrescentados ao congelamento na razão de 2 para 862 serviços produz **26,33 GB** por cópia, incluindo os insumos fixos. A unidade utilizada para o backup do piloto tinha cerca de 9,4 GiB livres na conferência final. Será preciso espaço adicional no volume de backup para a escala projetada. Os cenários são lineares, sem intervalo de confiança. A distribuição de serviços, ramificações, cache, preços e retentativas pode alterar o consumo real.

**Parecer.** O piloto passou pela validação técnica. Os artefatos observados sustentam os cruzamentos científicos prioritários. A qualidade substantiva varia entre as respostas e deve ser avaliada separadamente da cobertura formal. A autorização da campanha integral ainda requer revisão do pesquisador, orçamento e capacidade de backup compatíveis com sua escala. A execução integral permanece suspensa.
