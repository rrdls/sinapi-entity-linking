# Double-check final de prontidão pré-experimental

## 1. Sumário executivo

**A revisão `9011623` ainda não está apta a iniciar o piloto pago.** A suíte publicada passou integralmente, mas testes adicionais reproduziram a repetição de uma chamada já concluída após a perda isolada da reserva, a admissão de uma retentativa com evidência anterior corrompida e a rejeição, pelo gate, de uma indicação inadmissível que o CostLink-KG havia normalizado e registrado corretamente. Também foi possível aprovar um lote sintético com divergência entre o conteúdo original de uma resposta e os dados de diagnóstico ou consumo utilizados pelo validador.

A apuração de consumo contém uma divergência separada. A média por campo completo substitui, nas colunas principais, a média da Seção 6.5.4 para serviços com telemetria disponível, inclusive parcial. A campanha histórica dispõe da cobertura necessária para seus números publicados. A diferença demonstrada é prospectiva e pode ser resolvida na apuração com os dados brutos. O código de produção, a dissertação e os artefatos históricos foram preservados. Foram realizadas zero chamadas pagas.

## 2. Escopo, fontes e revisões auditadas

| Revisão | Papel na conferência |
|---|---|
| `c77e24f` | Implementação antes dos quatro pacotes de instrumentação. |
| `7c4e6ea` | Implementação com os quatro pacotes concluídos. |
| `4d27f79` | Revisão com prova de retomada concorrente. |
| `d6fbca8` | Três relatórios da auditoria integrada e os testes que fundamentaram os achados. |
| `90116235bbdc8c418791cbf95555acbb0a025f37` | Código efetivamente testado para este parecer. A referência pública e o checkout isolado apontaram para o mesmo SHA. |
| `avaliacao-definitiva-2026-12-25` | Publicação do acervo e dos resultados históricos, commit `41815437a0c5aca5e027fc0b1f939a0f16c6907b`. |

