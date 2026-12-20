# Validação dos grupos funcionais de arquitetura

Data da validação: 30 de julho de 2026.

## Cobertura

- 11 classes SINAPI;
- 65 códigos `grupoSinapi`;
- 47 grupos funcionais;
- 2.008 serviços;
- nenhum código sem cobertura;
- nenhum código duplicado;
- exatamente um grupo funcional por serviço no escopo.

## Alteração do grafo

- grafo anterior: 259.404 triplas;
- grafo atualizado: 261.759 triplas;
- triplas acrescentadas: 2.355;
- triplas anteriores removidas: 0;
- grupos acrescentados: 47;
- relações entre serviços e grupos acrescentadas: 2.008.

As 2.355 novas triplas correspondem a:

- 282 triplas estruturais dos 47 grupos;
- 65 relações entre grupos funcionais e códigos `grupoSinapi`;
- 2.008 relações `kg:pertenceAGrupoFuncional`.

## Preservação e repetibilidade

- o recorte de grupos e relações de INHI e INEL permaneceu idêntico, com 3.287
  triplas antes e depois;
- nenhuma das 259.404 triplas anteriores desapareceu;
- uma segunda aplicação produziu exatamente o mesmo arquivo JSON-LD, confirmado
  pelo hash SHA-256;
- componentes normalizados e relações `kg:normalizadoComo` não foram alterados.

## Limite desta etapa

Esta entrega cria apenas os grupos funcionais. A recuperação de componentes
usa os componentes já existentes: quando há `kg:normalizadoComo`, a consulta
retorna o componente normalizado; caso contrário, retorna o componente original.
A expansão da normalização foi deliberadamente deixada para outra etapa.

## Validação operacional

- o backend RDF local listou os 47 grupos nas 11 classes;
- todos os 47 grupos retornaram contexto de caderno e componente;
- todos os 47 grupos permitiram recuperar ao menos um serviço compatível;
- o GraphDB não estava em execução durante a auditoria e, portanto, não foi
  repopulado nem alterado.
