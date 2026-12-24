# Correspondência entre a dissertação e a apuração

Este índice relaciona as passagens, tabelas e figuras da [versão integral da dissertação](../../dissertacao/Dissertacao_Renato_Ramos.pdf) aos arquivos que as fundamentam. O [relatório integrado](Relatorio-da-apuracao-integrada.md) sintetiza as medidas, os denominadores e o alcance das análises.

Os PDFs usam numeração automática. Os nomes dos CSVs conservam a numeração da apuração original. As tabelas de resultados do Capítulo 7 são 18 a 28 no PDF. No Apêndice C, 32 a 35 correspondem às condições por modelo, 36 a 38 ao consumo, 40 aos casos e 41 a 55 às análises complementares.

| Local | Conteúdo verificável | Evidência |
| --- | --- | --- |
| Resumo, Abstract e Capítulos 1 e 8 | Melhor acerto de 767/862 (88,98%), 55 dos 60 contrastes a favor do CostLink-KG e razão de tokens de 6,27 a 6,63 diante da híbrida em 15 candidatos. | [Matriz](matriz-80.csv) · [Contrastes](Tabela-52.csv) · [Consumo por contraste](Tabela-66.csv) |
| Capítulos 2 e 3 | Fundamentação e resultados da literatura. O corpus do mapeamento está documentado separadamente. | [Mapeamento](../../mapeamento/) |
| Capítulo 4 | A caracterização do catálogo tem como fonte o grafo SINAPI usado na avaliação. | [Catálogo](../../catalogo/) |
| Capítulo 5, unidade de entrada e exemplo integrado | Formatos de texto e caso da torneira da UBS do Cubatão. Os candidatos e a decisão do caso integrado podem ser conferidos nos registros. | [Entradas](../entradas.jsonl) · [Figura 29](Figura-29-etapas.csv) · [Tabela 16](Tabela-16.csv) · [Casos](Exemplos-experimentais.md) |
| Capítulo 6 e Apêndice A | Delineamento, população e fontes dos serviços. Há 826 entradas com serviço-alvo identificado, das quais 820 incluem contexto documental e seis apresentam somente o serviço-alvo. As outras 36 são entradas textuais diretas. | [Entradas](../entradas.jsonl) · [Referência](../gold.json) · [Documentos](../documentos.json) · [Verificação](verificacao.json) |
| Seções 7.1 e 7.2 | Completude, resultados por método e modelo, estabilidade por obra, contrastes e recortes. | [CSV de Hit@1](Tabela-25.csv) · [Estabilidade](Tabela-27.csv) · [Origem](Tabela-28.csv) · [Extensão](Tabela-29.csv) · [Referência](Tabela-30.csv) · [Figura 31](Figura-31.csv) · [Figura 32](Figura-32.csv) · [Recortes](resultados-por-recorte.csv) |
| Seção 7.3 | Disponibilidade, decisões com opção aceitável e variação de lista. | [Tabela 31](Tabela-31.csv) · [Figura 33](Figura-33.csv) · [Tabelas 60](Tabela-60.csv), [61](Tabela-61.csv) e [62](Tabela-62.csv) |
| Seções 7.4 e 7.5 | Etapas intermediárias, atributos, perdas, categorias e casos individuais. | [Tabela 32 com a A02](../atributos-a02/Tabela-32.csv) · [Tabela 33](Tabela-33.csv) · [Figura 34](Figura-34.csv) · [Casos](Exemplos-experimentais.md) |
| Seção 7.6 e Apêndice C.3.2 | Grupos, respostas, vínculos entre recibos e rastros e transições entre limites. | [Tabela 34](Tabela-34.csv) · [Grupos](C3-2-grupos.csv) · [Vínculos](C3-2-vinculo-ao-rastro.csv) · [Transições](C3-2-transicoes-resumo.csv) |
| Seção 7.7 e Apêndice C.2 | Consumo atribuído, requisições concluídas, utilização por operação e condições dominadas. | [Tabela 35](Tabela-35.csv) · [Figura 35](Figura-35.csv) · [Tabelas 47](Tabela-47.csv), [48](Tabela-48.csv) e [49](Tabela-49.csv) |
| Seções 7.8 e 7.9 | Síntese das questões de pesquisa, alcance dos resultados e condições de reprodução. | [Relatório integrado](Relatorio-da-apuracao-integrada.md) · [Separação dos acervos](separacao-dos-acervos.json) |
| Apêndice B | Instruções, configurações e exemplos de aplicação. | [Prompts](../prompts/) · [Configuração](../configuracao.json) |
| Apêndice C.1 | Matriz das condições, disponibilidade e escolhas por modelo. | [Tabelas 43](Tabela-43.csv), [44](Tabela-44.csv), [45](Tabela-45.csv) e [46](Tabela-46.csv) |
| Apêndice C.3.1 | Casos e seus vínculos à referência, à lista de candidatos e às etapas registradas. | [Tabela 51](../../analises/apuracao-integrada-campanha-definitiva/tabelas-dissertacao/Tabela-51.csv) · [Índice de exemplos](exemplos-indice.csv) |
| Apêndice C.3.3 | Multiplicidade de rótulos nas ramificações do CostLink-KG. | [Exposição individual](exposicao-multirrotulo.csv) · [Totais](exposicao-multirrotulo-resumo.csv) |
| Apêndice C.4 | Tabelas 41 a 55 do PDF com estabilidade, recortes, disponibilidade, atributos, perdas e eficiência. | [Manifesto das tabelas da dissertação](../../analises/apuracao-integrada-campanha-definitiva/tabelas-dissertacao/manifesto-tabelas-dissertacao.json) · [CSV da Tabela 62 na apresentação da dissertação](../../analises/apuracao-integrada-campanha-definitiva/tabelas-dissertacao/Tabela-62.csv) |

A [análise de sensibilidade](sensibilidade-80-condicoes.csv) e sua [tabela de contrastes](Tabela-67.csv) são arquivos suplementares.