A comparação incluiu o relatório de fechamento, os quatro pacotes de instrumentação, os recortes complementares A–D, o manuscrito completo e seus apêndices, a base individual histórica, as requisições e respostas históricas exportadas e as execuções sintéticas. Entre `d6fbca8` e `9011623` há 23 arquivos alterados de evidência, persistência, controle de retentativas, apuração, testes e documentação. Os módulos de geração de prompts, os esquemas de seleção e os algoritmos das duas famílias de métodos não integram esse diff. O executor, os scripts de verificação e os testes necessários estão no repositório público. O checkout histórico e o exemplo sintético mais antigo são insumos externos de teste, com instruções de localização no relatório de fechamento e na seção 5 deste relatório. [Implementação auditada](https://github.com/rrdls/sinapi-entity-linking/tree/90116235bbdc8c418791cbf95555acbb0a025f37) · [Relatórios integrados](https://github.com/rrdls/sinapi-entity-linking/tree/d6fbca8e401a0f59fd18415db11013e7e47e857b/docs/auditoria-pre-experimental/auditoria-integrada-final) · [Publicação definitiva](https://github.com/rrdls/sinapi-entity-linking/tree/avaliacao-definitiva-2026-12-25)

O ambiente instalado usou Python 3.13.5, pytest 9.2.0, httpx 0.28.1, httpcore 1.0.9, OpenAI SDK 2.38.0, Pydantic 2.13.4, jsonschema 4.26.0, LangChain Core 1.4.0, langchain-openai 1.2.2, langchain-qdrant 1.1.0, qdrant-client 1.18.0, requests 2.34.2, rdflib 7.6.0, fastembed 0.8.0 e ollama 0.6.2. A suíte foi reexecutada no checkout público limpo com namespace de rede separado, sem rotas IP, e com o bloqueio adicional de sockets IPv4 e IPv6 do repositório. Os dados sintéticos foram gravados em diretórios descartáveis. A verificação de infraestrutura foi uma leitura separada, limitada aos serviços locais. Os registros locais estão em `consolidados/.execucao/double-check-final/`.

## 3. Preservação do delineamento experimental

- A recontagem das 68.960 chaves confirmou 80 condições de 862 serviços, 30 obras, 601 entradas de memoriais/especificações e 261 de quantitativos. As onze classes são PARE, PISO, REVE, PINT, ESQV, IMPE, COBE, PAVI, DROP, INHI e INEL. Os métodos são CostLink-KG e as baselines semântica, lexical e híbrida. Os valores de k são 5, 10, 15, 20 e 25. Os 13 hashes foram recalculados diretamente dos blobs Git da tag definitiva e conferidos contra os arquivos locais, incluindo o padrão de referência, os materiais A02, a proveniência e o catálogo. A suíte confirmou rejeição de texto ou A02 alterado antes do processamento e rejeição de mudanças na configuração congelada.
- O registro mantém Gemini 3.1 Flash-Lite, GPT-5.4 nano, Qwen3.8-Flash e Inkling 2 Mini, com limite de geração de 8.192 tokens. Nano usa a rota `openai/flex`, sem fallback e sem temperatura enviada. Gemini usa tier flex e temperatura zero. Qwen tem raciocínio com limite configurado de 4.096 tokens. Gemini, Nano e Inkling têm esforço médio. As 182 requisições do piloto sintético confirmaram modelo, parâmetros e restrições de provedores da publicação, com 50 corpos por Gemini, Nano e Qwen e 32 por Inkling. A verificação futura deve observar o que o provedor retornou individualmente.
- O diferencial executado nas quatro revisões de código produziu oito condições sintéticas, 11 consultas SPARQL, seis listas Qdrant e 14 prompts. De `7c4e6ea` até `9011623`, as saídas comparadas são idênticas, com SHA-256 `33ec406af5f53e2b2f070585986feb30733c87028aa635857cfdfdccee7485f3`. Entre `c77e24f` e as versões instrumentadas, o diferencial conserva as consultas, as listas e os resultados com respostas fixas. A diferença nos prompts é o apêndice diagnóstico introduzido pelos quatro pacotes. O caso diferencial inclui dois ramos, correção de 40 para 50 MM, filtros, empate e deduplicação. As suítes testam ainda ausência de atributos, resultados vazios, expressões nulas, abstenções e seleções inadmissíveis. A substituição do gold na fixture preserva corpos enviados, consultas e decisões.
- Foram preservadas as estratégias de cache do prefixo, buscas e embeddings, e o compartilhamento das etapas iniciais do CostLink-KG entre valores de k. A retomada estrita adiciona uma verificação de identidade da chamada. Alterações de persistência e recuperação operacional distinguem-se da instrumentação incluída nas revisões iniciais. A equivalência com respostas fixadas não permite inferir igualdade das futuras respostas dos modelos.
- O GraphDB local retornou o digest histórico `aa6c4ddea4d52367db30467881ca4739dee85ca267691c564f4f0e55ad702fc4`, com 271.522 declarações no snapshot. A coleção Qdrant `costlink-corrigido-pt` tinha 9.864 pontos, vetor denso de 1.024 dimensões com cosseno e representação esparsa IDF. A varredura somente de leitura confirmou o SHA-256 `f521190ce4ab83da637d43d87ae2681ed0c6e8a94ca8f343c353a1dc418ccf5b` do arquivo da pré-checagem pós-campanha. O recorte elegível contém 5.535 composições. A evidência comprova a continuidade desde a pré-checagem posterior. A publicação histórica autentica fonte, semeamento e configuração, sem digest independente para cada vetor então usado. O índice não foi reconstruído.
- Ollama 0.23.3 informou `qwen3-embedding:4b` com digest `df5bd2e3c74cd8d069d21dc038f1b359fcdc9458fce1c99bd43c9eb1518ff907`. O processo estava descarregado. A janela de 4.096 tokens registrada historicamente, a janela efetiva do processo carregado e o limite da arquitetura são grandezas distintas. A observação do processo carregado permanece reservada ao piloto.

## 4. Conferência individual dos 13 achados anteriores

| Achado | Estado no double-check | Evidência e ação recomendada |
|---|---|---|
| C01 — Integridade semântica | **Bloqueador do piloto** | Os negativos originais sobre ausência de decisão, SPARQL, ramificação, ordem e vínculo HTTP foram rejeitados. O controle novo aceita diagnóstico e total de tokens divergentes do corpo original. Comparar conteúdo declarado com a resposta original e derivar a telemetria da mesma fonte que certifica a decisão. Ver DC03. |
| C02 — Parada compartilhada | Resolvido nos cenários exercitados | A sinalização bloqueou três trabalhadores irmãos, manteve a liquidação das reservas admitidas e interrompeu novas reservas após erros de arquivo, diário, serialização e margem de disco. Nos cenários concorrentes, os quatro processos recuperaram apenas as respostas anteriores disponíveis. Retestes de durabilidade após desligamento físico não foram realizados. |
| C03 — Autenticidade do congelamento | Resolvido para as fontes publicadas. Limitação aceita para os vetores históricos | Os 13 hashes independentes, a validação de 862 IDs e as 80 condições foram conferidos. A identidade atual do grafo coincide com a histórica. O índice coincide com a varredura posterior, sem prova retrospectiva independente ponto a ponto. Manter a verificação dos artefatos de restauração e da coleção antes de cada execução. |
| C04 — Retentativas | **Bloqueador do piloto** | Quatro tentativas totais foram conservadas em três retomadas com falhas conhecidas. A perda de uma reserva permite repetir resposta persistida. Uma falha recuperável com corpo anterior corrompido também foi aceita para retentativa. Há divergência adicional entre JSON sintaticamente válido e funcionalmente interpretável. Ver DC01, DC02 e DC05. |
| A01 — Consumo | **Bloqueador da campanha integral** | O zero estrutural participa do denominador planejado para chamadas. As colunas principais de tokens passam a usar casos completos por campo, em vez dos serviços com telemetria disponível da Seção 6.5.4. Manter novos indicadores como complementares e restaurar os indicadores da dissertação antes da apuração definitiva. Ver seção 8. |
| A02 — Qualidade diagnóstica | **Pendente do piloto**, após DC03 | Existe métrica formal e contagem de evidências localizáveis. Validar a qualidade substantiva separadamente e revisar referências admissíveis, motivos, citações e cobertura por tipo de operação. A validação depende da fidelidade dos campos ao conteúdo bruto. |
| A03 — Validador do piloto | Resolvido quanto ao escopo. A confiabilidade depende de DC03 | Validou 2 × 80 e distinguiu 40 resultados do CostLink-KG e 120 das baselines. Rejeitou falta, duplicidade, excesso, identidade divergente, rastro ausente, envio indeterminado, resposta órfã e alteração no teto de geração do manifesto por condição. O resultado completo do validador não basta se o gate aceita telemetria divergente. |
| A04 — Codificador e coleção | **Pendente do piloto** | Digest, arquivo pré-experimental e dimensão local verificados. Confirmar processo carregado, janela realmente usada e indícios disponíveis de truncamento, com o índice e a configuração mantidos. |
| A05 — Indicação inadmissível | **Bloqueador do piloto** | As três baselines e o CostLink-KG classificaram um código externo sem retentativa e com contribuição zero ao acerto. A indicação com espaços externos foi tratada corretamente pela lógica da vinculação e rejeitada indevidamente pelo gate. Ver DC04. |
| B01 — Justificativas declaradas | Limitação aceita | O material permite comparar justificativas e evidências textuais. Uma declaração do modelo não demonstra a causa da decisão. Manter interpretação descritiva e reconhecer campos opcionais ausentes. |
| M01 — Escala | **Pendente do piloto** | A apuração sintética em regime integral foi exercitada. A quantidade de arquivos, memória concorrente, tamanho dos registros reais e esforço de restauração precisam ser medidos. Ver seção 10. |
| M02 — RRF | Limitação aceita | O cliente registra os parâmetros de prefetch e a lista fusionada. Rankings internos separados permanecem indisponíveis. Preservar a interface e os limites de recuperação. |
| M03 — Estados da tentativa | Resolvido no caminho normal. **Bloqueador do piloto** no caminho de evidência perdida | Os marcos de reserva, envio, recepção e recibo foram verificados com falhas injetadas. A retomada ainda precisa reconciliar todos os objetos existentes antes de permitir outro envio, inclusive quando um marco está ausente. Ver DC01 e DC02. |

## 5. Testes e resultados

| Grupo | Coletados | Executados | Aprovados | Reprovados | Ignorados |
|---|---:|---:|---:|---:|---:|
| Suíte publicada na revisão exata, rede isolada | 165 | 165 | 165 | 0 | 0 |
| Sondas adicionais de integridade, retentativa, congelamento, consumo e operação | 16 | 16 | 16 | 0 | 0 |
| Ensaio adicional sobre decisões do CostLink-KG no executor | 1 | 1 | 1 | 0 | 0 |

Os testes adicionais com `reproduz` no nome confirmam a ocorrência de problemas. A aprovação desses testes significa que o contraexemplo foi reproduzido. A suíte levou 59,85 s e emitiu 28 avisos de depreciação, principalmente AnyIO/pytest, Qdrant e rdflib. As sondas e o ensaio CostLink-KG levaram 24,72 s e 7,71 s respectivamente, cada execução com aviso de compatibilidade AnyIO/pytest. Nenhum teste dependente das fixtures configuradas foi ignorado. O XML e os logs estão na pasta de evidências. As duas interrupções foram reexecutadas dentro dos 165 testes, com 100 envios simulados únicos por cenário. O primeiro cenário recuperou 36 respostas e o segundo recuperou quatro. Resultados, recibos e rastros previamente persistidos foram conferidos pelos respectivos hashes.

No ensaio adicional CostLink-KG, um único serviço foi processado em cinco limites com duas indicações inadmissíveis, dois acertos e uma abstenção. Um dos acertos veio com diagnóstico inválido. Todas as cinco respostas foram recuperáveis com o corpo persistido. O contador externo registrou 25 envios simulados únicos nas 20 condições do serviço e modelo, incluindo as três baselines. A rejeição indevida de um dos resultados ocorreu durante a conferência da evidência. A lógica de vinculação já havia rejeitado a indicação externa à lista.

A diversidade histórica foi conferida com 250 respostas originais vinculadas nos pacotes de investigação. A amostra selecionou, por modelo, classe, origem, etapa e desfecho, os casos de maior lista e entrada mais extensa, e incluiu o caso com o maior número de ramificações no recorte. Abrangeu as onze classes, ambas as origens, os quatro modelos, CostLink-KG e híbrida, sete etapas, listas de até 25 candidatos, uma entrada com 484 sequências de palavra e um caso de sete ramificações. A amostra excluiu 95 vínculos ambíguos no universo consultado. As 250 respostas foram interpretadas pelos esquemas funcionais. Vinte e seis continham nulos explícitos. A amostra tinha os quatro campos de tokens observáveis e, portanto, os formatos com telemetria parcial e os diagnósticos novos foram ensaiados em simulação. Essa releitura não atribui diagnósticos novos ao histórico e não mede a validade do gate completo em 250 novas execuções. Semântica e lexical foram verificadas nos testes diferenciais e no lote integral sintético.

### Reprodução offline

Execute no checkout de `9011623` com as dependências instaladas. A fixture histórica vem da tag. A fixture `interrupcao-baseline/execucao` vem do pacote sintético anterior, ou de uma repetição bem-sucedida do teste concorrente correspondente, preservando sua pasta `execucao`. No projeto, o exemplar anterior está em `consolidados/.execucao/auditoria-independente-4p/entrega/03-Execucoes-simuladas/interrupcao-baseline/execucao`.

```bash
export COSTLINK_DEFINITIVE_FIXTURE=/caminho/checkout-da-tag
export COSTLINK_AUDIT_FIXTURE=/caminho/interrupcao-baseline/execucao
export PYTHONPATH=tests/offline:src:.:scripts:tests/auditoria_integrada:tests/evaluation_kg
unshare --user --map-root-user --net python -m pytest -q \
  tests/auditoria_integrada tests/evaluation_kg tests/chain_kg \
  tests/auditoria_double_check
unshare --user --map-root-user --net python \
  tests/auditoria_double_check/sondar_historico.py \
  "$COSTLINK_DEFINITIVE_FIXTURE" /caminho/pacote-complementar-insumos-investigacao-resultados.zip
```

Para repetir o diferencial, execute `tests/auditoria_integrada/diferencial.py arquivo.json` apontando o `PYTHONPATH` para `src` da revisão em exame, com o bloqueio de rede ativo. Extraia `comparacao-requisicoes.csv` do pacote complementar para uma cópia descartável e passe-a como segundo argumento a `tests/auditoria_integrada/conferir_historico.py`, após `avaliacao/apuracao/base-individual.csv.gz` da tag. A saída da amostragem publica contagens, sem copiar corpos de requisição, credenciais ou entradas históricas para o relatório.

## 6. Regressões e novos problemas

| Identificador e classificação | Reprodução e impacto | Recomendação |
|---|---|---|
| DC01 · **Bloqueador do piloto** | `campaign_resume.recover_response` percorre reservas. Em cópia sintética, excluiu-se apenas `0001-reservation.json`, mantendo envio, resposta e recibo. O contador registrou dois envios para a mesma chamada lógica. O inventário final pode identificar a inconsistência depois do novo gasto. | Fazer reconciliação preventiva de todos os marcos, reservas e recibos da fila. Qualquer recibo ou envio sem a reserva correspondente deve bloquear nova chamada até conferência. Repetir o teste com perda isolada de cada marco e recuperar o caso com evidência completa sem novo envio. |
| DC02 · **Bloqueador do piloto** | Uma simulação retornou HTTP 503, gravou os artefatos e foi interrompida antes da retentativa. Um byte acrescido à cópia da resposta invalidou seu hash. A retomada aceitou a falha como antecedente de retry e admitiu o segundo envio. O SHA dos corpos é verificado no caminho de reaproveitamento de uma resposta de sucesso, em vez de ser também exigido para cada antecedente técnico relevante. | Usar uma conferência comum de identidade, estado e integridade para todo antecedente antes de contar uma tentativa ou admitir nova. Preservar a retentativa de falhas técnicas íntegras autorizada pelo pesquisador. |
| DC03 · **Bloqueador do piloto** | Em `campaign_integrity.validate_wire_step`, alterou-se somente o diagnóstico consumido pelo validador e recalculou-se o hash do rastro. O lote continuou completo. Em outra cópia, alterou-se `receipt.usage.total_tokens` de 35 para 56, mantendo a resposta original. O gate aceitou, e a média em uma condição de dois serviços passou de 35 para 45,5. | Conferir o diagnóstico com o JSON original e reconciliar campos de uso e custo com a resposta bruta. Tipos inválidos, valores omitidos e justificativas vazias devem continuar distinguíveis. Garantir que o validador mede a evidência original antes de admitir a campanha. |
| DC04 · **Bloqueador do piloto** | A resposta `{"candidates":[{"code":" 987654 ",…}]}` é interpretada pelo esquema funcional. O CostLink-KG arquiva a indicação, restringe o código de rejeição normalizado a `987654` e produz contribuição zero. `validate_final` compara diretamente essa forma com o código indicado que conserva os espaços. A saída, funcionalmente válida como indicação rejeitada, fica indisponível para a validação do lote. Com `987654` sem espaços, as quatro abordagens classificaram corretamente o desfecho nos ensaios. | Comparar indicação original, forma normalizada e operação de rejeição no mesmo vínculo. Preservar o conteúdo bruto, o motivo, a lista e a ausência de novo envio. Acrescentar um teste do lote que continue válido com a variação de representação. |
| DC05 · **Bloqueador da campanha integral** | Um 200 com `{"candidates":17}` é JSON válido. `completion_status` considera o conteúdo tecnicamente concluído porque é um objeto. O esquema funcional o rejeita. Na retomada, `reusable_response` bloqueia o reaproveitamento e não há retry automático na reprodução. Um 200 cujo conteúdo nem sequer é JSON é classificado como 502 e pode ser repetido até o limite autorizado. O caminho para objeto incompatível já era insuficiente em `4d27f79`. | Delimitar, com aval metodológico, quais falhas de esquema funcional são tecnicamente recuperáveis e testá-las mantendo recibos, custos e teto global. Abstenção, diagnóstico inválido com saída funcional válida e indicação inadmissível preservam a decisão já produzida. |
| DC06 · **Bloqueador da campanha integral** | `campaign_consumption.consumption` deixa invisível, nas colunas principais de média e desvio, a amostra de serviços com telemetria disponível conforme o manuscrito. Um ensaio produz média histórica 11 e média atual zero para os mesmos serviços. | Reproduzir a apuração descrita no manuscrito e acrescentar, em colunas distintas, cobertura, soma observada, média por casos completos e indicadores com denominador planejado. Ver seção 8. |
| DC07 · **Risco operacional comprovado. Bloqueador do piloto se o lançamento usar o executor sem a trava de escopo** | Com todas as dependências operacionais simuladas e sem executar a fila, a segunda chamada a `main` sobre a mesma pasta, ao omitir `--controlled-batch`, substituiu o escopo de dois serviços pelo acervo disponível. A implementação não exige confirmação separada para a promoção de escopo. | Vincular o lançamento do piloto a uma invocação que sempre inclua a seleção de lote, conforme seção 12, e usar diretório exclusivo. Antes da campanha integral, exigir promoção deliberada de escopo e registrar quem autorizou a execução. |

As reproduções usam apenas respostas simuladas e cópias descartáveis. O achado de integridade não é uma indicação de que os resultados históricos tenham sido alterados.

## 7. Matriz dos 27 questionamentos científicos

**I** significa derivável dos dados íntegros previstos. **P** significa dependência de telemetria ou limitação parcial. **V** significa validação empírica no piloto. **N** significa questão fora do desenho ou da interface. As marcações supõem o fechamento dos bloqueadores indicados.

| Questão | Evidência e exemplo de derivação | Cobertura |
|---|---|---|
| Q01 · Saldo pareado de acerto | `gold.json`, chave serviço–modelo–método–k e código validado. Na base histórica, CostLink-KG teve vantagem em 55 dos 60 contrastes. | I |
| Q02 · Ganhos e perdas com k | Juntar o mesmo serviço entre limites consecutivos. Em Gemini 10→15, a disponibilidade foi de 791 para 794, os acertos de 767 para 763, com sete ganhos e onze perdas. | I |
| Q03 · Tipos de transição | Cruzar `outcome`, `reason_empty`, lista e `invalid_disambiguation_codes`. As sondas distinguem saída vazia, inadmissível e falha técnica. DC04 condiciona o aceite de um caso normalizado. | I |
| Q04 · Composições aceitáveis e rank | Interseção ordenada das listas com o gold. A base permite cobertura integral da referência e primeira posição. | I |
| Q05 · Conservação de candidatos e escore | Cruzar código/ocorrência nos cortes, `final_model_candidates` e corpo. As fixtures mostram lista crescente e ordem variável. | I |
| Q06 · Diferenças entre requisições | Comparar entrada, esquema, parâmetros, candidatos, pontuações, ramos e hash do corpo pela tentativa original. No histórico, 256 transições de acerto com listas idênticas tinham corpo igual. | I para o corpo. P para campos externos omitidos. |
| Q07 · Causa de mudanças | Ordem, metadados e justificativas descrevem covariação. As respostas e justificativas de uma execução não identificam efeito causal isolado. | N |
| Q08 · Primeira perda de rota | Referência e grafo congelado, `branch_formed`, seleção aceitada e cortes. No recorte Nano, 84 dos 95 acertos da híbrida sem opção do CostLink-KG perderam a última rota nas quatro seleções iniciais. | I para reconstrução diagnóstica. |
| Q09 · Disponível, indicada ou rejeitada | Juntar `selection.offered/indicated/accepted`, `program_checks` e resposta original. Simulações cobrem deduplicação, correção e rejeição. | I para as operações observadas. |
| Q10 · Linhagem das ocorrências | Ligar SPARQL, cache, `candidate_search`, ramo e ocorrências nos cortes. Diferencial e injeção de ramificação ausente sustentam o cruzamento. | I |
| Q11 · Texto que sustenta atributos | Usar `diagnostic.indicacoes`, entrada, origem declarada e mapa validado. Exigir fidelidade dos dados em DC03. Trecho localizado e pertinência técnica são medidas distintas. | P/V |
| Q12 · Pontuação, conflitos, deduplicação e corte | `candidate_cut.attribute_checks`, posições e origem da ocorrência. Distinguir descarte da ocorrência e perda de todo código. | I |
| Q13 · Correções e valores múltiplos | Identificar consultas antes/depois, valores RDF, mapa de atributos e candidatos. O diferencial conserva a correção 40→50 MM. | I para os efeitos observados. |
| Q14 · Acerto com disponibilidade comum | Intersectar os conjuntos de serviços com opções aceitáveis. Em Nano e híbrida, 611 comuns, 17 acertos exclusivos do CostLink-KG e 31 da híbrida. | I |
| Q15 · Informações sobre a composição vencedora | Código vencedor, seu JSON em ambos os corpos e o serviço original. Comparar descrição, atributos, escore, subitens e posição, se presentes. | I |
| Q16 · Motivos declarados | `diagnostic`, trecho original, oferta e justificativa. A cobertura e a substância devem ser aferidas no piloto após DC03. | P/V |
| Q17 · Ordem e escore da escolha incorreta | Rank e escore enviados, código aceito e primeira opção de referência. A apuração pode separar a categoria inadmissível. | I para valores e posições observados. |
| Q18 · Percurso das três baselines | `baseline_search`, vetores, Qdrant, documentos e lista final. A fixture reconstitui as três recuperações e o vínculo com a desambiguação. | I na fronteira da interface. |
| Q19 · Rankings internos da RRF | Os parâmetros das duas pré-buscas e a lista fusionada estão no rastro. Os rankings internos separados não são expostos. | N, limitação aceita. |
| Q20 · Variação por método e modelo | Comparar sequências, conjuntos e disponibilidade no mesmo serviço e k. Resultados saem de `listas-baselines-quatro-modelos.csv` e base individual. | I |
| Q21 · Janela e truncamento do codificador | Digest, dimensão, processo carregado, contagem e indicativo de truncamento, quando expostos. A consulta local encontrou o processo descarregado. | V/P |
| Q22 · Recortes por características | Proveniência, obra, classe, origem, extensão e cardinalidade. Reusar as regras de recorte da dissertação e o total válido de cada grupo. | I |
| Q23 · Métricas intermediárias e A02 | Referências A02, filtros de elegibilidade, rota e mapa de atributos. O grafo preserva a exposição a múltiplos rótulos. | I para os indicadores definidos. |
| Q24 · Consumo e cobrança | Ligar recibo à tentativa e condição, separar partilha, custo declarado e reserva, e medir cobertura. DC01–DC03 e DC06 requerem fechamento. | P para telemetria omitida. |
| Q25 · Tempo, cache e escalabilidade | Tempos por operação, tempo de parede, I/O, volume e indicadores de cache. Devem ser medidos no piloto real. | V |
| Q26 · Provedor, revisão e resposta | Corpo solicitado, `provider`, `response_model` e IDs retornados. No recorte histórico B, 232 associações sustentaram corpo, provedor e modelo iguais. | P para revisão ou rota não informada externamente. |
| Q27 · Interrupção e duplicidade | Reserva, marcos, recibo, rastro e reutilização. Os cenários nominais preservaram 100 envios únicos. DC01 e DC02 delimitam falhas adicionais. | P até fechar os bloqueadores e reconciliar envios indeterminados. |

No histórico, 89 abstenções e 65 escolhas incorretas ocorreram quando o CostLink-KG tinha opção aceitável em k = 15. Cinquenta e cinco das abstenções tinham listas inteiramente aceitáveis e sete tinham uma única opção aceitável. O cruzamento demonstra que o dado requerido é a relação entre lista apresentada, referência, decisão bruta e rejeição ou admissão, além do motivo de não execução quando aplicável. Para as etapas iniciais, a reconstrução usa a rota inteira de cada composição aceitável. A justificativa modelada pode ser juntada a esses dados, com sua interpretação descritiva.

## 8. Compatibilidade dos indicadores com a dissertação

A Seção 6.5.4 caracteriza médias e desvios amostrais de tokens nos serviços com registros de uso disponíveis. A soma por serviço considera os eventos com informação. O critério histórico usa zero para um campo de entrada, saída ou raciocínio ausente em evento que teve alguma telemetria e deriva o total a partir de entrada mais saída quando o total declarado falta. O zero convencional representa ausência de informação naquele campo. Os tokens de raciocínio, quando já incluídos na saída, são discriminados sem somá-los novamente. Na própria Seção 6.5.4, todos os 862 serviços das 80 condições históricas tinham informação de consumo. A intervenção havia autorizado uma nova média de chamadas sobre todos os serviços planejados. Ela deve permanecer identificável se houver telemetria ausente e o texto mantiver a convenção histórica para comparação.

O oráculo independente usa quatro serviços. A tem duas chamadas, uma com entrada 10, saída 5, raciocínio 2 incluído na saída e total 15, e outra sem telemetria. B tem uma chamada com entrada 7 e os outros campos ausentes. C tem zero chamadas. D tem uma chamada sem telemetria.

| Indicador | Convenção da dissertação | Implementação histórica | Implementação de `9011623` |
|---|---:|---:|---:|
| Chamadas atribuídas, soma | 4 | 4 | 4 |
| Chamadas médias na amostra com algum uso disponível | (2 + 1)/2 = 1,5 | 1,5 | Não publicada nessa base |
| Chamadas médias por serviço planejado, medida adicional | 4/4 = 1 | Não publicada nessa base | 1 |
| Média do total de tokens sobre serviços com uso disponível | (15 + 7)/2 = 11 | 11 | Coluna `total_tokens_media` = 0, pois somente C é completo nesse campo |
| Soma observada dos totais conforme a convenção da dissertação | 22 | 22 | `total_tokens_soma_observada` = 15, pois B não tem os dois componentes para a derivação mais estrita |
| Total integral da condição, com cobertura exigida | Indeterminado | Não separado da soma disponível | `None` |
| Cobertura explícita | Duas chamadas têm algum uso e uma tem total declarado | Contagens de uso sem detalhamento por campo | 1/4 para o total conhecido, um serviço com zero estrutural e um chamado sem uso no nível do serviço |

A média 0 do código atual é aritmeticamente coerente para o subconjunto selecionado por sua regra. Ela responde a uma pergunta diferente e não deve ocupar a mesma coluna da Tabela 34 e das comparações operacionais. As duas famílias de indicadores são deriváveis dos recibos e do `token_usage` original. Razões, dominância e tokens por acerto líquido exigem denominadores comparáveis. Verificar também que o relatório físico usa a categoria de requisição regularmente concluída para equivaler à dissertação. O total de tentativas, que inclui falhas de transporte e retries, é um indicador adicional. Os eventos compartilhados entre k entram em cada condição atribuída e apenas uma vez na contagem física.

## 9. Prontidão da apuração e dos produtos derivados

| Situação | Produtos e condição |
|---|---|
| Automáticos com a matriz íntegra | `scripts/apurar_nova_campanha.py` gera base individual, 80 condições, acerto, disponibilidade, recortes por obra/origem/classe/extensão/referência, contrastes, transições, diagnóstico intermediário/A02, perdas, exposição multirrotulo, dados de figuras e índices HTTP. As sínteses do Capítulo 8 derivam desses resultados. A equivalência das tabelas de consumo e razões exige DC06. Nas tabelas de atributos, aplicar a macroagregação por serviço elegível, com o arredondamento da Seção 6.5.5, e apresentar a microagregação separadamente. |
| Derivação complementar com dados já previstos | Cruzar os campos da requisição para Gemini entre k, decompor desfechos completos, construir taxas individuais sobre disponibilidade comum, reconstruir a última rota, examinar as opções e razões declaradas, e montar casos do Apêndice C. O recorte histórico reproduziu 319 ganhos e 215 perdas do CostLink-KG, 105 ganhos com nova disponibilidade e 256 mudanças com listas iguais. Os arquivos brutos de uma campanha íntegra permitem executar a mesma investigação sem inferências adicionais. |
| Dependência de informação externa ou do delineamento | Rankings internos RRF, revisão de modelo não declarada, eventual truncamento que o codificador não informa e o custo quando o provedor omite dados. O piloto deve determinar a cobertura real da telemetria. Identificação causal permanece fora do objetivo. |

A apuração sintética de 68.960 linhas e 80 condições do fechamento constitui verificação de escala do agregador. Ela não representa o volume de rastros, comentários e consultas de um processamento integral. Para gerar números atualizados do manuscrito, executar a apuração sobre o diretório integral validado e os insumos definitivos, conferir as tabelas derivadas e usar as ferramentas editoriais somente mediante autorização. Nenhum caso exige presumir uma nova campanha se os registros brutos, a proveniência e suas ligações forem preservados e os bloqueadores forem fechados.

## 10. Segurança operacional

- A raiz Linux do projeto tinha cerca de 414 GiB livres, 48,9 milhões de inodes livres e aproximadamente 7,5 GiB de memória disponível na observação. Downloads do Windows estava em unidade com cerca de 15 GB livres e 99% de ocupação. A execução primária deve usar um volume avaliado de forma independente, com backup em volume distinto e margem aprovada. A pasta Downloads é adequada para a cópia deste relatório.
- A fixture de validação tinha cerca de 10 MB. A cópia sintética e a restauração tiveram 1.897 arquivos idênticos por SHA-256 e a restauração passou de novo no validador das 160 chaves. A cópia e a restauração levaram cerca de 0,13 s e 0,11 s no disco local da fixture. Uma conta de ordem de grandeza baseada em seis arquivos por resposta persistida e nas 87.349 requisições históricas concluídas produz cerca de 524 mil arquivos HTTP. Resultados e rastros acrescentariam aproximadamente 138 mil, antes de diários, objetos Qdrant/SPARQL, respostas inválidas, recibos extras, cópias de retomada e catálogos. Essa conta mede risco de metadados e backup, sem prever tamanho da campanha nova. Entradas longas, até sete ramos na amostra e valores RDF repetidos tornam inadequada uma extrapolação única a partir de dois serviços. O índice arquivado é custo fixo.
- O bloqueio exclusivo de `campaign.lock` barrou um segundo executor no ensaio. A parada compartilhada distingue novas reservas das chamadas já admitidas. Falhas de serialização, persistência e falta de espaço foram injetadas. Não houve teste de perda total de energia ou de corrupção de sistema de arquivos. O inventário global deve ser movido para antes da retomada nos casos DC01/DC02. Reconciliar resultados e orçamento com o provedor quando o envio ficar incerto.
- A retomada examina a pasta da fila a cada chamada lógica e o validador consulta rastros e objetos compactados de várias condições. O custo pode crescer com a quantidade de tentativas e ramificações. O ensaio de escala informa apenas a apuração de dados derivados. O piloto deve medir tempo de parede, memória agregada dos quatro processos, I/O, backlog de evidência, latência de validação e duração de backup/restauração. A soma de tempos de etapa não estima diretamente tempo de parede.
- O orçamento é compartilhado entre as quatro filas. Uma reserva pode ser liquidada conservadoramente antes de o custo real ser conhecido. Limite de crédito e preço solicitado devem ser conferidos na sessão autorizada. As práticas de retomada e backup devem preservar os estados físicos anteriores, incluindo as reservas pendentes.

## 11. Protocolo definitivo do piloto

Os critérios absolutos são de identidade, integridade, segurança de cobrança e possibilidade de conferir os cruzamentos. Os indicadores de qualidade e escala são avaliados pelo pesquisador. A taxa de acerto dos dois serviços serve para testar a apuração e não constitui critério para modificar o método.

| Critério | Medida, denominador e evidência | Bloqueio ou decisão |
|---|---|---|
| Chaves e escopo | 160/160, dois IDs previstos, 80 condições, 40 CostLink-KG e 120 baselines. Conferir manifesto e saída do validador. | Absoluto. Ausência, excesso ou condição duplicada bloqueia. |
| Identidade e rastreabilidade | 100% dos resultados e etapas aplicáveis, incluindo estados de dispensa e rastros compartilhados. Comparar corpo bruto, decisão, diagnóstico, recibo e lista. | Absoluto. Divergência de evidência obrigatória bloqueia. |
| Envios e retomadas | Inventário de todos os envios físicos, reservas e recibos. Juntar pela chave lógica, número da tentativa e ID do provedor. | Absoluto. Duplicação indevida ou desfecho indeterminado bloqueia até conciliação. |
| Cobertura formal | Diagnósticos formalmente válidos divididos por chamadas elegíveis concluídas, por método, modelo e etapa. Contar a chamada física compartilhada uma vez nessa avaliação. Referência de 95%, com n exibido e nível sem observações declarado. | O resultado abaixo da referência exige revisão. Falha sistemática que impeça investigação bloqueia. A taxa formal não certifica adequação técnica. |
| Qualidade, avaliações e trechos | Revisar as justificativas elegíveis dos dois serviços. Contar alternativas ofertadas, referências admissíveis, avaliações individualizadas e motivos agrupados, ausentes ou vazios. Juntar trechos com o texto integral e conferir significado e origem declarada. | Qualidade substantiva depende da avaliação do pesquisador. Evidência ausente não deve ser preenchida por inferência. |
| Geração e truncamento | Registrar HTTP, término, recusa e limite de geração em cada tentativa. Medir ocorrências e cobertura do estado declarado por modelo. | Falha sistemática que impeça interpretação ou armazenamento bloqueia. |
| Codificador e vetores | Conferir digest, janela do processo ativo, parâmetros e dimensão de 1.024 nos vetores efetivamente enviados. Guardar indícios de contagem/truncamento se o serviço fornecer. | Divergência da configuração prevista bloqueia. Ausência de indicador de truncamento requer avaliação do alcance de Q21. |
| Roteamento efetivo | Corpo enviado e modelo, provedor e rota informados no recibo, por chamada. Conferir requisitos fixos por modelo e registrar campos omitidos. | Alteração de configuração solicitada ou violação de restrição comprovada bloqueia. |
| Uso financeiro e tokens | Cobertura por campo e por tentativa, zeros estruturais, uso disponível, custo declarado e estimativa conservadora. Confrontar recibos, resposta bruta e orçamento aprovado. | Despesa sem conciliação ou insuficiência de teto bloqueiam. Campos omitidos exigem cobertura explícita e análise de comparabilidade. |
| Espaço e tempo | Medir bytes por condição e modelos, diários e objetos, headroom no volume primário e de backup, tempo de parede, pico de RSS e latência de validação. | Margem insuficiente ou crescimento incompatível com o armazenamento disponível bloqueia. |
| Backup e restauração | Fazer cópia com execução parada, medir duração, conferir manifesto SHA-256 e repetir a validação sobre a restauração em pasta independente. | Absoluto. Perda ou divergência após recuperação bloqueia. |
| Cruzamentos prioritários | Demonstrar pelo menos um par com k distinto, uma trilha intermediária pelas ramificações, distinção entre desfechos, evidência por atributo e uma comparação pareada de métodos com consumo. Onde o piloto não produzir um tipo de desfecho, usar o controle sintético correspondente. | Bloqueia se faltar dado essencial que exigiria repetir inferências. A inexistência de um caso raro em dois serviços não garante sua ausência na matriz integral. |

## 12. Comandos operacionais

Os comandos de execução e retomada abaixo são instruções condicionais a uma futura autorização. Antes de executar, fechar os bloqueadores, substituir os caminhos e conferir a revisão explicitamente aprovada. A pasta do piloto deve ser exclusiva. O comando de piloto inclui obrigatoriamente `--controlled-batch`.

```bash
REPO=/caminho/sinapi-entity-linking
FIXTURE=/caminho/checkout-da-tag
WORK=/volume-linux/costlink/piloto-autorizado
BACKUP=/outro-volume/costlink/piloto-autorizado
PY=/caminho/venv/bin/python
APPROVED_SHA=SHA_APROVADO_APOS_AS_CORRECOES
cd "$REPO" || exit 1
test "$(git rev-parse HEAD)" = "$APPROVED_SHA" || exit 1
test -z "$(git status --porcelain)" || exit 1
EXECUTOR=analises/refinamento-pipeline-30-obras-20261128/executar_independente.py
```

Pré-checagem sem inferência. Usar a mesma pasta na execução seguinte.

```bash
"$PY" "$EXECUTOR" --new-campaign --work-dir "$WORK" \
  --definitive-fixture "$FIXTURE" --controlled-batch --preflight
df -h "$WORK"
```

Futuro lançamento autorizado. Definir `BUDGET_USD` e `MIN_FREE_GIB` com os valores expressamente aprovados. Executar em primeiro plano. O limite de trabalhadores deve refletir o plano autorizado e permanecer registrado.

```bash
: "${BUDGET_USD:?definir o teto expressamente aprovado}"
: "${MIN_FREE_GIB:?definir a margem de armazenamento aprovada}"
/usr/bin/time -v "$PY" "$EXECUTOR" --new-campaign --controlled-batch \
  --work-dir "$WORK" --definitive-fixture "$FIXTURE" --parallel-models --workers 1 \
  --budget-usd "$BUDGET_USD" --min-free-gib "$MIN_FREE_GIB"
```

Consulta e validação independente, sem novos envios. O destino do relatório pode ficar fora de `WORK`.

```bash
cat "$WORK/escopo-atual.json"
find "$WORK" -path '*/lotes/*.json' -type f -print
"$PY" scripts/apurar_consumo_fisico.py "$WORK"
"$PY" scripts/validar_piloto.py "$WORK" "$FIXTURE" --output /caminho/estado-piloto-verificado.json
```

Para interromper, identificar o PID do processo Python principal pela linha de comando e sinalizar apenas esse processo. Conferir a saída dos processos irmãos, o estado da fila e o inventário físico antes de copiar ou retomar. Em caso de queda abrupta, conciliar cada envio incerto. A retomada futura usa exatamente o mesmo comando do piloto, na mesma pasta, com `--controlled-batch` e a mesma revisão congelada. Até o fechamento de DC01 e DC02, o comando de retomada não deve ser usado em execução paga.

```bash
ps -eo pid,ppid,args | rg 'executar_independente.py'
kill -INT "$PID_PYTHON_PRINCIPAL"
```

Backup e teste de restauração, com a execução parada. `BACKUP` deve ser uma pasta nova. Registrar a duração e o espaço usados. O manifesto fica fora da pasta copiada para evitar autorreferência.

```bash
test ! -e "$BACKUP" || exit 1
mkdir -p "$BACKUP"
/usr/bin/time -v flock -n "$WORK/campaign.lock" bash -c '
  set -e
  cd "$1"
  find . -type f ! -name campaign.lock -print0 | sort -z | xargs -0 sha256sum > "$2.sha256"
  cp -a . "$2/"
' _ "$WORK" "$BACKUP"
(cd "$BACKUP" && sha256sum -c "$BACKUP.sha256")
RESTORE=/volume-linux/costlink/restauracao-de-teste
test ! -e "$RESTORE" || exit 1
/usr/bin/time -v cp -a "$BACKUP" "$RESTORE"
(cd "$RESTORE" && sha256sum -c "$BACKUP.sha256")
"$PY" scripts/validar_piloto.py "$RESTORE" "$FIXTURE" --output /caminho/estado-piloto-restaurado.json
```

## 13. Riscos residuais e limitações

Dois serviços não representam a distribuição de conflitos, múltiplas ramificações, tamanhos de resposta, caches e situações operacionais em 862 serviços. O piloto pode revelar incompatibilidades de telemetria e formato, construir uma estimativa inicial de custos e conferir a capacidade de revisão independente. A janela efetiva e a cobertura de sinais de truncamento dependem do processo real. O histórico não autentica cada vetor da coleção retrospectivamente. Horas de execução, volume e custos do lote real só podem ser projetados com cobertura e margens explícitas. A lista preliminar interna da RRF e a causa da decisão do modelo permanecem fora da evidência disponível.

A interpretação da telemetria de terceiros exige diferenciar campo não retornado, valor numérico zero, resultado local conhecido e desfecho indeterminado. Essa regra vale tanto para recuperação após falhas quanto para análise de consumo. Os riscos reproduzidos neste relatório devem ser fechados antes da autorização que lhes corresponda. Não foram implementadas intervenções nesta auditoria.

## 14. Parecer conclusivo

| Pergunta | Resposta |
|---|---|
| A revisão está apta a iniciar o piloto? | **Não.** Fechar os bloqueadores de retentativa, integridade semântica e normalização, e validar o escopo explícito de lançamento antes de autorizar chamadas pagas. |
| Existe bloqueador técnico comprovado? | **Sim.** Foram reproduzidos o segundo envio após perda da reserva, a admissão de retry com evidência anterior corrompida, o falso aceite de diagnóstico/uso e a rejeição indevida da indicação normalizada do CostLink-KG. |
| Existe evidência essencial sem coleta? | A implementação prevê a coleta dos corpos, respostas, listas, eventos e tentativas essenciais. A deficiência demonstrada está na conferência e associação desses dados. A cobertura real de telemetria e de truncamento permanece pendente. |
| Algum questionamento relevante exigiria outra campanha por falta de dados? | Nenhum dentro do delineamento auditado, se a coleta prevista for íntegra e a telemetria indispensável estiver disponível. Rankings internos da RRF e causalidade estão fora do delineamento. |
| Existe alteração metodológica não autorizada? | O diferencial não identificou mudança no processamento funcional após a instrumentação. A substituição prospectiva dos indicadores de tokens pelos casos completos, sem preservar as colunas convencionais, diverge da Seção 6.5.4. A mudança de denominador das chamadas foi solicitada anteriormente e deve ser apresentada como medida complementar quando o conjunto elegível diferir. |
| Existe risco de repetição indevida? | **Sim.** DC01 comprovou repetição física simulada da mesma chamada. DC02 mostrou que uma evidência anterior corrompida pode não impedir outra tentativa. |
| O que libera os 68.960 resultados? | Revisar e aprovar as correções, repetir os controles negativos e concorrentes, obter autorização expressa de piloto, aprová-lo pelo protocolo, conciliar custos, demonstrar armazenamento/backup e restauração e validar a equivalência da apuração. Só então autorizar a promoção deliberada para o escopo integral. |
