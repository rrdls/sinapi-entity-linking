# Validação dos grupos funcionais das demais classes

Data da validação: 30 de julho de 2026.

## Cobertura

- 13 classes SINAPI;
- 102 códigos `grupoSinapi`;
- 70 grupos funcionais;
- 4.706 serviços;
- nenhum código sem cobertura;
- nenhum código duplicado;
- nenhum identificador de grupo reutilizado entre classes;
- exatamente um grupo funcional por serviço no escopo.

## Alteração do grafo

- grafo anterior: 261.759 triplas;
- grafo atualizado: 266.987 triplas;
- triplas acrescentadas: 5.228;
- triplas anteriores removidas: 0;
- grupos acrescentados: 70;
- relações entre serviços e grupos acrescentadas: 4.706.

As 5.228 novas triplas correspondem a:

- 420 triplas estruturais dos 70 grupos;
- 102 relações entre grupos funcionais e códigos `grupoSinapi`;
- 4.706 relações `kg:pertenceAGrupoFuncional`.

## Preservação e repetibilidade

- as 261.759 triplas anteriores foram preservadas;
- a camada dos 59 grupos existentes permaneceu idêntica, com 5.642 triplas;
- uma segunda aplicação produziu exatamente o mesmo JSON-LD;
- os escopos organizacionais das curadorias não foram materializados no KG;
- componentes normalizados e relações `kg:normalizadoComo` não foram alterados.

## Resultado global

Após as duas curadorias:

- as 26 classes SINAPI possuem grupos funcionais;
- existem 129 grupos funcionais;
- os 9.888 serviços SINAPI possuem uma relação
  `kg:pertenceAGrupoFuncional`.

## Validação operacional

- o backend RDF local listou as 26 classes e os 129 grupos;
- todos os grupos retornaram serviços e cadernos relacionados;
- 126 grupos retornaram componentes;
- os três grupos de CHOR não retornaram componentes porque os 1.194 serviços
  dessa classe não possuem `kg:COMPONENTE` na fonte.

Não foram inventados componentes para CHOR, pois isso constituiria uma etapa de
modelagem ou normalização fora do escopo desta curadoria.
