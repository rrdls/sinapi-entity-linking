# Passagens, tabelas e figuras a atualizar

Inventário para a revisão da dissertação após a apuração definitiva. Os números de seções, tabelas e figuras seguem a numeração do manuscrito usado na auditoria dos apêndices. Para editar os arquivos LaTeX, localizar também pelo título ou pelo assunto, pois mudanças de figuras e quadros podem alterar sua numeração.

## Do resumo à metodologia

| Local | Conferência e ação para a próxima revisão | Evidência |
| --- | --- | --- |
| Resumo e Abstract | Trocar a identificação do máximo para Gemini 3.1 Flash-Lite com CostLink-KG e 10 candidatos. Preservar 88,86% e, onde constar, 766/862. Qualificar as exceções do nano pelos limites. Preservar 862 serviços, 30 obras, quatro modelos, quatro métodos e o maior consumo do CostLink-KG. | [Matriz](matriz-80.csv) |
| Cap. 1, §1.6, parágrafos de resultados após C4 | Atualizar o modelo e o limite do máximo. Especificar que o nano supera o CostLink-KG com a híbrida em 15/20/25 e com a semântica em 20/25. Preservar a vantagem dos outros três modelos nos cinco limites e o maior consumo. | [Tabela 52](Tabela-52.csv) |
| Cap. 2 e 3 | A auditoria identifica exemplos teóricos e resultados da literatura como fontes distintas da matriz experimental. Nenhuma substituição quantitativa da campanha é necessária nesses capítulos. | Auditoria dos apêndices, §§ capítulos 2 e 3 |
| Cap. 4, §§4.3.4 e 4.4 | Preservar a caracterização consolidada da implementação. Conferir a identidade do grafo quando nomear o pacote público. A exposição nos ramos efetivamente selecionados pertence ao Apêndice C. | [Manifestos](fontes-manifestos-sha256.csv) |
| Cap. 5, §5.3.6, diâmetro nominal | O eletroduto da CEASA continua documentando a correção de 20 MM para 25 MM com a indicação de ¾, e o 91835 aparece com escore 2 após a correção. O 91855 escolhido pelo Gemini em 15 é admissível perante a lista, mas incorreto perante as referências 91835 e 91845. O escore pré-correção não aparece como ponto separado nas listas arquivadas. Fundamentar eventual menção a escore 1 na reconstrução da pontuação, não em uma observação pré-correção. | [Casos](Exemplos-experimentais.md) |
| Cap. 5, §5.3.6, afirmação sobre a pontuação registrada | Reutilizar a afirmação de igualdade entre escore e quantidade de correspondências, delimitada às listas arquivadas. A igualdade vale nas 100.896 ocorrências locais e nas 93.117 globais verificadas, incluindo a repetição entre condições. | [Conferência da pontuação](conferencia-pontuacao-kg.csv) |
| Cap. 5, §5.4.5, comparação por método | Atualizar Itapuranga no quadro e no parágrafo de interpretação, em conjunto com a remissão feita no Capítulo 6. | [Quadro 13](Quadro-13.csv) |
| Cap. 5, §5.5, Figura 29 e Tabela 16 | Preservar o caso da torneira da UBS do Cubatão, Gemini em 15. Os cinco candidatos, seus escores e as sete exclusões por conflito foram verificados. Na Figura 29, atualizar a referência estática «Quadro 15» para o quadro das unidades textuais de entrada, numerado 12 na versão auditada. Conferir na arte a rota, os quatro atributos, o escore 4 e a seleção 106779. | [Figura 29](Figura-29-etapas.csv) · [Tabela 16](Tabela-16.csv) |
| Cap. 6, §§6.1–6.3 | Preservar o delineamento, os critérios de composição, 4.062 associações serviço–código, 1.561 códigos distintos, 351 referências unitárias e 511 múltiplas. A apuração da campanha reservada não incorpora resultados de desempenho dos ensaios de desenvolvimento. | [Base individual](base-individual.csv.gz) |
| Cap. 6, §6.4 | Conferir a afirmação de completude, com 68.960 resultados previstos e concluídos. Em eventual remissão à Tabela 48, usar requisições externas concluídas. Conferir a versão pública quando os arquivos forem publicados. | [Verificação](verificacao.json) · [Tabela 48](Tabela-48.csv) |
| Cap. 6, §6.5.1, Quadro 13 | Atualizar as quatro posições e decisões de Itapuranga para Gemini em 5. CostLink-KG seleciona 92033 na 4ª posição, semântica seleciona 92033 na 2ª, híbrida seleciona 92033 na 3ª, lexical seleciona 92032 na 1ª. Os quatro acertos e as posições diferentes preservam a interpretação sobre a pertinência do padrão multivalorado. Distinguir posição do primeiro código aceitável e posição do código selecionado. | [Quadro 13](Quadro-13.csv) |
| Cap. 6, §§6.5.4 e 6.6 | Preservar as definições consolidadas. Atualizar eventuais totais de utilização para 156.945 eventos atribuídos. Retirar da metodologia da avaliação definitiva a descrição do ensaio de 24 consultas de Leme. Na §6.6.2, atualizar a caracterização dos grupos: há mais de um grupo elegível para alguns pares serviço–modelo, com duas a 18 respostas por grupo. | [Tabela 47](Tabela-47.csv) · [Tabela 34](Tabela-34.csv) |

