# SINAPI Entity Linking

Vinculação de descrições de serviços de obras públicas a composições do **SINAPI**. O projeto reúne a Pipeline KG, três comparadores de recuperação textual e os artefatos para reproduzir a avaliação da dissertação *Knowledge Graph-Guided Entity Linking with LLMs for the Identification of Construction Cost Items*, de Renato Ramos de Lima Santos (UFSC).

[Reproduzir os resultados](#início-rápido-reproduzir-os-resultados) · [Baixar os documentos originais](https://github.com/rrdls/sinapi-entity-linking/releases/tag/dissertacao-v1.3) · [Executar os métodos](#executar-os-métodos) · [Prompts](#prompts-e-esquemas-de-resposta)

## O que o projeto faz

A entrada é um serviço já delimitado em um memorial, em uma especificação técnica ou em um quantitativo. A saída é um código de composição SINAPI selecionado entre os candidatos, ou uma saída vazia quando o modelo não seleciona uma opção.

| Método | Como recupera os candidatos |
|---|---|
| **Pipeline KG** | Consulta o grafo no GraphDB. Classe, grupo funcional, caderno, componente e atributos do serviço orientam a recuperação. |
| **Semântico** (`dense`) | Compara embeddings da descrição e das composições no Qdrant. |
| **Lexical** (`sparse`) | Recupera composições no Qdrant a partir dos termos da descrição, com BM25. |
| **Híbrido** (`hybrid`) | Combina no Qdrant as posições das listas semântica e lexical por *Reciprocal Rank Fusion* (RRF). |

Na avaliação, um modelo de linguagem escolhe até um código a partir da lista recuperada. O gold pode conter mais de uma composição aceitável quando a descrição deixa em aberto a característica que as distingue.

**Exemplo da avaliação.** Uma lista de materiais de Itapuranga descreve um “Interruptor 2 paralelas e tomada 2P+T”. O gold aceita os códigos `92032` e `92033`. Na condição com Gemini 3.1 Flash-Lite e cinco candidatos, a Pipeline KG selecionou `92032` e o método híbrido selecionou `92033`. O identificador `indep-itapuranga-casas-quant-eletrica-EL13` permite localizar o caso na [entrada](avaliacao/entradas.jsonl), no [gold](avaliacao/gold.json) e nas [saídas arquivadas](analises/refinamento-pipeline-30-obras-20261128/dados-avaliacao-independente/).

## Início rápido: reproduzir os resultados

Com **Python 3.13**, execute os comandos abaixo em Bash, no Linux, macOS ou WSL. A reanálise usa as previsões arquivadas e dispensa chaves de API, GraphDB, Qdrant e Ollama.

```sh
git clone https://github.com/rrdls/sinapi-entity-linking.git
cd sinapi-entity-linking

python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-analise.txt
python analises/refinamento-pipeline-30-obras-20261128/verificar_avaliacao_independente.py
```

Saída esperada:

```text
80 condições, 68960 avaliações e 60 contrastes conferidos.
```

O verificador confere os hashes, recalcula o **Hit@1** e a presença de pelo menos um código aceitável entre os candidatos e reproduz os contrastes pareados, inclusive a agregação e a reamostragem por obra. Para regenerar os resultados por classe, por quantidade de códigos aceitáveis e a auditoria das listas lexicais, execute também `python avaliacao/recortes.py`.

## Dados e arquivos originais

| Acervo | Obras | Serviços | Conteúdo no Git |
|---|---:|---:|---|
| Desenvolvimento | 30 | 754 | [Recortes, gold e proveniência](desenvolvimento/) |
| Avaliação independente | 30 | 862 | [Recortes, gold e proveniência](avaliacao/) e [resultados arquivados](analises/refinamento-pipeline-30-obras-20261128/dados-avaliacao-independente/) |

Os resultados publicados correspondem à avaliação independente, com quatro métodos, quatro modelos e cinco limites de candidatos. No gold de desenvolvimento, o [arquivo de pendências](desenvolvimento/pendencias-referencia.json) sinaliza nove entradas cuja validação da referência permaneceu pendente.

Os ZIPs da [release `dissertacao-v1.3`](https://github.com/rrdls/sinapi-entity-linking/releases/tag/dissertacao-v1.3) são downloads separados. O clone do código já contém os dados necessários à reanálise.

| Download | Conteúdo | Manifesto |
|---|---|---|
| [Obras de desenvolvimento](https://github.com/rrdls/sinapi-entity-linking/releases/download/dissertacao-v1.3/obras-desenvolvimento-originais.zip) | 51 documentos, 294 MB | [Índice](desenvolvimento/documentos.json) |
| [Obras da avaliação independente](https://github.com/rrdls/sinapi-entity-linking/releases/download/dissertacao-v1.3/obras-avaliacao-independente-originais.zip) | 69 documentos, 311 MB | [Índice](avaliacao/documentos.json) |
| [Cadernos técnicos SINAPI](https://github.com/rrdls/sinapi-entity-linking/releases/download/dissertacao-v1.3/cadernos-sinapi-11-classes.zip) | 96 cadernos da CAIXA, 228 MB | [Índice e endereços oficiais](catalogo/cadernos-sinapi.json) |

Para rastrear uma anotação, procure o `chunk_id` em `entradas.jsonl`, `gold.json` e `proveniencia.json` do acervo correspondente. Na proveniência, `arquivo_zip` identifica o documento no pacote, acompanhado dos localizadores disponíveis. Os manifestos guardam o SHA-256 dos documentos individuais. A CAIXA pode atualizar um PDF no mesmo endereço. Para consultar exatamente a cópia arquivada, use o ZIP.

Para conferir os três ZIPs, baixe também [`SHA256SUMS.txt`](https://github.com/rrdls/sinapi-entity-linking/releases/download/dissertacao-v1.3/SHA256SUMS.txt) e execute `sha256sum -c SHA256SUMS.txt` na pasta dos downloads.

## Executar os métodos

Estas instruções iniciam **uma nova execução**. A [configuração da campanha](avaliacao/configuracao.json) registra os modelos, parâmetros de roteamento, versões do catálogo e identidade do índice histórico. Um índice recriado e novas respostas de APIs podem produzir resultados diferentes.

Com o ambiente virtual ativo, instale as dependências e crie o arquivo de configuração local:

```sh
python -m pip install -r requirements.txt
test -e .env || cp .env.example .env
```

O [`.env.example`](.env.example) documenta a chave do OpenRouter, o endereço do Ollama e a autenticação opcional do GraphDB. Preencha `OPENROUTER_API_KEY` para os exemplos de seleção por LLM. As chamadas ao OpenRouter podem gerar cobrança. O arquivo `.env` é ignorado pelo Git.

### Preparar a recuperação

**Comparadores.** Inicie o Qdrant em `http://localhost:6333` e o Ollama no endereço configurado em `.env`. O comando abaixo constrói uma coleção dedicada a partir do Turtle empregado para gerar o índice. Escolha um nome de coleção novo para preservar as existentes. [Qdrant local](https://qdrant.tech/documentation/quickstart/) · [Qwen3-Embedding no Ollama](https://ollama.com/library/qwen3-embedding)

```sh
sinapi_tmp=$(mktemp -d)
gzip -dc catalogo/fonte-indice.ttl.gz > "$sinapi_tmp/sinapi-fonte-indice.ttl"
ollama pull qwen3-embedding:4b
python -m src.chain_kg.seed_qdrant \
  --kg-path "$sinapi_tmp/sinapi-fonte-indice.ttl" \
  --collection sinapi-reproducao --dense-model qwen3-embedding:4b --dense-vector-size 1024
```

**Pipeline KG.** Crie um repositório vazio chamado `sinapi-reproducao` no GraphDB. Descompacte a exportação abaixo e importe o N-Quads no Workbench. O arquivo contém as triplas retornadas com inferência habilitada na campanha. [Importação no GraphDB](https://graphdb.ontotext.com/documentation/10.8/loading-data-using-the-workbench.html)

```sh
sinapi_grafo=$(mktemp -d)
gzip -dc catalogo/grafo-campanha.nq.gz > "$sinapi_grafo/grafo-campanha.nq"
printf '%s\n' "$sinapi_grafo/grafo-campanha.nq"
```

### Rodar um serviço antes do lote inteiro

Use o caso de Itapuranga para conferir a integração. Os exemplos recuperam até cinco candidatos e solicitam uma seleção final. As duas CLIs escrevem os resultados nas pastas `results/` dos respectivos módulos.

```sh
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
```

Troque `hybrid` por `dense` ou `sparse` para executar os outros comparadores. Para verificar apenas a recuperação local na baseline, acrescente `--disambiguation-mode rank`. Esse modo devolve o primeiro candidato da ordenação e dispensa o seletor por LLM. Use `--help` para listar as opções e `--list-models` para consultar os identificadores aceitos.

## Prompts e esquemas de resposta

Os links apontam para o código da versão `dissertacao-v1.4`. Os campos entre chaves são preenchidos com o texto do serviço, as opções do catálogo ou os candidatos recuperados, conforme a etapa.

| Método | Etapa | Prompt |
|---|---|---|
| Pipeline KG | Seleção de classe SINAPI | [`SINAPI_CLASSIFICATION_PROMPT`](https://github.com/rrdls/sinapi-entity-linking/blob/dissertacao-v1.4/src/chain_kg/pipeline.py#L602) |
| Pipeline KG | Seleção de grupo funcional | [`FUNCTIONAL_GROUP_CLASSIFICATION_PROMPT`](https://github.com/rrdls/sinapi-entity-linking/blob/dissertacao-v1.4/src/chain_kg/pipeline.py#L638) |
| Pipeline KG | Seleção de caderno técnico | [`CADERNO_CLASSIFICATION_PROMPT`](https://github.com/rrdls/sinapi-entity-linking/blob/dissertacao-v1.4/src/chain_kg/pipeline.py#L680) |
| Pipeline KG | Seleção de componente por caderno | [`CLASS_COMPONENT_RESOLUTION_PROMPT`](https://github.com/rrdls/sinapi-entity-linking/blob/dissertacao-v1.4/src/chain_kg/pipeline.py#L770) |
| Pipeline KG | Extração de atributos | [`ATTRIBUTE_RESOLUTION_PROMPT`](https://github.com/rrdls/sinapi-entity-linking/blob/dissertacao-v1.4/src/chain_kg/pipeline.py#L817) |
| Pipeline KG | Seleção final do código | [Prompt em `disambiguate_global_kg`](https://github.com/rrdls/sinapi-entity-linking/blob/dissertacao-v1.4/src/chain_kg/pipeline.py#L2323) |
| Baseline semântica, lexical e híbrida | Seleção final do código | [`RERANK_PROMPT_TEMPLATE`](https://github.com/rrdls/sinapi-entity-linking/blob/dissertacao-v1.4/src/semantic_baseline/prompts.py#L12) |

Os dois métodos incorporam as [regras compartilhadas de desambiguação](https://github.com/rrdls/sinapi-entity-linking/blob/dissertacao-v1.4/src/disambiguation_prompt_common.py#L53). Os sete [esquemas JSON da avaliação](avaliacao/esquemas/) especificam os campos aceitos nas respostas.

## Onde encontrar cada parte

| Caminho | Conteúdo |
|---|---|
| [`src/chain_kg/`](src/chain_kg/) | Pipeline KG, prompts, consultas SPARQL e criação do índice usado pelos comparadores |
| [`src/semantic_baseline/`](src/semantic_baseline/) | Comparadores semântico, lexical e híbrido e decisão final |
| [`avaliacao/`](avaliacao/) | Dados de avaliação, configuração, esquemas de resposta e diagnósticos por recorte |
| [`catalogo/`](catalogo/) | Exportação do grafo consultado, fonte do índice textual e índice de cadernos |
| [`mapeamento/`](mapeamento/) | Onze consultas em quatro bases, fluxo de seleção e síntese dos 117 relatórios, com identificação dos 35 mais próximos |

## Contribuições e citação

Para relatar um problema, abra uma [issue](https://github.com/rrdls/sinapi-entity-linking/issues/new) com a versão do repositório, o comando executado e, quando aplicável, o `chunk_id` afetado. Para correções, envie um PR com a alteração e o comando usado para conferi-la.

Ao citar o código ou os dados, indique a versão consultada:

> Santos, Renato Ramos de Lima. *SINAPI Entity Linking: código e artefatos de avaliação*. Versão `dissertacao-v1.4`, UFSC, 2026. [Código e artefatos](https://github.com/rrdls/sinapi-entity-linking/tree/dissertacao-v1.4).

O código está publicado para consulta. O licenciamento formal ainda está pendente. Os originais conservam a atribuição indicada nas respectivas fontes.
