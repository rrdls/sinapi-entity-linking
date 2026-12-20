# Mapeamento sistemático sobre associação a itens individuais de bases de custos

## Objetivo e procedimentos

O mapeamento identificou e analisou métodos computacionais que utilizam informações textuais sobre serviços, materiais ou componentes da construção civil para recuperar, ordenar ou selecionar itens individuais de bases de custos. Foram examinados a tarefa de associação, os métodos, a avaliação e as limitações relatadas.

A busca bibliográfica abrangeu Scopus, Web of Science Core Collection, IEEE Xplore e ACM Digital Library. Foi complementada pelas indicações da matriz exploratória e da identificação de trabalhos de controle. As expressões foram desenvolvidas a partir dos conceitos do mapeamento e da terminologia da literatura, com apoio de buscas exploratórias e trabalhos de controle. O corte de publicação foi 18 de dezembro de 2026, sem limite inferior de data ou restrição de idioma na elegibilidade. O protocolo apresenta as expressões, os campos pesquisados, as três rotas da busca e os critérios de elegibilidade. O manifesto identifica as consultas e os registros de cada fonte.

O levantamento bibliográfico foi desenvolvido ao longo da pesquisa, incluindo atividades exploratórias de identificação e análise da literatura. Sua última atualização foi realizada em 19 de dezembro de 2026, mediante consultas sistemáticas às quatro bases bibliográficas. Os resultados apresentados neste relatório correspondem à consolidação desse levantamento.

## Identificação e seleção

| Fonte | Consultas | Ocorrências por consulta | Total bruto |
| --- | ---: | --- | ---: |
| Scopus | 1 | 161 | 161 |
| Web of Science Core Collection | 1 | 97 | 97 |
| IEEE Xplore | 6 | 14, 30, 5, 11, 1 e 2 | 63 |
| ACM Digital Library | 5 | 3, 1, 4, 0 e 1 | 9 |
| **Bases bibliográficas** | **13** | | **330** |
| Matriz exploratória | | | 19 |
| Pesquisa complementar de trabalhos de controle | | | 2 |
| **Total** | | | **351** |

As consultas IEEE e ACM recuperaram, respectivamente, 61 e 8 identificadores distintos dentro de suas próprias bases. Após a deduplicação das 351 entradas, restaram 245 registros, com preservação da origem de cada ocorrência e das decisões de identidade. Foram recuperados pelas bases 8 dos 12 trabalhos de controle. Essa proporção descreve a recuperação observada no conjunto de calibração.

| Etapa | Contagem |
| --- | ---: |
| Ocorrências e indicações identificadas | 351 |
| Ocorrências removidas pela deduplicação | 106 |
| Registros triados por título, resumo e palavras-chave | 245 |
| Excluídos na triagem inicial | 188 |
| Encaminhados para recuperação do texto integral | 57 |
| Selecionados na triagem | 11 |
| Encaminhados por elegibilidade incerta na triagem | 46 |
| Textos integrais não recuperados | 13 |
| Textos integrais recuperados e avaliados | 44 |
| Publicações excluídas após leitura integral | 18 |
| Publicações de elegibilidade indeterminada após leitura | 3 |
| Publicações incluídas | 23 |

Dos 44 textos completos examinados, 35 foram reutilizados a partir de cópias com identidade e integridade conferidas e 9 foram obtidos durante a recuperação. Entre as exclusões após leitura integral, seis corresponderam a extração, classificação ou estruturação sem associação a itens individuais de custos (EC1), seis ao não atendimento do IC2, quatro ao IC1 e duas ao IC3. Nos três casos indeterminados, as informações disponíveis no texto integral foram insuficientes para demonstrar a participação do texto ou a recuperação de um registro individual preexistente.

As publicações de Jafary et al. sobre orçamentação e avaliação imobiliária apresentam evidência compartilhada da avaliação do módulo de associação em 592 itens. Ambas são registradas no inventário de publicações, e o vínculo de estudo é preservado para impedir dupla contagem dessa evidência. Os relatórios de Ganupa e de Kalasapudi e os relatórios de Gatto e Cassandro examinados nessa conferência descrevem tarefas ou avaliações distintas.

## Caracterização bibliográfica

Das 23 publicações incluídas, 15 foram recuperadas nas bases bibliográficas e oito exclusivamente pelas duas fontes complementares. Todos os 12 trabalhos de controle atenderam aos critérios de elegibilidade. Oito foram recuperados nas bases e os outros quatro foram identificados por fontes complementares.

