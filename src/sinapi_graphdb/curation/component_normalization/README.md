# Normalização de componentes

Esta pasta registra as decisões usadas para expandir `kg:normalizadoComo`.

## Artefatos

- `inventory.json`: diagnóstico do KG antes da expansão;
- `merge_rules.json`: agrupamentos revisados, decisões para componentes sem
  serviço e correções;
- `manifest.json`: índice dos 137 cadernos curados;
- `curated/`: decisões materializáveis por classe e caderno;
- `validation_report.md`: resultado consolidado da aplicação.

O inventário é uma fotografia da lacuna original: 612 componentes sem
normalização e um componente com dois destinos. Ele não deve ser regenerado
apenas para reaplicar esta curadoria, pois o KG atual já está coberto.

## Inventário e registros de decisão

O campo `source` do [inventário preservado](inventory.json) aponta para o grafo
serializado em JSON-LD antes da expansão, com a normalização inicial incorporada.
O [script de inventário](../../scripts/inventory_component_normalization.py)
usa `difflib.SequenceMatcher(...).ratio()` sobre os rótulos padronizados. Um par
é sugerido se a razão for de pelo menos 0,72 ou se a proporção de palavras
distintas em comum for de pelo menos 75% do menor conjunto. As decisões de
agrupamento são mantidas em `merge_rules.json`.

O [gerador](../../scripts/generate_component_normalization_curation.py) grava
um arquivo por caderno em `curated/<classe>/<caderno>.json`. Os arquivos
registram o caderno, as classes associadas e, para cada família, o identificador,
o rótulo, a justificativa e as IRIs e rótulos dos integrantes. O manifesto
indexa os cadernos em `entries`. O [aplicador](../../scripts/apply_component_normalization.py)
carrega a decisão de cada entrada pelo campo `file`, resolvido em relação ao
diretório do manifesto.

Na expansão, o gerador exige `status: reviewed` no conjunto de regras e
atribui `reviewed` ao manifesto, a suas entradas e aos arquivos gerados,
inclusive aos que contêm famílias individuais. O aplicador exige esse estado
para aceitar os registros na validação. O estado documenta a condição de
entrada do processamento. A confirmação de revisão humana individual depende
de evidências dessa atividade.

## Comandos

```bash
# Regerar os arquivos por caderno a partir da fotografia e das regras
.venv/bin/python \
  src/sinapi_graphdb/scripts/generate_component_normalization_curation.py

# Validar sem escrita
.venv/bin/python \
  src/sinapi_graphdb/scripts/apply_component_normalization.py

# Aplicar ao JSON-LD canônico
.venv/bin/python \
  src/sinapi_graphdb/scripts/apply_component_normalization.py --apply
```

Depois da aplicação, gere o TTL com `kg_builder.py` e execute
`validate_roundtrip.py`.
