# Relatório de aplicação das descrições SINAPI — 2026-06

Data da validação: 31 de julho de 2026.

## Fontes

- API oficial de descrições SINAPI de junho de 2026;
- Cadernos Técnicos oficiais de telhamento, graute e armação, estacas
  escavadas, instalações de ar-condicionado e forros;
- JSON-LD canônico do SINAPI KG.

Hash semântico dos 16.960 registros da API:

```text
3b2bd62f927603fb89ba1789650f356fc1012c221f3931b22f65ea1114f64f85
```

CHOR foi excluído de todas as decisões.

## Estado inicial

| Métrica | Quantidade |
|---|---:|
| Diferenças perceptíveis | 547 |
| Diferenças significativas | 165 |
| Candidatas automáticas | 432 |
| Casos com revisão diferente | 115 |
| Códigos ausentes na API | 11 |

## Decisões

| Decisão | Quantidade |
|---|---:|
| Atualizar para a descrição oficial | 546 |
| Preservar a descrição atual | 12 |
| Bloquear até atualização estruturada do caderno | 0 |
| Sem decisão | 0 |

As 546 atualizações foram aplicadas nos seguintes lotes:

| Lote | Atualizações |
|---|---:|
| Automático, similaridade entre 0,95 e 0,99 | 295 |
| Automático, similaridade inferior a 0,95 | 137 |
| COBE, revisão manual | 44 |
| FUES, revisão manual | 26 |
| INES, revisão manual | 44 |
| **Total** | **546** |

### Preservações

- 11 serviços permanecem porque seus códigos não constam na API corrente;
- o serviço REVE `104757` permanece em `AF_08/2023`, pois o Caderno Técnico
  vigente o registra como ativo sem o sufixo `_PS` apresentado pela API.

### Atualização estrutural FUES concluída

Cinco serviços de estacas escavadas foram atualizados:

```text
100896, 100897, 100898, 100899, 100900
```

A revisão `AF_05/2026` passou a registrar `EQUIPAMENTO` como perfuratriz
montada sobre caminhão e `RESISTENCIA_CONCRETO` como FCK 25 MPa.

Três serviços de grauteamento também foram atualizados:

```text
89993, 89994, 89995
```

A revisão `AF_06/2026` passou a registrar `RESISTENCIA` como FGK 20 MPa.
Também foram atualizados os rótulos, as páginas e os itens de composição dos
oito serviços conforme os Cadernos Técnicos vigentes.

## Auditoria posterior

| Métrica | Antes | Depois |
|---|---:|---:|
| Descrições exatamente iguais | 6.179 | 6.725 |
| Diferenças perceptíveis | 547 | 1 |
| Diferenças significativas | 165 | 0 |
| Candidatas automáticas restantes | 432 | 0 |

A única diferença restante é o serviço REVE `104757`, preservado por
divergência entre fontes oficiais.

## Integridade RDF

| Verificação | Resultado |
|---|---:|
| Triplas antes | 271.548 |
| Triplas depois | 271.574 |
| Substituições de `kg:descricao` | 546 |
| Triplas estruturais removidas | 39 |
| Triplas estruturais adicionadas | 65 |
| Serviços CHOR alterados | 0 |
| Códigos ausentes alterados | 0 |
| Serviços FUES atualizados estruturalmente | 8 |

JSON-LD e TTL representam o mesmo conjunto de triplas.

## GraphDB e testes

- 9.888 descrições comparadas entre backend local e GraphDB, sem divergência;
- 70 relações estruturais dos oito serviços comparadas, sem divergência;
- 129 grupos funcionais consultados nos dois backends, sem divergência;
- 34 testes automatizados concluídos com sucesso;
- reaplicação da curadoria não altera novas triplas.