Os relatórios compreendem 15 artigos de periódicos, seis artigos de conferências e dois trabalhos de conclusão de curso em repositórios institucionais. Os textos integrais foram publicados em inglês (20), português (2) e coreano (1). O idioma foi identificado no corpo das publicações. O artigo em coreano apresenta título e resumo também em inglês.

Pela data da primeira versão elegível, foi publicada uma contribuição em 2016, uma em 2019, duas em 2021, uma em 2023, cinco em 2024, cinco em 2025 e oito em 2026. Para trabalhos com publicação antecipada, foi empregada a primeira data editorial comprovada, como ocorreu com Gachkar et al. e com o artigo de Jafary et al. sobre o alinhamento a índices de custos.

A conferência do formulário utilizou quatro publicações com diferentes entradas, técnicas de associação e desenhos de avaliação. Três aplicações integrais ocorreram no início da extração formal e a quarta foi concluída posteriormente. Os campos centrais e os critérios de completude foram conferidos nas quatro publicações. Foram mantidos os 43 campos e os sete critérios.

## Resultados por questão de pesquisa

Foram extraídas 23 tarefas das 23 publicações. As classificações de entrada, destino, técnicas e avaliação admitem mais de uma categoria por tarefa. As frequências referem-se às tarefas e as contagens podem ultrapassar o denominador. As avaliações compartilhadas por publicações relacionadas permanecem identificadas.

### QP1 — Quais informações textuais são utilizadas como entrada e a quais tipos de itens de custos elas são associadas?

**Descrições de quantitativos e licitações.** Epígrafes técnicas, nomes de serviços e linhas de planilhas são associadas a referências individuais de serviço ou insumo. Costa usa descrições em português de itens de licitação para localizar registros SINAPI e SICRO. Kim e Nam tratam descrições rodoviárias em coreano para recuperar códigos de serviços do catálogo PCCES. Os dois relatos de Jafary et al. descrevem o alinhamento de descrições de quantitativos ao AIQS Building Cost Index. Nesse padrão, a base pode ser pública ou comercial, e o código recuperado estabelece qual referência de custo corresponde à descrição de origem.

**Texto estruturado em BIM.** Nomes de classes, materiais, famílias e tipos podem integrar uma consulta com atributos como diâmetro, espessura ou resistência ao fogo. Fürstenberg et al. associam propriedades de modelos rodoviários a tarefas do catálogo norueguês R761/R762, com possibilidade de vários códigos de trabalho por entidade. Al-Derham et al. padronizam atributos IFC para selecionar registros unitários RSMeans e usam pistas visuais em exemplos complementares. Em Šebelle e Žák, o alvo é um código individual do quantitativo contratual do projeto, com alternativas ordenadas e limiar para inclusão no quantitativo agregado.

**Especificações, avisos e relações entre atividades, serviços e insumos.** Akanbi e Zhang extraem nomes e propriedades de materiais de especificações em PDF e recuperam registros de insumos da base RSMeans. Gatto et al. (2023) usam a descrição de um serviço da tabela da Lombardia como consulta para ordenar recursos elementares da mesma tabela. Chen et al. partem de avisos de alteração e localizam linhas de preços em quantitativos de projetos. Cassandro et al. usam rótulos de atividades de cronograma e seu contexto hierárquico para propor vínculos com itens da tabela de preços da Lombardia.

**Orçamentos e consultas a históricos de obras.** Bagants et al. associam descrições normalizadas de posições de planilhas a posições de orçamentos históricos e recuperam referências e tarifas. Em Ganupa et al. e Kalasapudi et al., a pergunta livre identifica uma atividade e permite chegar a códigos internos, usados para consultar custos ou produtividade. Liu, Kwigizile e Huang usam descrições de duas edições de um catálogo rodoviário para reconciliar itens equivalentes antes de calcular uma série de índices. Nesses casos, o cálculo, a recomendação ou a resposta ao usuário ocorrem depois da associação ao registro.

#### Distribuições das entradas textuais

| Categoria | Tarefas |
| --- | ---: |
| Documentos de quantitativos | 8 |
| Planilhas orçamentárias | 7 |
| Modelos digitais de edificações | 6 |
| Outras fontes | 5 |
| Documentos de contratação | 4 |
| Especificações técnicas | 2 |
| Cronogramas | 1 |

#### Distribuição dos tipos de itens de custo

| Categoria | Tarefas |
| --- | ---: |
| Composição de serviço | 14 |
| Outro item individual de custo | 7 |
| Insumo | 5 |

