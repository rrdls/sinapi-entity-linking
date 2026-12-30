# Perfil diagnóstico da próxima campanha definitiva

O perfil `campos-descritivos-20261229` integra o congelamento da próxima campanha. O executor lê o perfil congelado e o repassa aos quatro processos de modelo. Uma execução com prompts diferentes requer um novo diretório e uma nova identidade experimental. Os validadores reconhecem o formato anterior pelos esquemas HTTP arquivados.

| Operação | Campos do perfil aprovado |
|---|---|
| Seleções de classe, grupo, caderno e componente | `motivo_da_escolha` em cada indicação. O objeto `diagnostico` contém `motivo_da_selecao_vazia`, `informacoes_ausentes` e `motivos_de_nao_selecao`. |
| Extração de atributos | `attributes` e `rationale`, com vínculo HTTP e conferência programática no rastro. |
| Decisão final do CostLink-KG e das três baselines | `candidates` com até um código e `justificativa_geral` de até duas frases. |

A regra do componente normalizado usa `motivo_da_escolha`, em conformidade com o esquema. No ensaio de desenvolvimento, essa única linha ainda mencionava a chave antiga `rationale`. A extração de atributos usa o formato funcional testado e fica fora do denominador de cobertura dos campos diagnósticos. Na decisão final, campos diagnósticos ausentes ou incompatíveis são registrados separadamente do desfecho funcional.

Os prompts históricos em `avaliacao/prompts/` pertencem à publicação de referência. Os textos efetivos do novo perfil são gerados pelo código e ficam registrados com os corpos enviados. A pré-checagem com `--new-campaign --preflight` usa a publicação definitiva dos insumos e requer um diretório próprio. A execução real requer a escolha explícita do escopo e os limites financeiros e operacionais autorizados.

## Verificação

A pré-checagem com o grafo e o índice locais conferiu os 862 serviços, as 80 condições e a previsão de 68.960 resultados. O teste integrado simulou os 160 resultados do lote de dois serviços com quatro processos, cobriu o CostLink-KG e as três baselines e conciliou 182 chamadas simuladas. A reapuração offline de 368 respostas do braço aprovado confirmou a interpretação do conteúdo arquivado. A comparação dos prompts detectou somente a atualização da chave na instrução do componente normalizado descrita acima.

A suíte offline obteve 234 aprovações, incluindo a interrupção e a retomada concorrente no CostLink-KG e nas baselines, com ambos os perfis. Os testes conferiram também registros do piloto anterior. Não foram enviadas chamadas reais aos modelos.

## Operação da rodada integral

O congelamento inclui a capacidade operacional usada no encerramento da rodada anterior.

| Modelo | Serviços simultâneos | Serviços por lote |
|---|---:|---:|
| Gemini 3.1 Flash-Lite | 20 | 30 |
| GPT-5.4 nano | 16 | 20 |
| Qwen3.8-Flash | 20 | 30 |
| Inkling 2 Mini | 16 | 20 |

Os quatro modelos executam em paralelo. O executor conserva a política de até quatro tentativas por rodada para falhas técnicas elegíveis. Os lotes pendentes voltam para a fila. Tentativas de desfecho indeterminado permanecem bloqueadas para repetição automática.

No WSL desta máquina, a operação integral usa `--full-campaign --parallel-models --min-free-gib 8 --storage-volume /mnt/c`. O volume montado adicional entra na conferência antes do início e de cada chamada. O painel local na porta 8765 consulta o diretório da nova rodada e lê os resultados ali persistidos. O executor não agenda relatórios parciais nem backups no D:.

Na conferência operacional, a suíte offline com as amostras arquivadas passou com 236 testes aprovados. A pré-checagem após o reinício confirmou o grafo, o índice, o codificador e os 80 manifestos com 862 serviços por condição. O painel foi iniciado com os 68.960 resultados previstos, zero resultados concluídos e nenhum recibo físico na nova pasta.
