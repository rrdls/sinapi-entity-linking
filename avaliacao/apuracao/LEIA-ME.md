# Arquivos da apuração integrada

- **Relatorio-da-apuracao-integrada.md** apresenta a síntese e as evidências na ordem das Seções 7.1 a 7.9.
- **Passagens-a-atualizar.md** relaciona o resumo, os capítulos e apêndices às suas fontes na apuração.
- **Tabela-N.csv**, **Quadro-13.csv** e **Figura-N.csv** identificam os números adotados no manuscrito usado na auditoria. **Figura-29-etapas.csv** fornece as etapas do caso de Cubatão. Algumas tabelas incluem colunas adicionais de auditoria. A apresentação no PDF segue a numeração automática indicada no [índice de correspondência](Passagens-a-atualizar.md). Para os valores de atributos das Tabelas 32, 63 e 64 usados no PDF, consulte a [apuração A02](../atributos-a02/).
- **matriz-80.csv** fornece todas as métricas e o consumo por condição. **base-individual.csv.gz** contém as 68.960 linhas usadas na reconciliação, com obra, referência, lista ordenada, desfecho, contagens de uso e identificador do rastro.
- **melhores-condicoes.csv** registra máximos e empates, por método, por modelo e por ambos, em acerto e em disponibilidade. **resultados-por-recorte.csv**, **contrastes-por-classe.csv** e **retirada-obra-a-obra.csv** detalham a QP1.
- **conferencia-pontuacao-kg.csv** verifica a igualdade entre escore e quantidade de predicados correspondentes nas listas locais e globais arquivadas do CostLink-KG.
- **Exemplos-experimentais.md**, **exemplos-indice.csv** e **exemplos-rastros.json.gz** ligam o caso ao resultado individual e à evidência de cada etapa. O JSON compactado contém as entradas completas dos casos, a referência, o modelo, a lista de candidatos e a decisão.
- **C3-2-grupos.csv**, **C3-2-respostas.csv** e **C3-2-transicoes.csv** distinguem as três unidades da análise retrospectiva. O último traz transições com evidência de corpo possivelmente igual ou com mudança de acerto apesar de lista idêntica. **C3-2-transicoes-resumo.csv** agrega as contagens por modelo e par de limites. **C3-2-vinculo-ao-rastro.csv** fornece o número de recibos compatíveis com cada decisão registrada. O sufixo **_com_uso** indica o cruzamento complementar com as quatro contagens de tokens.
- **verificacao.json**, **fontes-manifestos-sha256.csv** e **entrega.sha256** registram os controles de completude e de integridade. Os caminhos em fontes, base individual e casos são relativos à raiz do projeto, onde permanecem os artefatos brutos.

Os CSV usam UTF-8 com BOM, vírgula como separador e ponto para decimais. Campos de taxa são frações de zero a um, exceto diferenças identificadas por **pp** e colunas de estabilidade, expressas em pontos percentuais. Listas de códigos em uma célula usam o caractere **|**. Nos indicadores gerais, **validas** inclui acertos e escolhas incorretas que passaram pela conferência. Uma célula vazia representa um valor inaplicável ou ausente. Nas colunas de frequência de tamanhos dos grupos da Tabela 34, equivale a zero. Para a tabela impressa de requisições externas, usar a coluna **concluidas**.

Os códigos **chain-kg**, **dense**, **sparse** e **hybrid** correspondem a CostLink-KG, semântica, lexical e híbrida. **gemini**, **nano**, **qwen** e **inkling** correspondem aos IDs solicitados à OpenRouter **google/gemini-3.1-flash-lite**, **openai/gpt-5.4-nano**, **qwen/qwen3.8-flash** e **thinkingmachines/inkling-2-mini**.

## Reprodução local

Na raiz do repositório, execute `python scripts/verificar.py` para conferir a integridade e os resultados arquivados. Para refazer os CSVs derivados, instale as dependências indicadas no [README](../../README.md) e execute `python scripts/reapurar.py CAMINHO_DE_SAIDA` com um diretório novo fora deste repositório. O processamento usa os registros arquivados e não consulta modelos.
