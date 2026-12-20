# Relato do refinamento e avaliação independente da Pipeline KG

## Relato do desenvolvimento na dissertação

Descrever as 30 obras originais e seus 754 serviços como o acervo utilizado nos testes exploratórios de desenvolvimento da Pipeline KG. Explicar que o refinamento ocorreu de forma empírica e iterativa, orientado pela inspeção dos erros observados durante as execuções.

Sintetizar as principais famílias de problemas identificadas durante o desenvolvimento, indicando as etapas envolvidas, as consequências observadas no fluxo de vinculação e as estratégias de mitigação investigadas por meio de ajustes nas instruções dos modelos de linguagem e nos mecanismos da pipeline.

Quando os registros evidenciarem propagação de erros, distinguir a falha de origem de suas consequências nas etapas posteriores.

O relato deve apresentar uma caracterização geral do processo de refinamento, sem a necessidade de reconstruir cronologicamente as intervenções ou detalhar individualmente cada alteração realizada. Distinguir as estratégias investigadas das soluções efetivamente incorporadas ao método e atribuir efeitos aos ajustes somente na extensão sustentada pelas verificações realizadas.

Preservar as tabelas, métricas, resultados por serviço e registros das intervenções do acervo original nos artefatos internos do projeto, permitindo eventual verificação. Na dissertação, inclusive nos apêndices e no material suplementar, o relato do desenvolvimento será qualitativo.

A versão consolidada da Pipeline KG deverá ser descrita nos capítulos referentes à construção do grafo e ao método de vinculação, incluindo as instruções, operações e controles efetivamente utilizados na avaliação independente.

## Avaliação independente

Executar a avaliação nas 30 obras inéditas com golds válidos de memorial e de quantitativos, utilizando a versão congelada da Pipeline KG e as condições estabelecidas no protocolo de avaliação independente.

Preservar a independência do acervo reservado, sem utilizar suas descrições, referências ou resultados para orientar novos ajustes na versão submetida à avaliação.

Apresentar no capítulo de metodologia experimental a formação dos dois acervos, suas respectivas finalidades, os procedimentos de congelamento, as configurações experimentais e os procedimentos de análise estatística.

Apresentar na dissertação os resultados quantitativos de desempenho exclusivamente da avaliação independente, incluindo resultados favoráveis e desfavoráveis, comparações com as abordagens de referência, diagnósticos de erros, consumo operacional e limitações observadas.

Fundamentar as respostas às perguntas de pesquisa, o resumo e as conclusões sobre o desempenho do método nos resultados da avaliação independente.

## Organização na dissertação

- **Capítulo 5 — Método de vinculação guiado pelo grafo:** descrição da versão consolidada do método e relato qualitativo do desenvolvimento e refinamento.
- **Capítulo 6 — Metodologia de avaliação experimental:** caracterização dos acervos, separação entre desenvolvimento e avaliação independente, configurações experimentais, métricas e procedimentos estatísticos.
- **Capítulo 7 — Resultados e discussão:** resultados da avaliação independente nos serviços anotados das 30 obras inéditas.
- **Capítulo 8 — Conclusões e trabalhos futuros:** síntese das contribuições, respostas às questões de pesquisa, limitações e perspectivas de continuidade.

## Referências internas

- Diagnóstico das obras originais (`RELATORIO.md`).
- Diagnóstico prioritário da classe.
- Análise dos limites de candidatos, configurações e chamadas repetidas.
- Catálogo de intervenções (`MELHORIAS.md`).
- Metodologia de refinamento (`METODOLOGIA-REFINAMENTO.md`).
- Registros das verificações focais e integradas.
- Registro da decisão de congelamento.
- Protocolo de avaliação independente (`PROTOCOLO-TESTE-RESERVADO.md`).
