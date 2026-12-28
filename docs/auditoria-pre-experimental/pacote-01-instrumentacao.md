# Pacote 1 — Instrumentação dos prompts, esquemas e decisões

A instrumentação abrange a seleção de classe, grupo funcional, caderno técnico e componente normalizado, a extração e conferência de atributos e a decisão final do CostLink-KG. As baselines semântica, lexical e híbrida usam o mesmo diagnóstico da decisão final. O pacote foi verificado offline. O piloto e a campanha ficam para depois dos demais pacotes da auditoria.

## Prompts e esquemas

Os prompts originais recebem um bloco final chamado `REGISTRO DIAGNÓSTICO`. No esquema de saída, `diagnostico` é um campo separado das seleções e dos pares de atributo e valor. As listas originais, os identificadores admissíveis e os limites continuam nos campos funcionais originais. Nas condições experimentais, a decisão final continua limitada a um código.

Nas seleções, o diagnóstico inclui justificativa geral, lacunas e avaliações breves. Cada avaliação pode referenciar vários identificadores e indicar trechos de evidência. As categorias descrevem contradição percebida, divergência de objeto ou atividade, informação insuficiente, equivalência percebida, menor sustentação, outros motivos e ausência de avaliação individualizada. Essas categorias não definem desempates ou abstenções.

Na extração, `indicacoes` relaciona o atributo e seu valor a um trecho, à origem da evidência e à eventual normalização declarada. `caracteristicas_sem_par_admissivel` registra informações reconhecidas que permanecem fora do mapa de busca. O programa continua usando os pares funcionais `name` e `value`.

A interpretação local aceita a decisão funcional mesmo se o diagnóstico estiver ausente, incompleto ou inconsistente. O programa verifica as referências diagnósticas separadamente. A ausência de uma avaliação individualizada pode ser identificada sem exigir que o modelo invente um motivo.

## Registros produzidos

- O rastro vincula a etapa aos recibos pelo `call_id` e pelo `attempt_id`. O ID devolvido pelo provedor, quando existe, também é registrado. Reaproveitamentos registram o vínculo à resposta já arquivada. O transporte da campanha conserva o corpo da requisição e o JSON da API em seus arquivos originais, inclusive campos auxiliares retornados. Os cabeçalhos de autenticação ficam fora dos artefatos.
- `structured_response` conserva a resposta interpretada antes da conferência. O diagnóstico declarado e suas inconsistências ficam em `diagnostic` e `diagnostic_issues`. `selection` relaciona as opções oferecidas, indicadas, não indicadas, aceitas e sem avaliação individualizada. `functional_status` e `diagnostic_status` são independentes.
- `program_checks` registra a função responsável, os valores originais e resultantes, as posições, e os motivos da rejeição, deduplicação, normalização ou limitação. As posições são índices a partir de zero. Uma opção não examinada após atingir um limite fica marcada como limitada, sem receber um diagnóstico retrospectivo de admissibilidade.
- A conferência de atributos distingue atributos omitidos, campos de valor omitidos, valores explicitamente nulos, pares inadmissíveis, duplicidades, valores divergentes e combinações incompatíveis. A busca registra o mapa empregado e eventuais correções dimensionais, com o valor anterior, o valor aplicado e a regra. O rastro também registra o ordenamento, os conflitos, a deduplicação e a limitação da recuperação.
- `not_executed` discrimina etapas que ficaram sem chamada e indica o motivo. Uma abstenção é registrada como decisão que chegou a ser executada, com lista de seleção vazia. Nos cinco limites, as etapas realmente compartilhadas conservam o mesmo identificador de chamada.

## Arquivos e funções

| Arquivo | Alterações |
| --- | --- |
| `src/decision_audit.py` | Esquemas diagnósticos, complementos dos prompts, auditoria programática e associação de tentativas às etapas. |
| `src/chain_kg/pipeline.py` | `_invoke_structured`, `LocalTraceRecorder`, seleções e extração, `_filter_sinapi_class_result`, `_merge_functional_group_results`, `_filter_caderno_result_by_entries`, `_filter_component_result`, `_validated_attributes`, `_coerce_disambiguation_result` e conferência do código final. Os fluxos simples e com limites compartilhados usam a mesma conferência de componentes. |
| `src/semantic_baseline/pipeline.py` | Diagnóstico da decisão final das três modalidades, `_coerce_rerank_result`, `_selected_candidates` e registro da ausência de chamada. |
| `src/chain_kg/benchmark_runner.py` e `src/semantic_baseline/benchmark_runner.py` | Registro das etapas não alcançadas em caso de erro, com preservação das etapas compartilhadas já registradas. |
| `analises/refinamento-pipeline-30-obras-20261128/executar_independente.py` | Vínculo direto entre etapas e recibos, preservação do conteúdo da API e reuso baseado na validade funcional. O manifesto recebe a impressão digital da implementação, protegendo os resultados históricos contra mistura com a nova instrumentação. |
| `src/evaluation_kg/benchmark_artifacts.py` | Inclusão dos módulos de diagnóstico e esquema na impressão digital do código. |
| `tests/evaluation_kg/test_decision_audit.py` | Respostas e transporte simulados, incluindo os quatro modelos, as três baselines, o compartilhamento de etapas e as comparações funcionais. |
| `tests/chain_kg/test_intermediate_unlimited.py` e `tests/chain_kg/test_service_focus.py` | Atualização dos dublês para o novo contrato do SDK, mantendo as verificações dos limites e do escopo textual. |

## Alcance e teste futuro

Os artefatos HTTP originais estão disponíveis quando o transporte instrumentado da campanha é usado. Em outros transportes, o rastro conserva o que o SDK expõe, que pode ser um subconjunto da resposta HTTP. Artefatos históricos permanecem com seus identificadores originais. Uma interrupção antes da persistência pode deixar um recibo ou uma resposta indisponível, e o rastro registra essa limitação. Os ensaios históricos que chamam o extrator de atributos isolado sem conferência de catálogo conservam o prompt e o esquema anteriores.

A ampliação das instruções e dos esquemas pode alterar as respostas geradas, mesmo com as mesmas regras de seleção e configurações de inferência. As justificativas são declarações do modelo. As verificações offline demonstram a equivalência do processamento ao receber os mesmos campos funcionais, dentro dos cenários examinados. No futuro piloto, medir os tokens de entrada e saída por etapa e por modelo, com as mesmas configurações, e verificar também a completude diagnóstica, o tamanho dos artefatos e possíveis efeitos no término das respostas. Nenhuma chamada adicional foi executada neste pacote.
