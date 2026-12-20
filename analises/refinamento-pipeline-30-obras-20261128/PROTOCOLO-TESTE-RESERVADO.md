# Separação entre refinamento e avaliação final

## Regra de uso dos acervos

- [x] Fixar as 30 obras originais como conjunto de desenvolvimento. Seus resultados históricos podem orientar seleção de modelo, parâmetros, prompts, regras, escopos descritivos, catálogo e recuperação.
- [x] Reservar as 30 novas obras para a avaliação final. As entradas, referências e previsões desse acervo ficam fora da escolha de exemplos, de regras de normalização, de prioridades, de modelo, de `k`, de métricas e de critérios de aceitação.
- [x] Manter identificáveis as versões do método já executadas. Comparações retrospectivas são diagnósticas e trazem os hashes e condições originais.
- [ ] Na implementação futura, autorizar e registrar cada intervenção selecionada. Manter uma correção por comparação de desenvolvimento sempre que se queira medir sua contribuição. Alterações consolidadas permitem avaliar o método como um todo.

## Validação no conjunto de desenvolvimento

1. Definir o conjunto de ajustes antes de comparar as variantes da próxima rodada. Definir qual desfecho é necessário por etapa, a margem de regressão a tolerar nos acertos existentes e o orçamento de chamadas, tokens e tempo. Os limites de aceitação serão escolhidos no desenvolvimento e registrados antes da execução comparativa.
2. Separar obras ou famílias textuais para validar as mudanças sempre que houver casos suficientes. Manter juntas as descrições derivadas da mesma fonte ou ligadas por reutilização textual documentada. Registrar em quais obras cada ajuste foi desenvolvido, testado e comparado. As 30 originais já foram analisadas e a separação interna serve como controle de desenvolvimento.
3. Preservar como controles os acertos originais, os rótulos ambíguos, as entradas com rota legítima alternativa, os casos sem evidência suficiente e as variantes de catálogo com diferenças substantivas. Uma mudança que eleve a sobrevivência de rotas deve ter seu efeito sobre candidatos incorretos, abstenção e escolha final acompanhado.
4. Comparar versões usando os mesmos serviços, golds, modelos, limites de candidatos e índices quando a intervenção permitir. Para mudança no catálogo ou no índice, versionar o dado e medir separadamente a alteração de disponibilidade. Para mudança de prompt, registrar as chamadas necessárias e o grau de repetição ou reutilização.
5. Medir acerto final com um código, presença de alternativa aceitável, saídas vazias, saídas inválidas e falhas de execução. Informar resultados por origem e por obra, incluídos os acertos que regrediram e os erros que melhoraram. Para uma regra de contingência, contar adicionalmente ativações, códigos incorretos introduzidos, acréscimo de custo e mudança na taxa de respostas emitidas.
6. Registrar a decisão de manter, reverter ou investigar cada mudança antes de escolher a versão final. Se houver mais de uma versão candidata do método, escolher uma com base nos critérios definidos e nos dados das obras originais.

## Recibo anterior à primeira execução nas obras reservadas

A configuração da campanha, as regras de análise e os artefatos conferidos constam do [registro da avaliação independente](REGISTRO-AVALIACAO-INDEPENDENTE.md).

| Item a congelar | Evidência no recibo |
| --- | --- |
| Implementação e prompts | Commit, arquivos efetivos, hashes, ordem das etapas e esquemas de saída |
| Catálogo e índice | Versionamento do recorte SINAPI, hash lógico do GraphDB, configuração e versão do índice, codificador e procedimento de indexação |
| Condições experimentais | Mapeamento de modelos, provedor ou regras fixas de roteamento, esforço, orçamento de saída, parâmetros, valores de `k`, limite de um código final e comparadores |
| Entradas e referências | Versão e hashes, IDs por obra e origem, convenção de alternativas aceitáveis, critérios de exclusão e evidências da curadoria |
| Avaliação e análise | Versão dos avaliadores, desfechos, estimandos, comparações de interesse, recortes, tratamento de falhas e repetição, análise por obra e regra para comparações secundárias |
| Operação | Política de repetição de chamada, deduplicação de requisições, retomada, condições de interrupção e registro de custos |

Os controles desse recibo devem ser preenchidos após os ajustes e antes da primeira inferência nas obras novas. A conferência de integridade das entradas e dos golds pode usar os manifestos e os hashes do acervo reservado. A leitura de seu conteúdo para decidir opções do método constitui uso para desenvolvimento.

## Depois da execução final

- Preservar internamente os resultados das obras de desenvolvimento. Relatar na dissertação o uso exploratório dessas obras e apresentar os resultados de desempenho apenas para o acervo reservado, conforme a [metodologia de refinamento](METODOLOGIA-REFINAMENTO.md).
- Registrar os resultados das condições definidas, inclusive regressões, falhas e respostas vazias. A unidade serviço é a mesma entre métodos e a obra agrupa entradas relacionadas. Comparações por tipo de documento devem informar as obras e os serviços de cada tipo.
- Quando uma falha operacional admitir retomada, aplicar a política congelada às mesmas condições. Mudanças que alterem o método ou sua configuração formam outra versão e outra comparação.
- Se surgir erro material na referência, preservar a versão anterior, justificar a revisão com documentação independente da previsão e apresentar o efeito das duas versões. Manter o resultado original junto da análise de sensibilidade.
- Qualquer ajuste motivado pelos resultados nas obras novas passa a ser desenvolvimento. Uma avaliação independente desse ajuste exigirá dados adicionais reservados.
