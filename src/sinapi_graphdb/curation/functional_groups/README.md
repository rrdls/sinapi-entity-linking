# Curadoria de grupos funcionais

Esta pasta contém os artefatos de apoio e a curadoria aprovada dos grupos
funcionais de arquitetura.

## Arquivos

- `architecture_inventory.json`: inventário gerado automaticamente a partir do
  JSON-LD canônico;
- `architecture_groups.json`: decisão curada que associa cada código
  `grupoSinapi` a um grupo funcional;
- `architecture_validation.md`: resultado da aplicação e das verificações.
- `remaining_inventory.json`: inventário automático das outras 13 classes;
- `remaining_groups.json`: curadoria das outras 13 classes;
- `remaining_validation.md`: resultado da segunda aplicação e das verificações.

O inventário pode ser regenerado. O arquivo de grupos deve ser revisado
tecnicamente antes de qualquer aplicação.

## Critérios

- cada código `grupoSinapi` pertence a exatamente um grupo dentro da classe;
- todos os serviços das classes cobertas recebem exatamente um grupo;
- os identificadores são estáveis;
- os identificadores de grupos são únicos em todo o KG;
- cada agrupamento possui rótulo e justificativa;
- classes fora da curadoria são preservadas.

Os componentes normalizados e as relações `kg:normalizadoComo` não fazem parte
desta curadoria.
