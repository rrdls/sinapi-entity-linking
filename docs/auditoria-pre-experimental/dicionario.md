# Dicionário dos artefatos de auditoria

## Configuração e identificação

| Arquivo ou campo | Conteúdo |
|---|---|
| `configuracao-nova.json` | Identidade da campanha, matriz de condições, parâmetros solicitados, versões do código, digests dos insumos, catálogo e coleção. O arquivo entregue registra uma pré-checagem, com zero inferências. |
| `campaign_id` | Identidade do diretório da nova execução. Um resultado só pertence à campanha se suas referências tiverem essa mesma identidade. |
| `manifest.json` | Plano de uma condição. Os campos `settings` e `inputs` registram a configuração, o fingerprint e o padrão de referência esperado de cada serviço. |
| `chunk_id`, `model_key`, `method`, `k` | Serviço, modelo solicitado, método de vinculação e limite de candidatos. A abreviação `model_slug` identifica o diretório do modelo. |
| `identidades-infraestrutura.json` | Ponteiros do diário do grafo, do manifesto do índice e do digest conferido após ler os pontos. |
| `index-archive.json` e `codes.json` | Configuração e versões observadas, manifesto do snapshot e dos vetores, relação dos códigos do índice e identificação dos elegíveis conforme as classes selecionadas. |

## Rastros e resultados processados

| Campo ou arquivo | Conteúdo |
|---|---|
| `results/.../<chunk_id>.json` | Resultado programático da condição, com situação, configuração, lista recuperada, decisão validada, padrão de referência e consumo atribuído. |
| `traces/.../<chunk_id>.json` | Rastro gravado pelo executor. Contém carimbo da condição, etapas em ordem, instruções processadas, saídas e referências aos diários e recibos. |
| `trace_id`, `campaign_relative_path` | Identificador e caminho do rastro relativo à raiz da campanha. A referência relativa permite verificar o arquivo após a transferência. |
| `decision_audit.execution_status` | `completed` para execução concluída, `failed` para falha e `not_executed` para dispensa, acompanhada do motivo registrado. |
| `structured_response`, `diagnostic`, `diagnostic_issues` | Resposta interpretada, explicações declaradas e problemas exclusivamente diagnósticos. A lista funcional continua registrada separadamente. |
| `selection`, `program_checks`, `functional_result` | Opções oferecidas, indicadas e aceitas, operações do programa e representação efetivamente utilizada após a validação. |
| `attributes`, `retrieval_attributes_after` | Atributos antes e depois das conferências, com origem textual, omissões, nulos, motivos de rejeição e correções quando aplicáveis. |
| `pipeline_result[].candidates`, `disambiguation.candidates` | Lista de recuperação e seleção final validada. A etapa dispensada por falta de candidatos fica registrada no rastro. |
| `base-individual.jsonl.gz` e CSVs derivados | Projeção compacta e indicadores calculados após o processamento. A primeira posição aceitável começa em 1. Na ausência de composição aceitável, o campo é nulo. |

## Registros brutos e recuperação

| Campo ou arquivo | Conteúdo |
|---|---|
| `retrieval-audit/runs/<id>.jsonl.gz` | Diário sequencial. Começa com o contexto do serviço e termina com a situação do registro. O rastro aponta para o arquivo e seu hash. |
| `retrieval-audit/objects/<prefixo>/<sha256>.gz` | Armazenamento comprimido por conteúdo. O ponteiro informa caminho, hash dos bytes descompactados, tamanho original e tipo de conteúdo. |
| `sparql_query`, `sparql_logical` | Comando GraphDB e resposta RDF4J observados, com situação e duração. Uma consulta atendida por cache referencia sua origem física. |
| `component_expansion`, `candidate_search`, `candidate_cut` | Expansão para componentes originais, ocorrências recuperadas, critérios de pontuação e ordenação, deduplicação, conflitos e aplicação de limites. |
| `branch_id`, `occurrence_order`, `query_id` | Identificador da ramificação, sequência de identificadores de ocorrências e consulta de origem. Duas ocorrências podem ter o mesmo código SINAPI. |
| `qdrant_query`, `qdrant_http`, `embedding_physical`, `embedding_logical` | Consulta e pontos com pontuação, troca HTTP quando observável, vetores gerados ou reutilizados. Para RRF, os rankings preliminares indisponíveis estão assinalados. |
| `qdrant_query.points`, `final_baseline_candidates`, `final_model_candidates` | Pontos e composições consolidadas, incluindo os dados formatados para a decisão final. Posições internas do diário começam em zero. |

## Chamada lógica, tentativa física e retomada

| Campo ou arquivo | Conteúdo |
|---|---|
| `call_id`, `attempt_id`, `response_id` | Identificadores de chamada lógica, tentativa física e resposta informada pelo provedor. Um retry conserva a chamada lógica e recebe seu próprio identificador de tentativa. |
| `NNNN-request.json`, `NNNN-response.json`, `NNNN-response.bin` | Bytes do corpo HTTP original. A extensão `.bin` conserva a resposta quando é necessário registrar separadamente uma projeção JSON. Os cabeçalhos de autenticação ficam fora dos registros. |
| `NNNN-reservation.json`, `NNNN-receipt.json` | Reserva antes do envio e recibo após a resposta ou falha. O recibo informa o SHA-256 dos corpos, códigos HTTP, modelos, rota, uso, duração e estado do custo quando conhecidos. |
| `invocation` | Identidade estável da chamada na etapa. Combina o contexto da ramificação ou da condição com a ordem local da chamada. A retomada exige o mesmo corpo. |
| `reuses.jsonl` | Registro da tentativa lógica que usou uma resposta já arquivada na mesma campanha. O campo `source_call_id` aponta para a chamada original. |
| `envios-simulados/<modelo>.jsonl` | Registro independente do servidor simulado no teste concorrente. Existe na fixture de auditoria. Permite comparar envios únicos, recibos e reaproveitamentos. |
| `barreira/*.json`, `resultado-verificacao.json` | Pontos de interrupção dos quatro processos e balanço final, com hashes dos arquivos presentes antes da interrupção. |
| `<trace>.json.<sha256>.retomada` | Cópia em bytes de um rastro anterior ainda sem resultado concluído. Fica junto do rastro ativo, para manter as referências relativas ao diário. |
| `estado.json`, `lotes/*.json` | Situação global do executor e pontos de acompanhamento. Uma ausência de recibo mantém indeterminado o resultado da tentativa física. |

Os valores, serviços e provedores nos exemplos são sintéticos. As justificativas são saídas declaradas. A ausência de um campo, um valor nulo, a ausência de candidatos e uma abstenção são situações distintas.
