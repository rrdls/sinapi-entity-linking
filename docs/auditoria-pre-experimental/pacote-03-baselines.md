# Pacote 3 — Baselines e condições de execução

A instrumentação observa as três modalidades de busca, com as mesmas operações de recuperação, os mesmos limites, filtros, ordenação, deduplicação e parâmetros do codificador. O executor registra a busca realizada antes de entregar candidatos pré-computados ao pipeline. O resultado da condição referencia esse diário, e o rastro da decisão final registra a duração observada e a lista apresentada ao modelo.

## Evidências e implementação

| Arquivo | Artefatos e operações |
| --- | --- |
| `src/baseline_audit.py` e `src/sinapi/qdrant_simple.py` | Vetores, filtros, limites e critérios. Corpo e resposta HTTP do Qdrant pelo cliente remoto. Pontos completos e escores antes da conversão, ordenação e deduplicação. Evolução da lista até o corte. |
| `src/semantic_baseline/{pipeline,benchmark_runner}.py` | Registro da entrada, conversão, tempo de recuperação, vínculo com os candidatos pré-computados e texto já enviado na desambiguação. |
| `analises/campanha-gemini-20261126/executar.py` | Vínculo da recuperação externa com serviço, método, modelo e k. Cache de embeddings com os limites já empregados. Consultas lógicas e físicas do cache SPARQL, origem do resultado reaproveitado e duração da operação. |
| `analises/refinamento-pipeline-30-obras-20261128/executar_independente.py` e `src/decision_audit.py` | Corpo do envio, resposta original, recibo e reserva. Vínculos de tentativa antes do envio e de tentativa recebida e interpretada. Status HTTP original e status processado, custos, tokens, espera e motivo de encerramento. |
| `src/evaluation_kg/index_archive.py` | Snapshot nativo, pontos com vetores e metadados, resumos de integridade, configuração, versões e comparação dos códigos elegíveis com a representação arquivada do grafo. O arquivamento é administrativo e usa a coleção em estado quiescente. |
| `scripts/apurar_consumo_fisico.py` | Contagem das tentativas registradas uma única vez, dos reaproveitamentos lógicos e das reservas pendentes. Campos ausentes ficam fora da soma correspondente, com indicação da cobertura. |

O escore antecede a conversão em documento e permanece nos artefatos de recuperação. O texto enviado à desambiguação não recebeu escores adicionais. As duas buscas preliminares da modalidade híbrida são definidas no mesmo pedido RRF. Estão disponíveis seus vetores, filtros e limites e todos os pontos e escores da resposta fundida. O Qdrant não devolve nessa operação as listas preliminares individuais, nem a decomposição de cada escore. As consultas das outras baselines são execuções separadas e não representam as listas preliminares internas da híbrida.

O diário de codificação registra o texto integral, a janela declarada no selo da coleção e o vetor. Nas chamadas HTTP do Ollama, a resposta original conserva a contagem de tokens e indicadores de truncamento quando retornados. Sem indicação do serviço, a ocorrência de truncamento permanece desconhecida. O texto e a identidade do modelo permitem estimar comprimento com o tokenizador posteriormente. Os dados reais de truncamento dependem da resposta da versão implantada. A configuração de contexto e o parâmetro de truncamento foram preservados.

## Comparações possíveis e limites

Os diários podem ser agrupados por serviço, modalidade e k para examinar a variação entre modelos e por serviço, modelo e modalidade para comparar os limites. A comparação pode ir do texto e dos vetores às opções, aos escores e à lista final. Uma ocorrência fora do retorno do servidor não tem posição nem escore observado.

A comparação entre chamadas de desambiguação usa os corpos de envio, o identificador da etapa e a tentativa efetivamente interpretada. Modelo solicitado, provedor ou modelo devolvido e configuração de cache são registrados conforme suas fontes. O cache de prefixos do serviço só pode ser caracterizado pelos metadados disponíveis. As opções recuperadas e os metadados inerentes aos métodos permanecem distintos.

O snapshot é nativo e a varredura de pontos é registrada separadamente. O relatório de arquivamento confere a identidade da coleção antes e depois da operação, e o arquivo de pontos tem um resumo da sequência completa observada. A igualdade de configuração e quantidade de pontos isoladamente não detecta todas as alterações concorrentes de payload ou de vetor. A validação de estabilidade em serviço real depende dos manifestos da preparação e dos controles do Pacote 4. Nenhum snapshot foi criado em infraestrutura real nesta entrega.

Os objetos de recuperação são comprimidos por conteúdo. Diários de busca acrescentam os vetores, os resultados e a projeção do SDK, e por isso geram E/S local adicional. A duração local foi observada nas amostras simuladas. O impacto real sobre espaço e tempo será medido no piloto. Este pacote não criou chamadas adicionais de recuperação nem de inferência. O executor da nova campanha segue impedido de reutilizar respostas históricas. A integridade das retomadas e a aprovação do orçamento são verificadas no Pacote 4.
