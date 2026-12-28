# Pacote 2 — Rastreabilidade da recuperação do CostLink-KG

## Escopo e alterações

A versão anterior conservava o texto das consultas de recuperação e projeções parciais das listas. Os resultados SPARQL completos, as linhas repetidas, a ordem de retorno e as composições descartadas dentro de `search_services` não estavam disponíveis no rastro. Entre as duas buscas de uma correção dimensional, apenas a lista empregada no fluxo seguinte ficava disponível como candidatos processados.

Agora cada execução com rastro local grava um diário independente de recuperação. O rastro principal do Pacote 1 conserva os campos existentes e referencia o diário. O identificador de ramificação é compartilhado entre os limites quando a etapa inicial é compartilhada. O identificador da consulta continua exclusivo em cada chamada, inclusive quando duas respostas usam o mesmo objeto armazenado. Os vínculos de atributos e da decisão final usam o `call_id` do Pacote 1.

| Arquivo | Informação registrada |
| --- | --- |
| `src/retrieval_audit.py` | Diários compactados, identificação de consultas e ocorrências, armazenamento por conteúdo e referências relativas. |
| `src/chain_kg/graphdb_store.py` | SPARQL exato, finalidade, parâmetros, duração, status, falhas e resposta integral. Também registra expansão, materialização das composições, limite aplicado em Python, projeção de atributos e combinações distintas. |
| `src/chain_kg/pipeline.py` | Ramificações, consultas por passagem, atributos apresentados e empregados, comparações de filtragem por ocorrência, ordenação, deduplicação e cortes. Inclui a lista exata apresentada ao modelo e a referência da chamada. |
| `src/chain_kg/catalog_dimensions.py` | Evidências já examinadas na correção de diâmetro, valor inicial, razão para aplicar ou conservar o valor e resultado. |
| `src/chain_kg/benchmark_runner.py` e `analises/refinamento-pipeline-30-obras-20261128/executar_independente.py` | Diretório comum de evidências e preservação do N-Quads produzido pela exportação de pré-checagem já existente. Para nova campanha com JSON-LD explicitamente indicado, preserva também essa fonte com o resumo registrado. |
| `src/evaluation_kg/benchmark_artifacts.py` | Identidade da implementação de rastreabilidade no manifesto. |
| `scripts/investigar_recuperacao.py` | Investiga um código nos diários selecionados e opcionalmente no snapshot RDF arquivado, em uma análise posterior e sem consultar o GraphDB. |

As consultas, a configuração experimental, o conteúdo enviado aos modelos e os critérios de pontuação, compatibilidade e ordenação permanecem os mesmos. Os testes verificam o conteúdo e a sequência das consultas com e sem a auditoria.

## Estrutura e interpretação dos artefatos

- `runs/<run_id>.jsonl.gz` reúne os eventos tipados, com sequência local, contexto de etapa e referências. O rastro principal indica o caminho relativo, a situação do diário, o resumo do arquivo comprimido e a contagem de eventos.
- `objects/<prefixo>/<sha256>.gz` armazena objetos compactados pelo conteúdo descomprimido. O manifesto de cada referência informa o tipo e o tamanho. Respostas RDF preservam os bytes recebidos, a ordenação das linhas, os termos e repetições. O catálogo N-Quads é a exportação inferida existente, ordenada pelas mesmas regras do resumo de pré-checagem. O JSON-LD é a fonte arquivada, com identidade separada.
- `candidate_search` distingue a ordem em que entidades foram materializadas, a classificação antes do corte, as ocorrências conservadas e as removidas. A linha materializada liga o identificador da ocorrência à URI, ao código, aos valores escalares e observados e ao escore. A resposta original permite inspecionar os valores RDF e a ordenação que deram origem à projeção. A consulta de caderno com `LIMIT 1` tem o limite do servidor declarado.
- `candidate_cut` vincula cada duplicata à ocorrência conservada e registra antes e depois de cada corte. Uma duplicata removida e um código excluído são estados distintos. A pontuação é o valor processado a partir do grafo. O resultado de `attribute_checks` descreve a filtragem e indica o valor escalar, a correspondência consultada, o caso de seção nominal de cabos ou a ausência de evidência.
- `branch_retrieval` identifica expansão, busca inicial, busca corrigida e lista empregada. O evento da inferência dimensional vincula cada evidência de catálogo à ocorrência correspondente. `final_model_candidates` preserva a ordem e o texto renderizado das composições apresentadas, e `linked_model_call` conserva o vínculo à chamada lógica.

A execução de exemplo permite consultar os códigos 1, 2 e 4, identificar um código recuperado por duas ramificações, localizar uma exclusão por conflito e outra por corte, e distinguir os resultados da consulta inicial dos efetivamente usados após a correção. As posições são índices a partir de zero. O cruzamento com o padrão de referência é posterior e não integra a recuperação.

## Limitações e impacto

A expansão SPARQL já existente projeta rótulos, sem projetar as URIs dos componentes. O diário preserva a informação realmente observada e o fallback por rótulo. O snapshot permite examinar posteriormente as associações, sem apresentar essa inspeção como resultado da consulta original. Da mesma forma, um código que não aparece nas linhas retornadas não recebe posição nem escore. A consulta com corte no servidor não permite conhecer as linhas que o servidor deixou de retornar.

A consolidação usa a primeira posição de ramificação associada ao código como critério secundário de ordenação. A ramificação representativa é atualizada pelo maior escore. Em caso de ocorrências com escores distintos, esses dois registros podem apontar a ramificações diferentes. Os artefatos preservam ambos e a ocorrência efetivamente exibida. A representação dos metadados enviada ao modelo permanece a mesma.

O registro de SPARQL captura a operação observada no cliente e o status visível. Caches externos e a identificação adicional das requisições físicas em presença de cache são abordados no Pacote 3. Uma falha de armazenamento pode produzir diário incompleto. O rastro registra essa situação, e a integridade do conjunto será conferida no Pacote 4.

A compressão e as referências por conteúdo reduzem a repetição de respostas e de listas idênticas. O volume depende do número de linhas RDF, especialmente dos produtos de junções com subitens e atributos. O custo de tempo é local, decorrente da serialização, dos resumos e da compressão. A amostra sintética da entrega registra o tamanho medido e fornece um cenário ilustrativo. A projeção definitiva depende da distribuição observada das respostas e da taxa de reaproveitamento por conteúdo. Nenhuma consulta nem chamada de inferência foi acrescentada para medir esse impacto. O conjunto principal de testes foi executado com conexões de rede bloqueadas.
