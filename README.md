# CostLink-KG e artefatos da dissertação

Este repositório acompanha a dissertação *Vinculação de entidades em catálogos de custos da construção civil com LLMs guiados por um grafo de conhecimento*, de Renato Ramos de Lima Santos (UFSC). A edição corresponde à campanha definitiva da avaliação experimental, à consolidação **A02** dos atributos e ao recorte de contribuições externas do mapeamento. As buscas foram executadas em 19 de dezembro de 2026 e as decisões finais de elegibilidade foram validadas em 22 de dezembro de 2026.

## Leia a dissertação e localize os materiais

| Referência na dissertação | Artefatos |
| --- | --- |
| Texto integral | [PDF vigente da dissertação](https://github.com/rrdls/sinapi-entity-linking/releases/download/avaliacao-definitiva-2026-12-25/Dissertacao_Renato_Ramos.pdf) |
| Capítulo 3 e Apêndice A | [Protocolo](mapeamento/01-Protocolo.md), [consultas executadas](mapeamento/14-Indice-das-consultas.json), [controles](mapeamento/03-Trabalhos-de-controle.json), [fluxo](mapeamento/04-Fluxo-da-selecao.json), [relatório](mapeamento/09-Relatorio-do-mapeamento.md), [planilha e dados](mapeamento/) |
| Capítulo 4 | [Grafo consultado na avaliação](catalogo/grafo.nq.gz), [JSON-LD de carga](catalogo/catalogo-graphdb.jsonld.gz), [fonte do índice](catalogo/catalogo-indice.jsonld.gz) e [índice de cadernos técnicos](catalogo/cadernos-sinapi.json) |
| Capítulo 5 e Apêndice B | [CostLink-KG](src/chain_kg/pipeline.py), [comparadores](src/semantic_baseline/pipeline.py), [instruções transcritas](avaliacao/prompts/) e [exemplos dos sete esquemas enviados](avaliacao/esquemas/) |
| Capítulo 6 | [Configuração da campanha](avaliacao/configuracao.json), [registro de avaliação](avaliacao/REGISTRO-AVALIACAO-INDEPENDENTE.json), [entradas](avaliacao/entradas.jsonl), [referência original](avaliacao/gold.json), [proveniência por serviço](avaliacao/proveniencia.json) e [acervo de desenvolvimento](desenvolvimento/) |
| Capítulos 7 e 8 e Apêndice C | [Apuração definitiva](avaliacao/apuracao/), [matriz de 80 condições](avaliacao/apuracao/matriz-80.csv), [base de 68.960 resultados](avaliacao/apuracao/base-individual.csv.gz), [manifestos e relatórios por condição](avaliacao/condicoes.tar.gz), [casos e evidências](avaliacao/apuracao/Exemplos-experimentais.md) e [referência de atributos A02](avaliacao/atributos-a02/) |

O mapeamento tem 13 consultas em quatro bases e o recorte analítico inclui 24 publicações. A consolidação de 21 de dezembro permanece no histórico, com o vínculo e as diferenças documentados no [registro da delimitação](mapeamento/19-Delimitacao-do-recorte.md). O diretório de mapeamento contém os registros derivados para conferência, com [proveniência das ocorrências](mapeamento/13-Proveniencia-das-ocorrencias.csv) e [manifesto dos arquivos disponíveis](mapeamento/Manifesto-SHA256.json). Os [hashes registrados dos arquivos de origem](mapeamento/Originais-referenciados-SHA256.json) permitem conferir uma cópia obtida das bases. Para os textos das publicações, use os DOI e os endereços bibliográficos do inventário. As capturas brutas das bases comerciais e os PDFs dos artigos não são distribuídos aqui.

## Reproduza a apuração sem novas chamadas aos modelos

Use Python 3.12 ou superior. A primeira conferência usa apenas a biblioteca padrão. Ela verifica a integridade dos arquivos, a configuração, o grafo, os desfechos individuais, o Hit@1, a disponibilidade, o consumo e os contrastes pareados.

~~~sh
git clone https://github.com/rrdls/sinapi-entity-linking.git
cd sinapi-entity-linking
python3 scripts/verificar.py
~~~

A resposta esperada informa **80 condições, 68.960 resultados, 60 contrastes, 55 favoráveis e cinco desfavoráveis**. São 30 obras e 862 serviços. O melhor Hit@1 é de **88,98%**, com CostLink-KG e Gemini 3.1 Flash-Lite em \(k=10\). As tabelas de consumo distinguem **87.349 requisições externas concluídas** de **157.090 eventos atribuídos** às condições.

O comando a seguir recalcula 50 CSVs a partir das previsões arquivadas, incluindo o acerto, a disponibilidade, os contrastes por obra, os recortes e o consumo atribuído às condições. Ele também copia três tabelas da apuração A02 já realizada.

~~~sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/reapurar.py "$(mktemp -d)/apuracao"
~~~

Os CSVs da reapuração A02 ficam em [avaliacao/atributos-a02](avaliacao/atributos-a02/). Use as versões A02 das tabelas de atributos. Os [registros das chamadas repetidas](avaliacao/apuracao/C3-2-grupos.csv) e as [contagens de requisições externas](avaliacao/apuracao/Tabela-48.csv) também integram a apuração arquivada. A conferência desses registros usa os recibos, as respostas e os rastros dos pacotes por modelo. A numeração dos arquivos da apuração registra a versão do manuscrito usada na geração. O [manifesto da A02](avaliacao/atributos-a02/manifesto-atributos-a02.json) registra as assinaturas da apuração local usada como entrada. A [lista original de assinaturas](avaliacao/atributos-a02/origem-apuracao/entrega.sha256) permite conferir os arquivos de dados correspondentes na pasta pública de apuração. A nota informativa registrada nessa lista está preservada [na mesma pasta da lista](avaliacao/atributos-a02/origem-apuracao/LEIA-ME.md). O [relatório da apuração](avaliacao/apuracao/Relatorio-da-apuracao-integrada.md) e os títulos das tabelas permitem localizá-las na dissertação atual. Para a tabela dos seis casos e a tabela de transições entre limites, use os [CSVs conferidos para a dissertação](analises/apuracao-integrada-campanha-definitiva/tabelas-dissertacao/).

## Consulte os resultados e os rastros originais

O campo `resultado` em [base-individual.csv.gz](avaliacao/apuracao/base-individual.csv.gz) fornece o caminho do resultado nativo dentro do arquivo do modelo. O campo `rastro_sha256` verifica o respectivo rastro. Procure pelo identificador do serviço, método, modelo e limite de candidatos. Por exemplo, `indep-itapuranga-casas-quant-eletrica-EL13`, com Gemini em \(k=5\), tem os códigos 92032 e 92033 como aceitáveis. CostLink-KG, recuperação semântica e híbrida retornaram 92033, e a lexical retornou 92032.

Os [arquivos da release](https://github.com/rrdls/sinapi-entity-linking/releases/tag/avaliacao-definitiva-2026-12-25) são downloads públicos separados do clone. Os pacotes por modelo preservam os caminhos históricos abaixo de `dados-locais/campanha-costlink-corrigida/`, com resultados individuais, rastros, manifestos, relatórios e corpos das requisições e respostas registradas. Use `tar -tf` para listar o conteúdo e `tar -xOf` para ler um único arquivo. Nos registros, os caminhos absolutos de rastros identificam a máquina da execução original. Para localizar o arquivo no pacote, use o trecho a partir de `dados-locais/`. Campos opacos do provedor omitidos nas cópias públicas de respostas HTTP são identificados no inventário da release. Os resultados e rastros usados na apuração conservam os bytes originais.

| Arquivo da release | Conteúdo |
| --- | --- |
| `campanha-gemini.tar.gz`, `campanha-nano.tar.gz`, `campanha-qwen.tar.gz`, `campanha-inkling.tar.gz` | Resultados, rastros e registros das chamadas da campanha definitiva, separados por modelo |
| [`obras-desenvolvimento-originais.zip`](https://github.com/rrdls/sinapi-entity-linking/releases/download/dissertacao-2026-12-19/obras-desenvolvimento-originais.zip) | 51 documentos de obras usados no desenvolvimento, com [índice](desenvolvimento/documentos.json) |
| [`obras-avaliacao-independente-originais.zip`](https://github.com/rrdls/sinapi-entity-linking/releases/download/dissertacao-2026-12-19/obras-avaliacao-independente-originais.zip) | 69 documentos de 30 obras reservadas, com [índice](avaliacao/documentos.json) |
| [`cadernos-sinapi-11-classes.zip`](https://github.com/rrdls/sinapi-entity-linking/releases/download/dissertacao-2026-12-19/cadernos-sinapi-11-classes.zip) | 96 cadernos técnicos do recorte, com [índice e fontes](catalogo/cadernos-sinapi.json) |
| `SHA256SUMS.txt` | Assinaturas dos pacotes de dados e dos inventários. Execute `sha256sum -c SHA256SUMS.txt` na pasta dos downloads |

## Execute o método em um serviço

A execução com novas chamadas requer GraphDB, Qdrant, Ollama e credencial própria da OpenRouter. Ela pode gerar custos e produzir novas respostas. Para conferir os números históricos, use a reapuração offline.

Após instalar as dependências, configure o ambiente com base no [exemplo](.env.example). Inicie Qdrant e Ollama localmente. Prepare um repositório GraphDB dedicado e importe `catalogo/grafo.nq.gz` descompactado, em formato N-Quads. Para conferir a identidade do grafo e a configuração de indexação, compare com [configuracao.json](avaliacao/configuracao.json). A avaliação usou Qdrant 1.18.2, Qwen3-Embedding-4B em Ollama com janela padrão observada de 4.096 tokens e BM25 em português.

~~~sh
export PYTHONPATH="$PWD:$PWD/src"
sinapi_tmp=$(mktemp -d)
gzip -dc catalogo/catalogo-indice.jsonld.gz > "$sinapi_tmp/catalogo-indice.jsonld"
ollama pull qwen3-embedding:4b
python -m src.chain_kg.seed_qdrant \
  --kg-path "$sinapi_tmp/catalogo-indice.jsonld" --collection sinapi-reproducao \
  --dense-model qwen3-embedding:4b --dense-vector-size 1024 \
  --bm25-language portuguese --bm25-avg-len auto
~~~

Com o grafo e a coleção prontos, execute um dos exemplos abaixo com o mesmo serviço de Itapuranga. Troque `hybrid` por `dense` ou `sparse` para os outros comparadores.

~~~sh
python -m src.chain_kg.benchmark_runner \
  --model gemini-3.1-flash-lite \
  --chunks avaliacao/entradas.jsonl --gold avaliacao/gold.json \
  --chunk-id indep-itapuranga-casas-quant-eletrica-EL13 \
  --graphdb-endpoint http://localhost:7200/repositories/sinapi-reproducao \
  --sinapi-classes PARE PISO REVE PINT ESQV IMPE COBE PAVI DROP INHI INEL \
  --limit-candidates 5 --experiment-id exemplo-itapuranga

python -m src.semantic_baseline.benchmark_runner \
  --model gemini-3.1-flash-lite \
  --chunks avaliacao/entradas.jsonl --gold avaliacao/gold.json \
  --chunk-id indep-itapuranga-casas-quant-eletrica-EL13 \
  --collection sinapi-reproducao --retrieval-mode hybrid \
  --sinapi-classes PARE PISO REVE PINT ESQV IMPE COBE PAVI DROP INHI INEL \
  --top-k 5 --experiment-id exemplo-itapuranga
~~~

## Prepare a matriz experimental completa

Há uma única campanha definitiva nesta publicação. O executor dessa campanha manteve os caminhos de código `analises/refinamento-pipeline-30-obras-20261128`, `analises/campanha-gemini-20261126` e `analises/campanha-modelos-20261126`. A primeira pasta contém o programa que organiza a matriz final. As outras duas contêm módulos reutilizados por esse programa. Os nomes e caminhos foram preservados para manter as importações e a verificação dos arquivos congelados. As 80 condições e seus resultados estão em [avaliacao/apuracao](avaliacao/apuracao/) e nos quatro pacotes por modelo da mesma release.

O [programa da campanha](analises/refinamento-pipeline-30-obras-20261128/executar_independente.py) configura os quatro modelos, os quatro métodos, os cinco limites e a atribuição do consumo. O arquivo [insumos-execucao.tar.gz](avaliacao/insumos-execucao.tar.gz) contém os insumos verificados contra o registro de entradas publicado nesta versão, com os caminhos esperados pelo programa. Em uma cópia de trabalho dedicada, descompacte os insumos na raiz.

~~~sh
tar -xzf avaliacao/insumos-execucao.tar.gz
python analises/refinamento-pipeline-30-obras-20261128/executar_independente.py \
  --preflight --new-campaign --work-dir dados-locais/reproducao \
  --graphdb-endpoint http://localhost:7200/repositories/sinapi-reproducao \
  --collection sinapi-reproducao --kg-path "$sinapi_tmp/catalogo-indice.jsonld"
~~~

A pré-checagem deve identificar 862 serviços e 80 condições. Ela verifica os insumos, a origem e a completude da coleção e a configuração observada do Ollama. A identidade do grafo e as configurações do índice ficam registradas em `dados-locais/reproducao/configuracao-nova.json`. Compare os campos `graph.kg_snapshot_sha256` e `graph.kg_snapshot_statements` com os da [configuração publicada](avaliacao/configuracao.json). Confira também a dimensão efetiva dos vetores densos em `index.vector_config` e os parâmetros de idioma e comprimento médio do BM25 em `index.seed`. Remova `--preflight` somente para fazer a nova campanha completa, depois de conferir o orçamento e a disponibilidade dos quatro modelos e provedores. A comparação com os resultados históricos deve considerar possíveis alterações no serviço externo, conforme a Seção C.3 da dissertação.

Ao citar os dados da avaliação, indique a tag `avaliacao-definitiva-2026-12-25` e o caminho do artefato consultado. Para consultar e citar a dissertação, use o [PDF vigente](https://github.com/rrdls/sinapi-entity-linking/releases/download/avaliacao-definitiva-2026-12-25/Dissertacao_Renato_Ramos.pdf). A árvore da tag preserva o PDF arquivado junto aos dados. Os documentos originais conservam a atribuição indicada nas fontes.