### QP2 — Quais métodos computacionais são empregados para recuperar ou selecionar itens de bases de custos?

Recuperar define quais candidatos podem ser considerados. Ordenar estabelece sua prioridade. A seleção operacional aceita um item, mantém um conjunto para decisão posterior ou registra uma abstenção. Essas operações podem estar reunidas numa regra ou distribuídas entre componentes do sistema e especialistas.

**Regras, dicionários e similaridade lexical.** Regras podem decidir a associação sem produzir uma lista ordenada, como na equivalência de descrições normalizadas de Liu, Kwigizile e Huang, ou atribuir diretamente códigos por classe e propriedades, como em Fürstenberg et al. O TF-IDF também pode ordenar candidatos. Gatto et al. (2023) entregam uma lista de recursos à análise de especialistas. Kim e Nam aplicam um limiar ao candidato mais similar para decidir o código. Assim, dois métodos com busca lexical podem produzir saídas operacionais distintas.

**Busca semântica e predição de códigos.** Os vetores densos permitem recuperar descrições de vocabulário distinto. Costa combina busca exata quando há código e busca semântica quando há descrição, com um limiar para aceitar um vínculo na importação e encaminhamento ao auditor quando necessário. Jafary et al. combinam pontuações de similaridade e votação para selecionar uma referência. Šebelle e Žák pontuam classes aprendidas de uma lista contratual fechada. A pontuação ordena possíveis códigos e a regra operacional controla quais elementos entram no quantitativo.

**Papel do LLM no fluxo.** Bagants et al. usam o LLM para reestruturar e normalizar a consulta antes da recuperação vetorial. Em Gatto et al. (2024), o LLM alinha a terminologia de IFC e custos, e o SQL recupera as linhas compatíveis. Quando há mais de uma linha, o estimador escolhe. Chen et al. usam LLM para interpretar o aviso e escolher entre linhas recuperadas por busca exata ou aproximada. Al-Derham et al. aplicam um LLM à lista curta quando o escore por regras é insuficiente. Sobreira inclui no prompt a lista de composições e serviços cadastrados para o modelo selecionar códigos, sem uma busca explícita de subconjuntos. Em Kalasapudi et al., o GPT interpreta a pergunta e identifica o código que orienta a consulta. Em Ganupa et al., a comparação lexical e a confirmação do usuário estabelecem o código. O GPT-4 entra depois, na síntese da resposta.

**Conhecimento estruturado na associação.** No trabalho de Liu, Li e Jiang, propriedades OWL e regras SWRL permitem inferir códigos de serviços. Em Cassandro et al., consultas ao grafo e similaridade vetorial formam os pares de atividade e item. O LLM julga plausibilidade e a decisão de uso cabe ao especialista. As passagens recuperadas do acervo auxiliar não foram fornecidas ao LLM na execução original descrita. Ramos et al. usam o grafo SINAPI para validar decisões intermediárias e restringir candidatos por documentação, componente e atributos. O LLM seleciona entre os códigos recuperados. O comparador do mesmo trabalho usa recuperação lexical e densa seguida do mesmo protocolo de seleção.

A leitura comparativa considera em conjunto a entrada, a granularidade do item e a finalidade do vínculo. Costa e Kim e Nam oferecem comparações diretas com a operação de localizar serviços individuais a partir de descrições. O contexto de consulta a históricos em Kalasapudi et al. é complementar. Proximidade da tarefa e uso de uma técnica em comum são dimensões distintas da classificação.

#### Distribuição das técnicas computacionais nas abordagens principais

A extração registra 23 abordagens principais e um comparador experimental. A distribuição considera as abordagens principais por tarefa. O comparador híbrido do ENIAC permanece registrado na extração e nos resultados da avaliação. A categoria de recuperação híbrida exige a integração explícita de resultados ou escores de recuperadores lexicais e semânticos para a mesma consulta. Nenhuma abordagem principal recebeu essa classificação.

| Categoria | Tarefas |
| --- | ---: |
| Regras e dicionários | 15 |
| Recuperação lexical | 13 |
| LLMs | 10 |
| Recuperação semântica | 8 |
| Aprendizado de máquina | 4 |
| Outras técnicas | 4 |

#### Participação de LLMs na associação

| Categoria | Tarefas |
| --- | ---: |
| Não | 13 |
| Sim | 10 |

### QP3 — Como os métodos são avaliados e quais resultados são relatados?

As fichas registram 368 resultados quantitativos de 21 publicações. O escopo indica o que cada resultado caracteriza. As frequências da tabela contam registros extraídos, incluindo medidas relatadas em configurações distintas.

