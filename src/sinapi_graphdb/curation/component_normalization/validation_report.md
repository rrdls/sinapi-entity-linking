# Relatório de validação

Data: 30 de julho de 2026.

## Curadoria aplicada

| Métrica | Resultado |
|---|---:|
| Cadernos curados | 137 |
| Componentes pendentes decididos | 612 |
| Novas famílias normalizadas | 565 |
| Agrupamentos com mais de um original | 34 |
| Famílias mantidas individualmente | 531 |
| Correções da camada anterior | 1 |

Os sete componentes sem serviço receberam decisão explícita de normalização.
CHOR foi registrado como não aplicável, pois não possui `kg:Componente`.

## Estado final do KG

| Métrica | Resultado |
|---|---:|
| Triplas | 271.548 |
| Componentes originais | 1.112 |
| Componentes normalizados | 871 |
| Relações `kg:normalizadoComo` | 1.112 |
| Componentes com cardinalidade diferente de 1 | 0 |

O componente `PEÇAS EM PVC`, compartilhado por INHI e INEL, passou a ter um
único destino normalizado associado às duas classes.

O segundo ciclo de aplicação adicionou zero triplas e removeu zero triplas,
confirmando a idempotência.

## Integração

- JSON-LD e TTL possuem o mesmo conjunto de 271.548 triplas;
- as 264.337 triplas externas à camada de normalização são idênticas às do
  marco anterior;
- os 26 resultados por classe são iguais nos backends local e GraphDB;
- os 129 resultados por grupo funcional são iguais nos dois backends;
- 126 grupos possuem componentes; os três vazios pertencem a CHOR.

O GraphDB foi populado pelo `seed.sh`. A contagem consultada pelo repositório
inclui 619 statements inferidos além das 271.548 triplas explícitas do TTL.