## Capítulo 7

| Local | Atualização necessária | Base |
| --- | --- | --- |
| §7.1 | Preservar a matriz prevista e registrar completude, distinguindo 12.090 saídas vazias de zero falhas técnicas finais. | [Matriz](matriz-80.csv) |
| §7.2, abertura, Tabela 25 e Figura 31 | Substituir os 80 resultados e o destaque de máximo. Qualificar os cinco contrastes desfavoráveis ao CostLink-KG com nano. Preservar a superioridade dos três outros modelos e o estreitamento do saldo frente à híbrida. | [Tabela 25](Tabela-25.csv) · [Figura 31](Figura-31.csv) · [Tabela 52](Tabela-52.csv) |
| §7.2, Tabela 26 e parágrafos de acertos exclusivos | Substituir todas as contagens de acertos comuns, exclusivos e sem acerto. A ocorrência de acertos exclusivos nos dois lados permanece. | [Tabela 26](Tabela-26.csv) |
| §7.2.1, Tabela 27 | Atualizar diferenças, faixas e resultados da retirada de obras. Remover o exemplo de inversão de sinal entre pesos. Os 60 sinais conferem. Examinar a mudança sob retirada individual em nano × semântica em 15 e 20 na ponderação por obra. | [Tabela 27](Tabela-27.csv) · [Tabela 53](Tabela-53.csv) · [Retiradas](retirada-obra-a-obra.csv) |
| §7.2.2, Tabelas 28–30 e Figura 32 | Atualizar origem, extensão, referência e classe. Manter as medianas e os grupos. Alterar a comparação do nano por origem, a discussão das mudanças de sinal nos quantitativos e o exemplo de PARE. Preservar a leitura descritiva da concentração de ganhos nos memoriais e entre referências múltiplas. | [Tabela 28](Tabela-28.csv) · [Tabela 29](Tabela-29.csv) · [Tabela 30](Tabela-30.csv) · [Figura 32](Figura-32.csv) · [Recortes](resultados-por-recorte.csv) |
| §7.3, Tabela 31 e Figura 33 | Refazer disponibilidade, acerto condicionado, precisão e insucessos com e sem candidato aceitável. A vantagem de disponibilidade do CostLink-KG em 15 também abrange nano. Sua desvantagem frente à híbrida está no subconjunto comum, com −14 acertos, compensados em +1 no exclusivo. | [Tabela 31](Tabela-31.csv) · [Tabela 60](Tabela-60.csv) · [Figura 33](Figura-33.csv) |
| §7.3, parágrafos sobre estabilidade e ampliação de k | Atualizar igualdade entre listas, transições e perdas de códigos. Retirar a antiga explicação do empate de Leme e os números do ensaio anterior. O caso atual pode ilustrar decisões distintas com a mesma lista. Uma investigação da fronteira do Qdrant, se necessária, exige registrar a saída de cada busca preliminar e da fusão. | [Tabela 61](Tabela-61.csv) · [Tabela 62](Tabela-62.csv) · [Leme](Exemplos-experimentais.md) |
| §7.4, Tabela 32 | Substituir acerto existencial e PRF dos quatro modelos. Atualizar excedentes nos mapas vazios, resultados condicionados e amplitude entre limites. Preservar os 509/353 serviços nas duas populações principais. | [Tabela 32](Tabela-32.csv) · [Tabela 63](Tabela-63.csv) · [Tabela 64](Tabela-64.csv) |
| §7.5.1, Tabela 33 e Figura 34 | Atualizar todos os pontos de perda e as três agregações. Substituir o episódio de 92 propostas inadmissíveis por 44 perdas com classe admissível fora da rota e sete saídas de classe vazias entre os 51 insucessos classificados na classe do nano. Atualizar a categoria dominante e a interseção de 37 insucessos nos quatro modelos. | [Tabela 33](Tabela-33.csv) · [Tabela 65](Tabela-65.csv) · [Figura 34](Figura-34.csv) |
| §7.5.2, exemplos | Preservar os exemplos confirmados e substituir ou retirar os que deixaram de sustentar a narrativa. Usar as fichas abaixo. | [Tabela 51](Tabela-51.csv) · [Casos](Exemplos-experimentais.md) |
| §7.6, Tabela 34 | Atualizar grupos, respostas, identificação coincidente de provedor e modelo e o vínculo a transições. Distinguir o critério estrito e o complementar. Substituir o reservatório de Cafelândia pelo par de Arapeí se o exemplo de mudança de acerto for mantido. | [Tabela 34](Tabela-34.csv) · [Transições](C3-2-transicoes.csv) |
| §7.7, Tabela 35 e Figura 35 | Atualizar chamadas, médias, desvio-padrão, participação por operação, aumento por limite, excedentes, saldos e as condições dominadas. A regra de crescimento de tokens por acerto líquido tem duas exceções. Atualizar o texto final para 87.318 requisições concluídas e distinguir os 156.945 eventos atribuídos. | [Tabela 35](Tabela-35.csv) · [Tabela 47](Tabela-47.csv) · [Tabela 48](Tabela-48.csv) · [Tabela 49](Tabela-49.csv) · [Tabela 66](Tabela-66.csv) · [Figura 35](Figura-35.csv) |
| §7.8 | Atualizar as quatro respostas à luz da nova matriz. A interpretação do nano em QP2 e o diagnóstico na classe em QP3 precisam de revisão substantiva. As quatro conclusões estão recapituladas no relatório. | [Síntese do relatório](Relatorio-da-apuracao-integrada.md) |
| §7.9 | Atualizar a maior variação da sensibilidade para 0,71 p.p. no nano contra semântica em 5. Manter o alcance observacional das diferenças entre obras e da variabilidade. Rever o trecho sobre empates e a documentação da janela observada do Ollama. | [Tabela 67](Tabela-67.csv) · [Separação dos acervos](separacao-dos-acervos.json) |