| Escopo | Resultados |
| --- | ---: |
| Associação a itens de custos | 180 |
| Resultado do processo de aplicação | 100 |
| Etapa auxiliar | 34 |
| Consumo computacional | 35 |
| Esforço humano ou operacional | 15 |
| Caracterização dos dados ou da referência | 4 |

No estudo do ENIAC, Hit@3 mede se pelo menos um dos até três itens selecionados pertence ao conjunto de códigos SINAPI válidos por descrição. Em 354 descrições, a configuração Gemini com 15 candidatos alcançou 96,61% de Hit@3 e 97,46% de recuperação de pelo menos um código válido entre os candidatos. Cassandro et al. usaram a avaliação cega de um especialista para obter F1 de 75,4% em 397 pares tarefa–item classificáveis. Houve candidatos em 28 de 37 tarefas e candidatos validados em 26. A análise de limiares reaplicou filtros às decisões da execução original. [Ramos et al., Tabelas 1–2](https://doi.org/10.5753/eniac.2026.31314), [Cassandro et al., §7.2, Tabelas 5–6](https://doi.org/10.36680/j.itcon.2026.063).

Os dois artigos de Jafary et al. compartilham a avaliação de 592 itens de um edifício residencial vinculados ao *Building Cost Index*. O artigo de associação relata 82,96% de concordância com as descrições atribuídas pelo avaliador e diferença de −2,05% no custo total. O artigo de avaliação imobiliária reaplica o método para estimar o custo de reconstrução de outro edifício. A avaliação de 592 itens contribui uma vez para a síntese da associação. [Jafary et al., Tabelas 1–2](https://doi.org/10.1080/15623599.2025.2558070), [Jafary et al., §§4 e 5.1](https://doi.org/10.1016/j.habitatint.2025.103515).

Kim e Nam obtiveram códigos para 1.411 de 2.067 linhas (68,26%) pelo limiar de similaridade de 0,62, sem aferição independente de cada código. Em Li et al., 92,4% é o micro-F1 da desagregação de entidades, 94,1% é a acurácia de associação que inclui aceites e rejeições corretos, e 20% é a taxa de intervenção definida pelo limiar. Chen et al. recuperaram preços em 132 de 154 avisos. O subprojeto e o preço concordaram com a liquidação em 110 dos 132 avisos com preço (83,3%). A taxa de 94,0% resulta da exclusão posterior de 15 avisos sem características-chave, reduzindo o denominador para 117. [Kim e Nam, §3.5 e Tabela 17](https://doi.org/10.12652/ksce.2024.44.5.0719), [Li et al., §V e Tabelas 2–3](https://doi.org/10.1109/icaiem66060.2025.11139311), [Chen et al., §4.4 e Tabela 1](https://doi.org/10.3390/buildings15050805).

Gatto et al. demonstraram a consulta à tabela de preços com seis tipos de parede, sem medir acurácia. Gachkar et al. relatam cosseno médio de 0,54 para 485 itens selecionados e erro de 25,6% nos quantitativos agregados de componentes, ponderado pelos preços reais. No ENIAC, com Gemini e 15 candidatos, a abordagem em estágios usou em média 19,4 mil tokens por descrição e a recuperação híbrida, 7,4 mil. Al-Derham et al. relatam cerca de 68 minutos para processar 7.374 elementos BIM em nuvem com GPU, incluindo extração e síntese de custos. [Gatto et al., §6 e Figura 4](https://re.public.polimi.it/handle/11311/1280791), [Gachkar et al., §4, Tabelas 3 e 6–7](https://doi.org/10.1016/j.jclepro.2024.144448), [Ramos et al., Tabela 3](https://doi.org/10.5753/eniac.2026.31314), [Al-Derham et al., Tabela 2](https://doi.org/10.3390/buildings16112103).

Esses resultados têm unidades e critérios de acerto distintos. O F1 de Cassandro et al. caracteriza decisões sobre pares tarefa–item, enquanto o Hit@3 do artigo do ENIAC verifica a presença de pelo menos um código válido entre até três seleções por descrição. A concordância com o orçamentista de Jafary et al., a atribuição de códigos de Kim e Nam, a acurácia que inclui aceites e rejeições de Li et al. e a concordância conjunta de subprojeto e preço de Chen et al. caracterizam desfechos diferentes. A comparação entre as abordagens considera o que foi avaliado, a referência adotada e o denominador de cada medida.

#### Procedimentos de avaliação

| Categoria | Tarefas |
| --- | ---: |
| Comparação entre métodos | 17 |
| Demonstração por exemplos | 14 |
| Outras formas de avaliação | 8 |
| Comparação com referências anotadas | 7 |
| Avaliação por especialistas | 5 |
| Avaliação de consumo computacional | 4 |

### QP4 — Quais limitações são relatadas nos trabalhos?

**Cobertura e qualidade das fontes.** Kim e Nam relatam que o catálogo de referência não inclui alguns serviços rodoviários especializados, técnicas patenteadas e distinções de execução necessárias ao caso estudado. Jafary et al. apontam classes de serviços com poucas linhas ou sem equivalente no índice australiano de custos e observam que as taxas metropolitanas não capturam variações dentro de Melbourne. Chen et al. registram avisos de alteração com abreviações e especificações disponíveis apenas nos desenhos, o que dificulta distinguir linhas de preço do mesmo serviço. No protótipo de Sobreira, a carga de composições SINAPI cobre uma data-base e uma região fixas, e o autor relata divergências de códigos e preços. [Kim e Nam (2024), §4](https://doi.org/10.12652/ksce.2024.44.5.0719), [Jafary et al. (2025), §§5.1 e 6.3](https://doi.org/10.1016/j.habitatint.2025.103515), [Chen et al. (2025), §§5.2 e 6](https://doi.org/10.3390/buildings15050805), [Sobreira (2026), §§3.2–3.5 e 4.5](https://repositorio.ifro.edu.br/items/dcf6ae51-09d7-4331-a40a-a21c15f078d1/full).

**Recuperação textual e seleção de itens.** Gatto et al. e Gachkar et al. descrevem a dependência de vocabulário compartilhado. Para Gatto et al., o pareamento lexical também depende de o recurso estar explícito na descrição. Ganupa et al. relatam falhas com descrições muito abreviadas e discutem a dificuldade de lidar com sinônimos. Cassandro et al. observam confusão entre operações de construção próximas e apontam o uso de embeddings voltados ao inglês com termos italianos como limitação. Šebelle e Žák registram confusão entre variantes e mostram que o classificador de rótulo único retém apenas um código em associações potencialmente múltiplas. Ramos et al. atribuem erros remanescentes a atributos técnicos, ambiguidades entre serviços próximos e à dependência dos dados disponíveis no grafo. [Gatto et al. (2023), §§6–7](https://doi.org/10.36253/979-12-215-0289-3.83), [Gachkar et al. (2024), §§5–6](https://doi.org/10.1016/j.jclepro.2024.144448), [Ganupa et al. (2026), p. 2](https://doi.org/10.32473/flairs.39.1.141857), [Cassandro et al. (2026), §§7.2 e 9](https://doi.org/10.36680/j.itcon.2026.063), [Šebelle e Žák (2026), §§5–6](https://doi.org/10.3390/architecture6040236), [Ramos et al. (2026), §§5.2 e 5.4](https://doi.org/10.5753/eniac.2026.31314).

**Automação e revisão profissional.** Akanbi et al. relatam que as regras de busca dependem de convenções de nomes de poucos exportadores BIM, e que o modelo do caso exigiu a inserção manual do espaçamento dos montantes. Abdelsalam et al. assinalam dificuldades na medição geométrica de redes e a necessidade de revisão profissional em estimativas finais. Sobreira relata respostas variáveis, códigos inexistentes e diferenças entre valores associados ao mesmo código. Li et al. apontam a necessidade de validação de termos raros, a latência de inferência em projetos muito grandes e dificuldades de integração entre sistemas. [Akanbi et al. (2019), pp. 7–8 do manuscrito](https://doi.org/10.1061/9780784482421.051), [Abdelsalam et al. (2026), §§5.4 e 6](https://doi.org/10.3390/buildings16030485), [Sobreira (2026), §§4.4–4.5](https://repositorio.ifro.edu.br/items/dcf6ae51-09d7-4331-a40a-a21c15f078d1/full), [Li et al. (2025), §§V–VI](https://doi.org/10.1109/icaiem66060.2025.11139311).

**Desenho das avaliações e generalização.** Jafary et al. observaram que a seleção de classes com cobertura no índice e o ensaio em um único edifício restringem a extrapolação. Kim e Nam pedem verificação da taxa de busca e do limiar em outras obras civis. Gatto et al. (2024) relatam que a avaliação, com seis paredes, não forneceu métricas de eficácia. Cassandro et al. reconhecem que a referência veio de um único especialista e que a execução original não avaliou a contribuição do contexto recuperado para a decisão do LLM. Sobreira registra uma única execução, com referência produzida e avaliada pelo próprio autor. [Jafary et al. (2025), pp. 1521–1523](https://doi.org/10.1080/15623599.2025.2558070), [Kim e Nam (2024), §4](https://doi.org/10.12652/ksce.2024.44.5.0719), [Gatto et al. (2024), §§5–6](https://re.public.polimi.it/handle/11311/1280791), [Cassandro et al. (2026), §9](https://doi.org/10.36680/j.itcon.2026.063), [Sobreira (2026), §3.6 e §4.5](https://repositorio.ifro.edu.br/items/dcf6ae51-09d7-4331-a40a-a21c15f078d1/full).

## Completude do relato

Os sete critérios foram aplicados separadamente às 23 publicações. Foram registrados 161 julgamentos. A avaliação descreve o grau de detalhe necessário para entender a tarefa, o método e a evidência relatada. A aplicação dos critérios foi conferida na amostra de quatro publicações empregada na avaliação do formulário de extração. As divergências foram resolvidas por critério, preservando os sete critérios e a escala.

| Critério | Completo | Parcial | Ausente | Não aplicável |
| --- | ---: | ---: | ---: | ---: |
| 1. Descrição do problema | 23 | 0 | 0 | 0 |
| 2. Caracterização da entrada e do destino | 23 | 0 | 0 | 0 |
| 3. Descrição do procedimento | 19 | 4 | 0 | 0 |
| 4. Caracterização dos dados avaliados | 18 | 5 | 0 | 0 |
| 5. Procedimentos e critérios de avaliação | 8 | 15 | 0 | 0 |
| 6. Apresentação dos resultados | 13 | 10 | 0 | 0 |
| 7. Limitações explícitas | 20 | 3 | 0 | 0 |

Os julgamentos parciais foram mais frequentes na descrição dos procedimentos e critérios de avaliação (QA5, 15 de 23 publicações, 65,2%) e na apresentação dos resultados (QA6, 10 de 23, 43,5%). Essas frequências caracterizam a completude das informações necessárias para interpretar a avaliação e os resultados relatados.

## Síntese comparativa e posicionamento

A [matriz comparativa](08-Matriz-comparativa-trabalhos-relacionados.csv) relaciona cada tarefa à entrada textual, à base de custos e às etapas computacionais. As categorias direta, parcial e contextual expressam a proximidade da tarefa, considerando a origem e o conteúdo da entrada, o tipo de item de destino, a base e a finalidade da associação. A proximidade metodológica considera como cada abordagem recupera, ordena e seleciona candidatos, como utiliza conhecimento estruturado e modelos de linguagem e em que momento envolve um especialista.

Kim e Nam e Jafary et al. permitem comparar a associação de descrições de serviços com registros individuais em outros catálogos. Akanbi e Zhang fazem uma associação semelhante com especificações, tendo como destino insumos da RSMeans. Costa busca itens no SINAPI e no SICRO para auditoria de preços. Sobreira usa o SINAPI na elaboração de orçamentos, com a lista de composições inserida no prompt. Os casos aproximam a tarefa por aspectos diferentes, como o tipo de entrada e o catálogo de destino.

Cassandro et al. oferecem uma comparação metodológica pela combinação de consultas ao grafo, similaridade vetorial e julgamento de plausibilidade por LLM. Suas entradas são atividades de cronograma, e a decisão de uso cabe ao especialista. Liu, Li e Jiang oferecem um contraste entre formas de aplicar conhecimento estruturado, pois empregam regras ontológicas para inferir códigos de serviços. Chen et al. empregam o modelo de linguagem para interpretar avisos e escolher linhas de preço. Al-Derham et al. recorrem ao modelo para escolher entre candidatos da lista curta quando o escore é insuficiente. Gatto et al. (2024) usam o modelo para alinhar a terminologia antes da consulta SQL.

### Lacunas e oportunidades no corpus mapeado

- **Ambiguidade das descrições.** Os relatos de Chen et al., Ganupa et al. e Šebelle e Žák documentam dificuldades com informações disponíveis fora do texto, abreviações ou distinções entre variantes. Esses casos motivam examinar quando o contexto documental e os atributos técnicos ajudam a preservar opções compatíveis.
- **Conhecimento estruturado.** A inferência ontológica de Liu, Li e Jiang e a formação de pares apoiada por grafo em Cassandro et al. mostram diferentes funções para a representação estruturada. Uma questão é em quais etapas convém usar categorias, relações e atributos do catálogo para orientar a interpretação e restringir os candidatos.
- **Recuperação e desambiguação.** O corpus reúne atribuição direta por limiar, ordenação com revisão humana e seleção entre candidatos por modelo de linguagem. Há espaço para avaliar separadamente se a recuperação disponibiliza itens aceitáveis, como a decisão final utiliza essas alternativas e em que condições o método se abstém.
- **Evidências de avaliação.** As demonstrações com poucos casos e as avaliações restritas a um edifício ou a uma referência produzida por um único especialista delimitam a interpretação dos resultados. As diferenças entre métricas, unidades e denominadores reforçam a necessidade de explicitar o conjunto avaliado, o critério de acerto e a origem das referências.

### Posicionamento do CostLink-KG

A comparação com os trabalhos externos fundamenta o posicionamento do CostLink-KG pela sequência de operações que ele combina. O método interpreta descrições de serviços e utiliza categorias e relações do grafo SINAPI para orientar as seleções intermediárias. A recuperação considera a documentação técnica, o componente normalizado e os atributos, e a decisão final examina os candidatos recuperados. Esse desenho permite observar separadamente a disponibilidade de opções aceitáveis e o acerto da vinculação. A análise se restringe às abordagens e evidências identificadas no mapeamento.

O artigo de Ramos, Fileto e Calvetti apresentado no ENIAC integra o corpus por atender aos mesmos critérios de elegibilidade. Por compartilhar autoria com a dissertação, subsidia a contextualização da linha de pesquisa. A comparação com contribuições externas é apoiada pelos demais trabalhos.

## Limites da cobertura e da seleção


A cobertura é delimitada pelas coleções, pelos campos e pelas expressões efetivamente consultados. A coleção da ACM foi a ACM Full-Text Collection. Na Scopus, IEEE Xplore e ACM, as ocorrências foram conciliadas com as contagens exibidas nas interfaces. Na Web of Science Core Collection, os 97 resultados exibidos na interface correspondem aos 97 registros com identificadores UT distintos no arquivo XLS. O recorte por data de publicação e a data da consulta são registrados separadamente. A cobertura das bases e as lacunas de acesso aos 13 textos não recuperados podem afetar o conjunto de evidências analisado. Entre esses textos estão *Research on Semantic Matching and Hierarchical Reasoning for Highway Tunnel Engineering Quota Items Based on a Cost Knowledge Graph* e *ObradorIA: Geração Automatizada de Orçamentos de Obras Civis com Agente Inteligente e Busca Vetorial no SINAPI*. Os títulos indicam proximidade com a abordagem desta dissertação, respectivamente pelo uso de grafos de conhecimento para associação de itens de custos e pela busca vetorial no SINAPI. A ausência dos textos impediu a avaliação de sua elegibilidade.

O registro interno mantém as decisões de triagem, a leitura integral e a revisão técnica com seus responsáveis, julgamentos originais, evidências e hashes. A autoria de Ramos, Fileto e Calvetti (2026) é compartilhada com a dissertação. Sua presença no inventário decorre dos mesmos critérios de elegibilidade aplicados aos demais trabalhos.

## Referências mencionadas na síntese

- Akanbi e Zhang (2021). *Design information extraction from construction specifications to support cost estimation*. `SM2aa9e5f01c2f4b1804b0aaad`. [DOI 10.1016/j.autcon.2021.103835](https://doi.org/10.1016/j.autcon.2021.103835)
- Al-Derham et al. (2026). *A Multimodal Model- and Retrieval-Guided Framework for BIM Model Cost Estimation*. `SM40a7de360db519390c0dfd21`. [DOI 10.3390/buildings16112103](https://doi.org/10.3390/buildings16112103)
- Bagants et al. (2026). *An LLM-Based Framework for Automated Recognition and Structuring of Construction Cost Estimates*. `SM1e32914a9b681a7c071c62e5`. [DOI 10.30525/2256-0742/2026-12-5-78-85](https://doi.org/10.30525/2256-0742/2026-12-5-78-85)
- Cassandro et al. (2026). *A knowledge graph framework for consistency checking across cost, scheduling, and resource domains in construction projects with LLM-supported semantic linking*. `SM006dda1df15672851933a381`. [DOI 10.36680/j.itcon.2026.063](https://doi.org/10.36680/j.itcon.2026.063)
- Chen et al. (2025). *Intelligent Processing of Design Notices in Engineering Procurement Construction Projects*. `SM42685947b195310d1c4a021b`. [DOI 10.3390/buildings15050805](https://doi.org/10.3390/buildings15050805)
- Costa (2024). *Detecção de sobrepreço e subpreço em auditoria de licitações*. `SMcccd18bd0d9eb57b48af71a5`. [Registro institucional](https://dspace.sti.ufcg.edu.br/handle/riufcg/38064)
- Fürstenberg et al. (2024). *Automated quantity take-off in a Norwegian road project*. `SMcffc9422eb7022b2d32873ff`. [DOI 10.1038/s41598-023-50486-6](https://doi.org/10.1038/s41598-023-50486-6)
- Ganupa et al. (2026). *Semantic Conversational AI for Construction Cost Analytics*. `SMfad41893a3c97bc9cb1863c3`. [DOI 10.32473/flairs.39.1.141857](https://doi.org/10.32473/flairs.39.1.141857)
- Gatto et al. (2023). *An Automated Framework for Ensuring Information Consistency in Price List Tendering Document*. `SM3a4981902e47f4d2fc372677`. [DOI 10.36253/979-12-215-0289-3.83](https://doi.org/10.36253/979-12-215-0289-3.83)
- Gatto et al. (2024). *LLM based automatic relation between cost domain descriptions and IFC objects*. `SM7225429c15c91f5ba02ac134`. [Registro institucional](https://re.public.polimi.it/handle/11311/1280791)
- Jafary et al. (2025). *AI-augmented construction cost estimation: an ensemble Natural Language Processing (NLP) model to align quantity take-offs with cost indexes*. `SMdbc883e1d62fee51d6e27e20`. [DOI 10.1080/15623599.2025.2558070](https://doi.org/10.1080/15623599.2025.2558070)
- Jafary et al. (2025). *AI, machine learning and BIM for enhanced property valuation: Integration of cost and market approaches through a hybrid model*. `SM911f93632d2e6ea964c54cee`. [DOI 10.1016/j.habitatint.2025.103515](https://doi.org/10.1016/j.habitatint.2025.103515)
- Kalasapudi et al. (2025). *Agentic generative AI for context-aware outlier removal and historical cost optimization in construction*. `SM37282ef6b8fdea8e29371db3`. [DOI 10.3389/fbuil.2025.1678156](https://doi.org/10.3389/fbuil.2025.1678156)
- Kim e Nam (2024). *Advanced CBS (Cost Breakdown Structure) Code Search Technology Applying NLP (Natural Language Processing) of Artificial Intelligence*. `SM0111c31ae6acb3c832f29eb2`. [DOI 10.12652/ksce.2024.44.5.0719](https://doi.org/10.12652/ksce.2024.44.5.0719)
- Liu, Kwigizile e Huang (2021). *Holistic Framework for Highway Construction Cost Index Development Based on Inconsistent Pay Items*. `SMc09568b33def33f4b85b543d`. [DOI 10.1061/(asce)co.1943-7862.0002080](https://doi.org/10.1061/%28asce%29co.1943-7862.0002080)
- Liu, Li e Jiang (2016). *Ontology-Based Representation and Reasoning in Building Construction Cost Estimation in China*. `SM0f7a18033566348c30649a78`. [DOI 10.3390/fi8030039](https://doi.org/10.3390/fi8030039)
- Ramos et al. (2026). *Knowledge Graph-Guided Entity Linking with LLMs for the Identification of Construction Cost Items*. `SMe7936c80116694bd3f29eb40`. [DOI 10.5753/eniac.2026.31314](https://doi.org/10.5753/eniac.2026.31314)
- Sobreira (2026). *Integração de inteligência artificial no processo de orçamentação de obras: uma abordagem inovadora*. `SM57743cdc228d5ac80c216168`. [Registro institucional](https://repositorio.ifro.edu.br/items/dcf6ae51-09d7-4331-a40a-a21c15f078d1/full).
- Šebelle e Žák (2026). *Digital Building Models and Machine Learning Utilization for Bill of Quantities Creation*. `SM198b25ac7a2f1561d960191b`. [DOI 10.3390/architecture6040236](https://doi.org/10.3390/architecture6040236)

## Artefatos

- [Ficha de extração e avaliação da completude](07-Extracao-do-mapeamento.xlsx)
- [Matriz comparativa das tarefas](08-Matriz-comparativa-trabalhos-relacionados.csv)
- [Apuração com os identificadores que sustentam cada distribuição](10-Apuracao-reproduzivel.json)
- [Registros únicos e metadados](12-Inventario-de-registros.csv)
- [Proveniência das ocorrências](13-Proveniencia-das-ocorrencias.csv)
