# Fechamento dos falsos negativos do piloto do CostLink-KG

As duas correções foram verificadas na revisão pública `d817671e78a07971c980ac7d372d4713ad7d5482`. A conferência com a restauração independente do backup aceitou os 15 resultados anteriormente rejeitados e os 20 anteriormente aceitos. Os 35 arquivos funcionais mantiveram os mesmos hashes. [Implementação e testes](https://github.com/rrdls/sinapi-entity-linking/commit/d817671e78a07971c980ac7d372d4713ad7d5482)

## Correções e evidências

| Caso | Correção | Evidência offline |
|---|---|---|
| Metadados do Qdrant | `baseline_retrieval` e `validate_qdrant_http` distinguem o GET de metadados da coleção do POST de recuperação. O GET precisa corresponder à coleção e conter seus metadados. O POST mantém o vínculo com a consulta, a resposta e os pontos na ordem retornada. Os pontos, a conversão e o corte são conferidos até a lista entregue ao método. | Cinco condições reais em k = 5 passaram. O teste cobriu Gemini nas três baselines e Nano e Inkling na híbrida. A omissão do POST junto a um GET, a desvinculação do POST, um caminho de GET divergente e a inversão de pontos continuaram sendo rejeitados. |
| Grupo funcional | `validate_selection` lê as indicações na ordem usada por `_merge_functional_group_results`, primeiro `groups[]`, depois `group` quando presente. Confere a lista aceita após a operação programática. | Dez condições reais, abrangendo Gemini e Nano nos cinco limites, passaram com as duas indicações e a deduplicação arquivada. Remover a indicação singular do rastro causou rejeição. |

A suíte executada em namespace sem rede coletou e aprovou **212 testes**, incluindo os 190 anteriores e 22 regressões, com zero falhas, zero ignorados e 28 advertências de dependências. As regressões que dependem dos dados do piloto usam `COSTLINK_RESTORED_REAL_PILOT` apontando para uma restauração do backup. Os registros brutos ficam no projeto.

## Compatibilidade entre revisões

A execução inicial usou `ff14f87830ab009b065b9aae6b0f03dcf31abc7a`. O comando `python -m evaluation_kg.campaign_freeze DIRETORIO BACKUP_RESTAURADO FIXTURE SHA_DO_VALIDADOR` registra uma transição explícita sob a trava exclusiva da campanha. A conferência coteja o escopo e o congelamento com a restauração, limita as diferenças a `campaign_integrity.py` e à própria conferência de revisão em `campaign_freeze.py`, e verifica os hashes desses arquivos nos commits de origem e destino. A pré-checagem revalida essa associação ao reabrir a campanha.

| Registro original | SHA-256 preservado |
|---|---|
| `configuracao-nova.json` | `739bf0aee0cedba1263e99e962e15e07b57002cfc17503a70a4c5744154a11e7` |
| `escopo-atual.json` | `adccddb2dfdcaa76d70b328b6813f363adde216ce4d656558d4d866ff588c66a` |

O registro separado `revisao-validador-piloto.json` identifica os dois commits, os hashes dos arquivos e a campanha. Os 80 manifestos permaneceram idênticos byte a byte, incluindo os fingerprints dos 862 serviços em cada condição. As verificações negativas rejeitaram mudança no código do pipeline, na versão do ambiente e no escopo operacional. A identidade das chamadas lógicas continua vinculada ao serviço, modelo, método, limite quando aplicável, etapa e corpo conferido.

A reconciliação offline confirmou 56 tentativas físicas com respostas persistidas e identificadores distintos. A conferência incluiu 376 arquivos de resultado ou evidência HTTP, comparados com a restauração. No ensaio local com o GraphDB, o executor refez os cinco resultados interrompidos do Qwen para Lins, reutilizando exatamente as seis respostas anteriores e simulando apenas as quatro decisões finais pendentes. O ensaio bloqueou conexões externas. O consumo original de US$ 0,049483072 continuou associado ao mesmo piloto no teto acumulado.

As correções incidem na validação e na autorização de compatibilidade da revisão. A avaliação nas respostas reais posteriores e o parecer sobre a campanha integral são apresentados no [relatório de validação do piloto](RELATORIO-VALIDACAO-PILOTO-REAL.md).