## Exemplos que exigem decisão editorial

| Caso | Registro e interpretação |
| --- | --- |
| Vidro de Arapeí | O nano em 15 seleciona corretamente 102162. O exemplo antigo de código rejeitado sai da discussão dos resultados. Monções, serviço ind-moncoes-casas-mem-S9_3-U03, ilustra uma perda de rota durante a classe apesar de uma hipótese admissível. |
| Pavimentação da CEASA de Curitiba | O grupo escolhido pelo Gemini em 15 elimina a rota para 104387. O quadro do caso pode ser preservado após conferência do rastro atualizado. |
| Chapisco de Avanhandava | O Gemini em 15 tem candidato aceitável e retorna vazio. Como exemplo de conflito, usar o caso ind-arapei-cem-mem-S16_2_2_1-U01, com a dimensão solicitada de 40 MM e as composições aceitáveis 89798, 89799 e 89800 com 50, 75 e 100 MM. |
| Eletroduto de Moju | As 12 rotas iniciais e a perda anterior à lista global do Inkling em 15 permanecem observáveis. Os registros não individualizam a causa da perda. |
| Cavalete de Arapeí | O corte global permanece observado com Inkling em 15, com códigos aceitáveis 95634 a 95639 nas listas locais. |
| Telhamento de Avanhandava | O Gemini se abstém em 15 com 94213 disponível, mantendo o exemplo de decisão final sem seleção. |
| Eletroduto do TCE de Goiás | O Gemini se abstém em 10 e 15, com perda anterior à lista global nos dois casos. Nenhum caso análogo com a combinação completa do conflito persistente e ganho de 10 para 15 foi confirmado. O vaso de Cafelândia, ind-cafelandia-industrial-mem-S2_12_2_1-U15, ilustra ganho de acerto e mudança no mapa diagnóstico, com candidatos aceitáveis já presentes em 10. |
| Piso de Leme | As quatro listas híbridas em 15 ficaram iguais, com 103913 em 15º. Usar somente para ilustrar decisões diferentes com lista igual, se pertinente. |
| Reservatório de Cafelândia | O nano manteve 102623 incorreto em 5 e 10. Para mudança de acerto com corpo e provedor/modelo coincidentes, usar ind-arapei-cem-mem-S16_2_2_3-U01 em 10 e 15. |

