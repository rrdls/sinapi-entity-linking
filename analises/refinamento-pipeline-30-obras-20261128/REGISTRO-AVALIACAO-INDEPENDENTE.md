# Registro da configuração da avaliação independente

## Escopo e configuração

O acervo tem 30 obras inéditas, todas com golds válidos das duas origens. São 601 de memoriais e 261 de quantitativos, totalizando 862 serviços anotados. [Revisão e fechamento do acervo](revisao-recortes-20261129/encerramento.json)

O [registro verificável](REGISTRO-AVALIACAO-INDEPENDENTE.json) identifica o commit, os arquivos efetivos, os prompts e esquemas, a identidade do GraphDB e do Qdrant, os parâmetros dos modelos e os IDs e hashes das entradas e referências por obra e origem. A auditoria estrutural reproduziu o fechamento da curadoria, e a consulta aos serviços locais confirmou a identidade do catálogo e do índice. A coleta e a curadoria fornecem o manifesto da avaliação. As escolhas do método e das condições vêm do congelamento realizado sobre as obras de desenvolvimento. [Congelamento](validacao-focal/congelamento-metodo.json) · [Protocolo](PROTOCOLO-TESTE-RESERVADO.md)

A matriz repete as condições congeladas da campanha exploratória. Os quatro modelos são Gemini 3.1 Flash-Lite, GPT-5.4 nano, Qwen 3.8 Flash e Inkling 2 Mini. Cada um será avaliado com a Pipeline KG e as baselines híbrida, semântica e lexical, para `k` igual a 5, 10, 15, 20 e 25. A decisão final pode retornar até um código. A matriz mantém 80 condições. São 68.960 registros planejados.

## Apuração e análise

- **Desfecho principal.** Hit@1 operacional por serviço em cada condição. Vale um ponto quando o código final integra as alternativas aceitáveis do gold. Qualquer outro desfecho vale zero, inclusive abstenção, saída inválida e falha de execução após as retentativas. Informar numerador e denominador em todas as taxas.
- **Recuperação.** Candidate Recall@k por serviço indica se ao menos uma alternativa aceitável está na lista entregue para a decisão final. Uma lista efetivamente registrada continua avaliável se a seleção final falhar. Lista ausente ou vazia conta como zero no resultado operacional. Informar também o Hit@1 entre os casos com candidato aceitável disponível.
- **Agregação e comparações.** Reportar a taxa agrupada por serviço e a média das taxas por obra, com peso igual por obra. Em cada combinação de modelo e `k`, comparar a Pipeline KG com cada baseline nos mesmos IDs. Reportar a diferença pareada em pontos percentuais e as contagens de acertos comuns, exclusivos e erros comuns. Publicar a matriz inteira. Comparações entre modelos, valores de `k` e recortes são descritivas, sem seleção posterior de uma configuração confirmatória e sem testes de hipóteses múltiplas.
- **Estabilidade e recortes.** Para as diferenças pareadas globais, usar 10.000 reamostragens de obras inteiras, com reposição e semente 20261128. Manter unidos os serviços e os resultados dos métodos de cada obra em cada sorteio. Reportar percentis 2,5 e 97,5 como faixas de estabilidade no acervo e repetir a agregação omitindo uma obra por vez. Apresentar tamanho e desempenho por obra, origem e classe; na comparação entre origens dentro de uma obra, restringir às obras com golds das duas origens. Caracterizar a cobertura regional e tipológica e os limites da seleção documental por disponibilidade.
- **Falhas e diagnóstico.** Informar taxas de falha, respostas vazias e respostas inválidas separadamente. Como sensibilidade à falha operacional, repetir os contrastes apenas nos pares com as duas execuções concluídas, mostrando a redução no denominador. Examinar a primeira perda observável de uma rota aceitável nas etapas da Pipeline KG e a presença ou ausência de código aceitável na lista e na seleção final em todos os métodos. Registrar causas quando sustentadas pelos rastros. Os diagnósticos desse acervo orientam a discussão da avaliação.
- **Consumo.** Informar chamadas, reusos, tokens, custo confirmado e latência por método e por modelo. Identificar custos compartilhados entre valores de `k` e registros sem confirmação de cobrança. Manter a versão e os hashes do avaliador nativo. Os scripts da campanha exploratória fixam as definições de referência; a apuração das obras inéditas deve validar a matriz e os IDs contra este registro.

## Operação

Consultar a política de retentativa, reuso e interrupção no [registro verificável](REGISTRO-AVALIACAO-INDEPENDENTE.json). Antes da primeira chamada, conferir os hashes, a identidade dos serviços locais, o corpo efetivo das requisições de cada modelo, o diretório separado de resultados e o limite financeiro autorizado para esta execução. O executor precisa carregar os IDs deste registro e manter a campanha separada das execuções exploratórias.

A conferência dos hashes e das duas origens nas 30 células foi concluída antes da inferência. A estimativa extrapolada é de US$ 81,28.
