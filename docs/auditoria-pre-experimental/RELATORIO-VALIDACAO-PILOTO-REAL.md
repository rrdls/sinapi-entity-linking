# Validação do piloto real do CostLink-KG

**Piloto interrompido e não aprovado.** A execução utilizou o commit público `ff14f87830ab009b065b9aae6b0f03dcf31abc7a`, após a validação offline das correções DC01–DC07. A conferência dos primeiros resultados encontrou dois falsos negativos no validador que as simulações não reproduziam. A execução foi interrompida para preservar o orçamento e as evidências. A campanha integral permanece suspensa. [Revisão executada](https://github.com/rrdls/sinapi-entity-linking/tree/ff14f87830ab009b065b9aae6b0f03dcf31abc7a) · [Fechamento das correções offline](RELATORIO-FECHAMENTO-DOUBLE-CHECK-FINAL.md)

## Execução e escopo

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

## Problemas observados no ambiente real

| Problema | Evidência | Consequência e correção a avaliar |
|---|---|---|
| Validação de HTTP auxiliar do Qdrant | `campaign_integrity.baseline_retrieval` trata todo evento HTTP do diário como parte de `query_points`. Em cinco condições rejeitadas, a consulta POST tinha seu identificador e sua resposta HTTP 200 completos. O diário também continha um GET HTTP 200 para metadados da coleção. O GET antecedia a busca e não tinha `qdrant_query_id`, como esperado para a consulta de metadados. | O gate rejeitou evidência válida de recuperação em Gemini nas três baselines e na híbrida com Nano e Inkling. Distinguir as consultas auxiliares de coleção das chamadas de recuperação, preservando a exigência de vínculo entre a consulta de pontos e sua resposta. |
| Representação dupla de grupo funcional | A resposta de classificação de grupo do Gemini e do Nano registrou o mesmo grupo em `groups[]` e no campo singular `group`. `_merge_functional_group_results` reuniu as duas indicações, registrou ambas e deduplicou a alternativa aceita. `campaign_integrity.validate_selection` leu somente `groups[]` ao conferir as indicações. | O gate rejeitou dez resultados funcionais, cinco limites de cada modelo, devido à decisão inicial compartilhada. Conferir as indicações segundo a mesma composição dos dois campos usada pelo processamento funcional, incluindo a operação de deduplicação. |
| Referências diagnósticas imprecisas | Em três respostas, referências foram preservadas, mas a sua forma não correspondia às alternativas disponibilizadas. Houve listas de vários códigos representadas como um único identificador e referências com um campo adicional vazio. No Qwen, duas indicações de atributo com valor nulo não tinham trecho associado. | O diagnóstico continua auditável e a seleção funcional deve ser preservada. A eventual revisão da interpretação dessas referências exige decisão do pesquisador. A qualidade diagnóstica precisa ser reavaliada após corrigir o gate. |

Ao identificar os falsos negativos, foi sinalizado apenas o processo executor principal. A parada compartilhada conteve novas admissões. As 56 reservas correspondem a 56 respostas persistidas com término `stop`. Não restou envio físico indeterminado, não houve repetição de uma resposta funcional e não foi feita retomada paga. Os registros existentes permitem reproduzir offline os dois falsos negativos, sem solicitar novamente as respostas preservadas.

## Diagnósticos e telemetria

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

## Custos e conciliação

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

## Cruzamentos científicos

| Questão | Verificação no piloto interrompido |
|---|---|
| Q01 | O pareamento com o padrão de Lins foi demonstrado. Os 35 resultados funcionais gravados não constituem a matriz necessária para uma comparação global. |
| Q02 | A comparação k = 5→10 foi demonstrada em Inkling/CostLink-KG. O código selecionado mudou de 97599 para 105555, com os dois aceitos pelo padrão de referência. |
| Q03 | Foram preservados acertos, uma abstenção e registros da falha causada pela parada. Indicações inadmissíveis e outros desfechos raros foram testados offline. |
| Q04 | A presença e as posições das opções aceitáveis puderam ser reconstruídas. Para Inkling/CostLink-KG, 105555 ocupava a primeira posição e 97599 a segunda nos limites comparados. |
| Q05 | A conservação dos códigos, da ordem e das pontuações pode ser conferida nas ocorrências e nos corpos enviados, inclusive no exemplo Inkling. |
| Q06 | As requisições correspondentes permitiram confrontar lista ordenada, entrada, esquema, instruções e corpo integral, separadamente da decisão produzida. |
| Q07 | A mudança de seleção com opções preservadas não estabelece causa. O delineamento continua descritivo. |
| Q08 | O rastro permite seguir as rotas do componente de iluminação à lista. Não ocorreu perda da última rota no exemplo validado. |
| Q09 | A seleção duplicada de grupo no Gemini e no Nano deixou distintas as indicações, a alternativa aceita e a deduplicação. O falso negativo ocorreu no gate. |
| Q10 | Consultas, ocorrência, ramificação e consolidação foram ligadas nos rastros observados. O GET auxiliar do Qdrant foi identificado por sua finalidade. |
| Q11 | As evidências textuais e a origem declarada dos atributos puderam ser examinadas. A declaração de origem é revisável a partir do texto original. |
| Q12 | Pontuação, deduplicação e cortes foram preservados. O recorte de um serviço não exerceu todas as causas de exclusão previstas. |
| Q13 | A estrutura registra mapas e consultas para confrontar correções. Os casos de correção dimensional continuam cobertos pela simulação. |
| Q14 | Em Inkling, k = 10, CostLink-KG e híbrida recuperaram 105555 e acertaram. A composição ocupou, respectivamente, a primeira e a segunda posição. |
| Q15 | Os corpos desse par preservam as descrições, metadados e informações apresentadas para a composição vencedora. A baseline incluiu alternativas relativas a outros itens de segurança contra incêndio. |
| Q16 | As 56 respostas preservaram diagnóstico. As razões puderam ser lidas e relacionadas à oferta e à entrada, com os limites substantivos descritos acima. |
| Q17 | Posições e pontuações estão arquivadas. Não houve escolha incorreta admissível entre os 35 resultados funcionais gravados. |
| Q18 | Houve registros reais para as três baselines, com embedding quando aplicável, consulta Qdrant e lista apresentada. A validação de metadados auxiliares precisa ser corrigida. |
| Q19 | A lista fusionada foi observável. Os rankings separados internos da RRF continuam fora da interface. |
| Q20 | A comparação de listas entre métodos e modelos é possível onde existem condições comuns. A interrupção impediu completar esses pares. |
| Q21 | Digest, dimensão e janela efetiva de 4.096 foram conferidos. O processo ativo não revela, por si só, o truncamento de cada entrada. |
| Q22 | Os vínculos com origem, obra e classe foram preservados. A execução alcançou somente Lins, um memorial na classe INEL. |
| Q23 | O A02 e as métricas intermediárias permanecem deriváveis pelo grafo, seleção e atributos. Não se estimaram taxas com um serviço. |
| Q24 | As 56 gerações, os custos e os saldos foram conciliados. O caso Inkling ilustra a separação entre consumo físico e atribuído. |
| Q25 | Foram medidos tempo de parede, memória, armazenamento e telemetria de cache. A matriz interrompida limita a projeção. |
| Q26 | Modelo e provedor retornados foram preservados para os quatro modelos. A rota de cada tentativa pode ser juntada ao recibo. |
| Q27 | A parada, as reservas e as respostas persistidas foram reconciliadas. Não houve envio indeterminado nem tentativa física repetida. |

## Operação, backup e projeção

O piloto levou **114,15 segundos** de parede, incluindo a conferência inicial e a finalização. A soma de RSS observada dos processos teve pico de aproximadamente **3,85 GiB**, podendo contar páginas compartilhadas mais de uma vez. O diretório encerrado tinha **1.061 arquivos**, aproximadamente **336,65 MB** de conteúdo, dos quais **19,79 MB** foram adicionados após a pré-checagem. O backup local em segundo volume foi restaurado e conferido por SHA-256 arquivo a arquivo. O arquivo de backup tem **337.868.800 bytes**, SHA-256 `8f103208800146639d547e6bdaf83cb0b6455fed6ac8f577d065c0061f7d9438`. O backup não foi publicado.

Como exercício de escala, aplicar o custo médio observado nas 56 gerações a **87.349 requisições**, total de requisições externas concluídas na campanha histórica, produziria cerca de **US$ 77,18**. Aplicar o crescimento observado por geração ao mesmo volume, mais o custo fixo de armazenamento da pré-checagem, produziria aproximadamente **31 GB**. Uma projeção alternativa do crescimento por arquivo de resultado, aplicando a razão observada nos 40 arquivos ao conjunto de 68.960 resultados, produziria cerca de **34 GB**. São cenários aritméticos, sem intervalo de confiança e sem valor de autorização financeira. A execução foi interrompida no primeiro serviço, e a mistura de modelos, valores de k, ramificações, diagnósticos e cache não representa a campanha integral. Um piloto completo e íntegro é necessário para refazer essas projeções com a composição autorizada e dimensionar cópias, espaço temporário e folga de operação.

## Parecer

A revisão **não está pronta para a campanha definitiva**. É necessário corrigir as duas rejeições indevidas do validador e confirmar, offline, os casos com a recuperação real do Qdrant e os campos `groups[]` e `group` na mesma resposta. O próprio material coletado fornece contraexemplos para esses testes. Também é necessário completar a validação da cobertura diagnóstica e da operação nas condições que não chegaram a ser processadas. O saldo foi preservado acima da margem autorizada. Nenhuma inferência adicional, retomada ou promoção ao escopo integral foi realizada.