Os identificadores, a entrada, o padrão de referência, as seleções e as listas por condição estão no [índice de exemplos](exemplos-indice.csv) e no [JSON compactado dos rastros](exemplos-rastros.json.gz).

## Conclusões, apêndices e figuras

| Local | Atualização necessária |
| --- | --- |
| Cap. 8, conclusões | Preservar a descrição do método, as contribuições, os denominadores e a vantagem dos três modelos em todos os limites. Corrigir máximo, exceções do nano, interpretação de disponibilidade, razão de consumo em 15 e saldo 55/5. A conclusão sobre o potencial do método deve continuar delimitada ao acervo e às configurações avaliadas. |
| Cap. 8, trabalhos futuros | Preservar as ideias de estudos de ablação, manutenção de hipóteses e ensaios controlados de respostas repetidas. A nova apuração reforça examinar o custo do contexto da seleção de grupos e a decisão final do nano. |
| Apêndice B | Preservar os esquemas e as transcrições conforme o Pacote 02. Verificar que nenhuma remissão ao caso antigo de código VIDRO reapareça. |
| Apêndice C.1, Tabelas 43–46 | Atualizar as matrizes de resultados e as colunas de disponibilidade e escolhas. |
| Apêndice C.2, Tabelas 47–49 | Substituir utilização por condição, requisições concluídas por família e modelo e utilização por operação. |
| Apêndice C.3, Tabela 50 | Atualizar os identificadores da versão pública quando disponível. A entrega audita a proveniência local. |
| Apêndice C.3.1, Tabela 51 | Atualizar os casos antigos, as identificações e os limites. A seleção final dos casos editoriais pode ser feita com o inventário acima. |
| Apêndice C.3.2 | Atualizar grupos, ligação entre recibos e resultados finais e exemplo de mesma requisição. |
| Apêndice C.3.3 | Atualizar multiplicidade nos ramos para 1.549/4.002, com 415 serviços expostos na união. |
| Apêndice C.4, Tabelas 52–67 | Substituir todas as tabelas de contraste, recortes, recuperação, diagnóstico, eficiência e sensibilidade pelos CSV respectivos. As populações e as fórmulas centrais foram preservadas. |
| Figuras de resultados | A Figura 31 usa a matriz de Hit@1. A Figura 32 usa as oito diferenças contra a híbrida por origem em 15. A Figura 33 usa disponibilidade e acerto por condição em 15. A Figura 34 usa as três categorias agregadas de insucesso em 15. A Figura 35 usa Hit@1 e média de tokens atribuídos para as 80 condições, com eixo de tokens logarítmico. |
