# Protocolo do mapeamento sistemático sobre associação a itens de custos

## **Objetivo do mapeamento**

Identificar e analisar métodos computacionais que utilizam informações textuais sobre serviços, materiais ou componentes da construção civil para recuperar, ordenar ou selecionar itens individuais de bases de custos, caracterizando as estratégias de associação empregadas, os procedimentos de avaliação e as limitações relatadas.

## **Questões de pesquisa**

| ID  | Questão de pesquisa                                                                                            |
| --- | -------------------------------------------------------------------------------------------------------------- |
| QP1 | Quais informações textuais são utilizadas como entrada e a quais tipos de itens de custos elas são associadas? |
| QP2 | Quais métodos computacionais são empregados para recuperar ou selecionar itens de bases de custos?             |
| QP3 | Como os métodos são avaliados e quais resultados são relatados?                                                |
| QP4 | Quais limitações são relatadas nos trabalhos?                                                                  |

## **Aspectos investigados por questão de pesquisa**

**QP1 — Caracterização da tarefa**

- Origem das informações textuais.
- Tipos de descrições processadas.
- Bases de custos utilizadas.
- Tipos de registros associados, como serviços, materiais e insumos.

**QP2 — Caracterização dos métodos**

- Técnicas de processamento textual.
- Estratégias de recuperação de candidatos.
- Estratégias de seleção do item final.
- Utilização de conhecimento estruturado, ontologias, grafos de conhecimento e LLMs.

**QP3 — Avaliação dos métodos**

- Conjuntos de dados utilizados.
- Quantidade de instâncias avaliadas.
- Construção do padrão de referência.
- Métricas de avaliação.
- Métodos de comparação.
- Resultados obtidos.

**QP4 — Limitações**

- Ambiguidade das descrições.
- Ausência de informações técnicas.
- Dificuldades na recuperação ou seleção dos itens.
- Restrições de generalização.
- Custos computacionais.

## **Critérios de inclusão**

Serão incluídos os trabalhos que atenderem a todos os seguintes critérios:

| Código | Critério                                                                                                                                                                                    |
| ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| IC1    | O trabalho utiliza informações textuais sobre serviços, materiais ou componentes da construção civil.                                                                                       |
| IC2    | O método utiliza essas informações textuais para recuperar, ordenar ou selecionar itens individuais previamente existentes em uma base de custos da construção civil.                       |
| IC3    | O trabalho apresenta ou investiga um método computacional, descrevendo suficientemente a entrada, o procedimento de associação e o resultado produzido.                                     |
| IC4    | O trabalho é publicado como artigo de periódico ou conferência, trabalho de conclusão de curso, dissertação ou tese, sendo os três últimos disponibilizados em repositórios institucionais. |

## **Critérios de exclusão**

| Código | Critério                                                                                                                                                                                 |
| ------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| EC1    | Trabalhos limitados à extração de informações, à classificação de descrições em categorias ou à estruturação de bases de dados, sem realizar a associação a itens individuais de custos. |
| EC2    | Trabalhos limitados à previsão ou à geração de valores de custos, sem recuperar ou selecionar itens individuais de uma base de custos.                                                   |

## **Definições complementares para aplicação dos critérios**

Para fins deste mapeamento, considera-se item individual de uma base de custos uma entrada identificável em um catálogo ou tabela de referência de custos, como um registro correspondente à instalação de determinado tipo de tubo. A associação pode constituir a tarefa principal do método ou uma etapa de um processo computacional mais amplo.

As informações textuais podem ser provenientes de diferentes fontes, incluindo documentos de projeto, especificações, listas de quantitativos e modelos digitais de edificações. Para o IC1, também serão consideradas informações textuais estruturadas, desde que sejam utilizadas pelo método para realizar a associação. Descrições livres de serviços, nomes textuais de componentes BIM, descrições de tarefas de cronograma e descrições combinadas a propriedades geométricas atendem ao critério. Entradas constituídas exclusivamente por coordenadas, atributos numéricos ou um código previamente associado ao item de custo não atendem ao IC1.

A identificação de um item individual de custo será considerada demonstrada quando o resultado da associação permitir identificar uma entrada preexistente de uma base de custos, por meio de código, identificador, descrição ou outro mecanismo de referência. A recuperação do respectivo valor monetário não é condição necessária para a elegibilidade.

A atribuição de um código de classificação, categoria ou configuração técnica não será considerada suficiente quando não houver evidência de que o resultado corresponde a uma entrada individual de uma base de custos.

A base de custos poderá ser oficial, comercial ou construída pelos autores do trabalho, desde que seus registros existam antes da operação de associação analisada.

O IC2 delimita a tarefa investigada ao exigir o uso de informações textuais para identificar registros individuais de uma base de custos. As regras de seleção e de tratamento de casos ambíguos são apresentadas nas subseções 1.8.3 e 1.8.4.

São elegíveis trabalhos que utilizem quaisquer técnicas computacionais compatíveis com os critérios. Isso inclui estudos que investiguem métodos existentes e trabalhos sem avaliação experimental. A existência e as características da avaliação serão registradas durante a extração dos dados.

Trabalhos secundários que apenas sintetizam métodos existentes, sem apresentar ou investigar diretamente um método computacional de associação, não integrarão o corpus principal.

## **Estratégia de busca nas bases bibliográficas**

As buscas abrangerão Scopus, Web of Science Core Collection, IEEE Xplore e ACM Digital Library. A seleção por tipo de publicação seguirá o IC4. Na execução, serão registrados a coleção, a interface, as consultas efetivamente submetidas, a data, os filtros empregados, a contagem de resultados e os arquivos exportados. Os resultados de todas as consultas serão reunidos e terão suas duplicatas identificadas. Para cada registro, serão preservadas as fontes e as consultas de origem.

### **Justificativa da seleção das bases**

O problema investigado reúne duas literaturas. Os estudos sobre orçamentação e documentação de obras podem aparecer em periódicos de construção e engenharia civil. Os métodos de associação textual também podem ser publicados em periódicos e anais de computação e engenharia. Por isso, a busca reúne duas bases multidisciplinares e duas bibliotecas especializadas.

| Base | Justificativa para o mapeamento |
| --- | --- |
| Scopus | A cobertura multidisciplinar de periódicos e anais permite buscar estudos de orçamentação e construção junto a trabalhos de computação aplicada e recuperação de informação. [Cobertura da Scopus](https://www.elsevier.com/products/scopus/content) |
| Web of Science Core Collection | A combinação dos índices de periódicos e de anais oferece cobertura adicional para trabalhos de engenharia civil e áreas relacionadas. A consulta será executada na Core Collection, que constitui a coleção de referência deste mapeamento na plataforma. [Visão geral da Core Collection](https://webofscience.zendesk.com/hc/en-us/articles/26916195552401-Web-of-Science-Core-Collection-Overview) |
| IEEE Xplore | A cobertura de periódicos e anais de engenharia e computação permite buscar trabalhos sobre métodos computacionais aplicados a documentação de projetos, modelos digitais e orçamentação. [Cobertura do IEEE Xplore](https://ieeexplore.ieee.org/Xplorehelp/overview-of-ieee-xplore/about-content) |
| ACM Digital Library | A coleção ACM Full-Text reúne publicações de computação, incluindo anais e periódicos. Seu papel é buscar trabalhos que investigam a associação a itens de custos pela perspectiva de processamento textual, vinculação ou recuperação de entidades. [Guia da ACM Digital Library](https://libraries.acm.org/binaries/content/assets/libraries/new_acm-digital-library-user-guide.pdf) |

A identificação dos trabalhos é realizada por buscas estruturadas nas quatro bases selecionadas e pelas fontes complementares previstas no protocolo. A cobertura dessas fontes e das expressões de busca delimita a interpretação dos resultados.

A sobreposição entre as fontes será tratada na deduplicação. A consulta às quatro bases cobre coleções com perfis diferentes.

### **Política de idiomas**

Serão elegíveis trabalhos em qualquer idioma. As buscas nas bases serão executadas sem filtro de idioma. Quando necessário, será utilizada uma tradução para apoiar a triagem ou a leitura, com registro do recurso utilizado. Dúvidas que a tradução não permita resolver seguirão o tratamento de casos ambíguos.

### **Política de recorte temporal**

A busca abrangerá o período desde o início da cobertura de cada fonte, sem data inicial mínima de publicação. O corte superior de 18 de dezembro de 2026 será mantido na próxima busca e aplicado às três origens de identificação, para comparar as estratégias no mesmo recorte de publicação. Serão considerados trabalhos publicados ou disponibilizados em versão elegível até essa data. Quando houver publicação antecipada em meio eletrônico e publicação posterior em fascículo ou volume, será adotada a primeira data de publicação da versão elegível. As datas efetivas das consultas e as diferenças de cobertura entre as fontes serão registradas. A indexação das bases pode mudar entre as execuções, mesmo com o mesmo corte de publicação. A interpretação das diferenças de recuperação considerará essa possibilidade.

### PICOC e papel dos termos na busca

| Elemento | Delimitação no mapeamento | Aplicação |
| --- | --- | --- |
| População | Descrições de serviços, materiais ou componentes construtivos. | Termos de texto, descrição, especificação e quantitativos ajudam a localizar as entradas. O IC1 será conferido na seleção. |
| Intervenção | Recuperação, ordenação ou seleção computacional de um item de custos a partir de informações textuais. | Termos de associação, recuperação e processamento textual identificam métodos candidatos. A operação e seu destino serão conferidos pelo IC2. |
| Comparação | Métodos ou configurações de referência apresentados pelos próprios trabalhos. | Serão examinados na QP3, quando disponíveis. |
| Desfecho | Evidências de avaliação e resultados da associação. | Serão extraídos na QP3 com suas métricas e unidades de análise. |
| Contexto | Construção civil e uso de bases de custos. | A construção civil compõe todas as rotas. Na terceira rota, o vínculo com uma base de custos é verificado na seleção. |

### Trabalhos de controle da próxima busca

O conjunto de calibração reúne os doze trabalhos abaixo. A recuperação anterior refere-se às exportações de 18 de dezembro de 2026. Oito trabalhos foram recuperados pelas bases, dois foram identificados exclusivamente pela matriz e dois estavam ausentes da seleção inicial. A situação da indexação individual será documentada por base na próxima busca, especialmente para os quatro trabalhos ausentes das exportações anteriores, incluindo o TCC de Sobreira.

| Trabalho | Identificador | Recuperação nas buscas anteriores |
| --- | --- | --- |
| Akanbi et al. (2019) | `10.1061/9780784482421.051` | Scopus e Web of Science |
| Akanbi e Zhang (2021) | `10.1016/j.autcon.2021.103835` | Scopus e Web of Science |
| Jafary et al. | `10.1080/15623599.2025.2558070` | Scopus e Web of Science |
| Al-Derham et al. (2026) | `10.3390/buildings16112103` | Scopus e Web of Science |
| Bagants et al. (2026) | `10.30525/2256-0742/2026-12-5-78-85` | Web of Science |
| Abdelsalam et al. (2026) | `10.3390/buildings16030485` | Scopus e Web of Science |
| Agentic generative AI (2025) | `10.3389/fbuil.2025.1678156` | Scopus e Web of Science |
| Cassandro et al. (2026) | `10.36680/j.itcon.2026.063` | Matriz complementar |
| Gatto et al. (2024) | `Polimi 11311/1280791` | Ausente nas exportações |
| Šebelle e Žák (2026) | `10.3390/architecture6040236` | Ausente nas exportações |
| Jafary et al. (2025), avaliação imobiliária | `10.1016/j.habitatint.2025.103515` | Scopus e Web of Science |
| Sobreira (2026) | `IFRO 123456789/3058` | Matriz complementar |

Gatto et al. (2024) e Šebelle e Žák (2026) foram conferidos em texto integral e atendem aos critérios de elegibilidade. Os trabalhos de controle serão usados para avaliar e, quando necessário, ajustar as expressões de busca. O desempenho da expressão resultante nesse conjunto descreve a recuperação observada na calibração. Uma validação independente exigiria um conjunto que não tivesse sido utilizado no ajuste. A seleção do novo corpus seguirá o procedimento de elegibilidade e o registro das fontes previsto neste protocolo.

Para diagnosticar a cobertura poderão ser consultados índices bibliográficos, catálogos, editoras e repositórios institucionais além do Portal de Periódicos. A verificação registrará o identificador individual, a fonte da evidência e a data de indexação, quando disponível. Liu et al. (2016) e os estudos de Lee et al. (2014 e 2023) integram o registro de casos de fronteira do IC2. Koo et al. (2008) permanece como candidato com texto integral pendente.

### Expressão geral

A expressão de busca foi construída iterativamente, considerando os conceitos centrais do mapeamento e a terminologia empregada na literatura. Buscas exploratórias e a análise de trabalhos de controle auxiliaram na identificação de termos adicionais relevantes ao escopo investigado. A expressão resultante foi adaptada às particularidades das bases bibliográficas selecionadas.

Os testes exploratórios mais recentes auxiliaram na incorporação de `work item*` ao bloco de referências de custos da primeira rota e de `classif*` ao bloco de associação da terceira rota. Na comparação com a expressão anterior, o total de registros únicos com o ajuste combinado passou de 135 para 161 na Scopus, de 57 para 61 na IEEE Xplore e de 6 para 8 na ACM Digital Library. Essas contagens constituem evidência complementar do ajuste.

Para a futura redação da Seção 3.2.3, a descrição do desenvolvimento da expressão toma como referências de nível de detalhamento a Seção 3.3 de [Bialek, Groenboom e Andrikopoulos (2026)](https://doi.org/10.1016/j.infsof.2025.107931) e o relato de refinamento com trabalhos previamente conhecidos em Ahmad et al. (2023), *Requirements Engineering for Artificial Intelligence Systems: A Systematic Mapping Study*.

A primeira rota combina o domínio da construção civil, as referências de custos, as operações de associação e os termos de processamento textual. A segunda cobre expressões de recuperação de preços e de conciliação de custos. A terceira busca trabalhos sobre quantitativos que utilizam processamento textual em tarefas de associação, inventário ambiental ou planejamento. Essa rota amplia a cobertura de trabalhos em que a associação a itens de custos aparece como uma etapa do método e pode estar descrita apenas no texto integral. A inclusão dos estudos das três rotas segue os mesmos critérios.

```text
(
  (construction OR building* OR BIM OR "building information model*" OR "civil engineering")
  AND ("cost item*" OR "cost database*" OR "cost catalog*" OR "cost code*" OR "unit price*" OR
   "schedule of rate*" OR "cost composition*" OR RSMeans OR "building cost index" OR "pay item*" OR "cost index*" OR "price database*" OR "price list*" OR "unit cost*" OR "price book*" OR "cost reference*" OR "work item*")
  AND (match* OR map* OR link* OR align* OR retriev* OR select* OR associat* OR classif*)
  AND (text* OR descript* OR specification* OR semantic* OR lexical OR "natural language" OR NLP OR
   "language model*" OR embedding*)
)
OR
(
  (construction OR building* OR BIM OR "building information model*" OR "civil engineering")
  AND ("price retrieval" OR "cost-revenue" OR "cost revenue" OR "cost reconciliation")
  AND (match* OR map* OR link* OR align* OR retriev* OR select* OR associat* OR classif*)
  AND (text* OR descript* OR specification* OR semantic* OR lexical OR "natural language" OR NLP OR
   "language model*" OR embedding* OR term* OR keyword* OR word*)
)
OR
(
  (construction OR building* OR BIM OR "building information model*" OR "civil engineering")
  AND ("bill of quantit*" OR "bills of quantit*" OR BOQ OR BOQs OR "quantity takeoff*" OR "quantity take off*" OR "quantity take-off*")
  AND (text* OR "natural language process*" OR NLP OR semantic* OR lexical OR embedding* OR
   "language model*")
  AND ("life cycle assess*" OR "life cycle inventor*" OR schedul* OR match* OR align* OR retriev* OR classif*)
)
```

### Scopus

Colar a consulta na **Advanced Search**. O campo `TITLE-ABS-KEY` pesquisa título, resumo e palavras-chave. [Ajuda oficial da Scopus](https://service.elsevier.com/app/answers/detail/a_id/11365/supporthub/scopus/)

```text
TITLE-ABS-KEY(
  (
    (construction OR building* OR BIM OR "building information model*" OR "civil engineering")
    AND ("cost item*" OR "cost database*" OR "cost catalog*" OR "cost code*" OR "unit price*" OR
     "schedule of rate*" OR "cost composition*" OR RSMeans OR "building cost index" OR "pay item*" OR "cost index*" OR "price database*" OR "price list*" OR "unit cost*" OR "price book*" OR "cost reference*" OR "work item*")
    AND (match* OR map* OR link* OR align* OR retriev* OR select* OR associat* OR classif*)
    AND (text* OR descript* OR specification* OR semantic* OR lexical OR "natural language" OR NLP OR
     "language model*" OR embedding*)
  )
  OR
  (
    (construction OR building* OR BIM OR "building information model*" OR "civil engineering")
    AND ("price retrieval" OR "cost-revenue" OR "cost revenue" OR "cost reconciliation")
    AND (match* OR map* OR link* OR align* OR retriev* OR select* OR associat* OR classif*)
    AND (text* OR descript* OR specification* OR semantic* OR lexical OR "natural language" OR NLP OR
     "language model*" OR embedding* OR term* OR keyword* OR word*)
  )
  OR
  (
    (construction OR building* OR BIM OR "building information model*" OR "civil engineering")
    AND ("bill of quantit*" OR "bills of quantit*" OR BOQ OR BOQs OR "quantity takeoff*" OR "quantity take off*" OR "quantity take-off*")
    AND (text* OR "natural language process*" OR NLP OR semantic* OR lexical OR embedding* OR
     "language model*")
    AND ("life cycle assess*" OR "life cycle inventor*" OR schedul* OR match* OR align* OR retriev* OR classif*)
  )
)
```

### Web of Science Core Collection

Selecionar **Web of Science Core Collection** e colar na **Advanced Search**, no **Query Builder**. O campo `TS` inclui título, resumo, palavras-chave dos autores e Keywords Plus. [Campos de busca da Core Collection](https://webofscience.zendesk.com/hc/en-us/articles/26916347018257-Web-of-Science-Core-Collection-Advanced-Search-Field-Tags)

```text
TS=(
  (
    (construction OR building* OR BIM OR "building information model*" OR "civil engineering")
    AND ("cost item*" OR "cost database*" OR "cost catalog*" OR "cost code*" OR "unit price*" OR
     "schedule of rate*" OR "cost composition*" OR RSMeans OR "building cost index" OR "pay item*" OR "cost index*" OR "price database*" OR "price list*" OR "unit cost*" OR "price book*" OR "cost reference*" OR "work item*")
    AND (match* OR map* OR link* OR align* OR retriev* OR select* OR associat* OR classif*)
    AND (text* OR descript* OR specification* OR semantic* OR lexical OR "natural language" OR NLP OR
     "language model*" OR embedding*)
  )
  OR
  (
    (construction OR building* OR BIM OR "building information model*" OR "civil engineering")
    AND ("price retrieval" OR "cost-revenue" OR "cost revenue" OR "cost reconciliation")
    AND (match* OR map* OR link* OR align* OR retriev* OR select* OR associat* OR classif*)
    AND (text* OR descript* OR specification* OR semantic* OR lexical OR "natural language" OR NLP OR
     "language model*" OR embedding* OR term* OR keyword* OR word*)
  )
  OR
  (
    (construction OR building* OR BIM OR "building information model*" OR "civil engineering")
    AND ("bill of quantit*" OR "bills of quantit*" OR BOQ OR BOQs OR "quantity takeoff*" OR "quantity take off*" OR "quantity take-off*")
    AND (text* OR "natural language process*" OR NLP OR semantic* OR lexical OR embedding* OR
     "language model*")
    AND ("life cycle assess*" OR "life cycle inventor*" OR schedul* OR match* OR align* OR retriev* OR classif*)
  )
)
```

### IEEE Xplore

No **Advanced Search → Command Search**, executar as seis consultas em metadados. As quatro primeiras dividem somente o bloco de termos de custos da primeira rota. A quinta corresponde à segunda rota e a sexta à terceira. As expressões combinam variantes literais e truncamentos dentro do limite de dez curingas por consulta. Esse vocabulário finito e os metadados disponíveis no IEEE Xplore podem gerar diferenças de recuperação em relação à expressão geral. Reunir os resultados das seis consultas por identificador de documento. [Ajuda do IEEE Xplore sobre campos e escopo](https://ieeexplore.ieee.org/Xplorehelp/searching-ieee-xplore/search-results-page) · [Regras de truncamento do IEEE Xplore](https://ieeexplore.ieee.org/Xplorehelp/searching-ieee-xplore/search-tips/)

#### IEEE 1

```text
((construction OR building OR buildings OR BIM OR "building information model" OR "building information models" OR "building information modeling" OR "building information modelling" OR "civil engineering") AND ("cost item" OR "cost items" OR "cost database" OR "cost databases" OR "cost catalog" OR "cost catalogs" OR "cost catalogue" OR "cost catalogues" OR "work item*") AND (match* OR map* OR link* OR align* OR retriev* OR select* OR associat* OR classif*) AND (text OR textual OR description OR descriptions OR specification OR specifications OR semantic OR semantics OR lexical OR "natural language" OR NLP OR "language model" OR "language models" OR embedding OR embeddings))
```

#### IEEE 2

```text
((construction OR building OR buildings OR BIM OR "building information model" OR "building information models" OR "building information modeling" OR "building information modelling" OR "civil engineering") AND ("cost code" OR "cost codes" OR "unit price" OR "unit prices" OR "schedule of rates" OR "cost composition" OR "cost compositions" OR RSMeans) AND (match* OR map* OR link* OR align* OR retriev* OR select* OR associat* OR classif*) AND (text OR textual OR description OR descriptions OR specification OR specifications OR semantic OR semantics OR lexical OR "natural language" OR NLP OR "language model" OR "language models" OR embedding OR embeddings))
```

#### IEEE 3

```text
((construction OR building OR buildings OR BIM OR "building information model" OR "building information models" OR "building information modeling" OR "building information modelling" OR "civil engineering") AND ("building cost index" OR "pay item" OR "pay items" OR "cost index" OR "cost indexes" OR "cost indices" OR "price database" OR "price list") AND (match* OR map* OR link* OR align* OR retriev* OR select* OR associat* OR classif*) AND (text OR textual OR description OR descriptions OR specification OR specifications OR semantic OR semantics OR lexical OR "natural language" OR NLP OR "language model" OR "language models" OR embedding OR embeddings))
```

#### IEEE 4

```text
((construction OR building OR buildings OR BIM OR "building information model" OR "building information models" OR "building information modeling" OR "building information modelling" OR "civil engineering") AND ("unit cost" OR "unit costs" OR "price book" OR "cost reference" OR "cost references") AND (match* OR map* OR link* OR align* OR retriev* OR select* OR associat* OR classif*) AND (text OR textual OR description OR descriptions OR specification OR specifications OR semantic OR semantics OR lexical OR "natural language" OR NLP OR "language model" OR "language models" OR embedding OR embeddings))
```

#### IEEE 5

```text
((construction OR building OR buildings OR BIM OR "building information model" OR "building information models" OR "building information modeling" OR "building information modelling" OR "civil engineering") AND ("price retrieval" OR "cost-revenue" OR "cost revenue" OR "cost reconciliation") AND (match* OR map* OR link* OR align* OR retriev* OR select* OR associat* OR classif*) AND (text OR textual OR description OR descriptions OR specification OR specifications OR semantic OR semantics OR lexical OR "natural language" OR NLP OR "language model" OR "language models" OR embedding OR embeddings OR term OR terms OR keyword OR keywords OR word OR words))
```

#### IEEE 6

```text
((construction OR building OR buildings OR BIM OR "building information model" OR "building information models" OR "building information modeling" OR "building information modelling" OR "civil engineering") AND ("bill of quantity" OR "bill of quantities" OR "bills of quantity" OR "bills of quantities" OR BOQ OR BOQs OR "quantity takeoff" OR "quantity takeoffs" OR "quantity take off" OR "quantity take offs" OR "quantity take-off" OR "quantity take-offs") AND (text* OR "natural language processing" OR NLP OR semantic* OR lexical OR embedding* OR "language model" OR "language models") AND ("life cycle assessment" OR "life cycle assessments" OR "life cycle inventory" OR "life cycle inventories" OR schedul* OR match* OR align* OR retriev* OR classif*))
```

### ACM Digital Library

Selecionar **ACM Full-Text Collection** no **Advanced Search**. Usar o editor exibido em **Edit Search → View Query Syntax** e colar cada expressão. Conferir na página de resultados a coleção e os campos exibidos. Cada alternativa é pesquisada em título, resumo ou palavras-chave. As três primeiras consultas dividem o bloco de custos da primeira rota. A quarta corresponde à segunda rota e a quinta à terceira. As formas literais delimitam as variantes pesquisadas na ACM. Reunir os resultados das cinco consultas por identificador ou DOI. [Guia da ACM Digital Library](https://libraries.acm.org/binaries/content/assets/libraries/new_acm-digital-library-user-guide.pdf) · [Busca avançada da ACM Digital Library](https://dl.acm.org/search/advanced)

#### ACM 1

```text
(((Title:(construction) OR Abstract:(construction) OR Keyword:(construction))
 OR (Title:(building) OR Abstract:(building) OR Keyword:(building))
 OR (Title:(buildings) OR Abstract:(buildings) OR Keyword:(buildings))
 OR (Title:(BIM) OR Abstract:(BIM) OR Keyword:(BIM))
 OR (Title:("building information model") OR Abstract:("building information model") OR Keyword:("building information model"))
 OR (Title:("building information models") OR Abstract:("building information models") OR Keyword:("building information models"))
 OR (Title:("building information modeling") OR Abstract:("building information modeling") OR Keyword:("building information modeling"))
 OR (Title:("building information modelling") OR Abstract:("building information modelling") OR Keyword:("building information modelling"))
 OR (Title:("civil engineering") OR Abstract:("civil engineering") OR Keyword:("civil engineering")))
AND ((Title:("cost item") OR Abstract:("cost item") OR Keyword:("cost item"))
 OR (Title:("cost items") OR Abstract:("cost items") OR Keyword:("cost items"))
 OR (Title:("cost database") OR Abstract:("cost database") OR Keyword:("cost database"))
 OR (Title:("cost databases") OR Abstract:("cost databases") OR Keyword:("cost databases"))
 OR (Title:("cost catalog") OR Abstract:("cost catalog") OR Keyword:("cost catalog"))
 OR (Title:("cost catalogs") OR Abstract:("cost catalogs") OR Keyword:("cost catalogs"))
 OR (Title:("cost catalogue") OR Abstract:("cost catalogue") OR Keyword:("cost catalogue"))
 OR (Title:("cost catalogues") OR Abstract:("cost catalogues") OR Keyword:("cost catalogues"))
 OR (Title:("cost code") OR Abstract:("cost code") OR Keyword:("cost code"))
 OR (Title:("cost codes") OR Abstract:("cost codes") OR Keyword:("cost codes"))
 OR (Title:("unit price") OR Abstract:("unit price") OR Keyword:("unit price"))
 OR (Title:("unit prices") OR Abstract:("unit prices") OR Keyword:("unit prices")) OR (Title:("work item") OR Abstract:("work item") OR Keyword:("work item")) OR (Title:("work items") OR Abstract:("work items") OR Keyword:("work items")))
AND ((Title:(match) OR Abstract:(match) OR Keyword:(match))
 OR (Title:(matches) OR Abstract:(matches) OR Keyword:(matches))
 OR (Title:(matched) OR Abstract:(matched) OR Keyword:(matched))
 OR (Title:(matching) OR Abstract:(matching) OR Keyword:(matching))
 OR (Title:(mapping) OR Abstract:(mapping) OR Keyword:(mapping))
 OR (Title:(link) OR Abstract:(link) OR Keyword:(link))
 OR (Title:(linking) OR Abstract:(linking) OR Keyword:(linking))
 OR (Title:(alignment) OR Abstract:(alignment) OR Keyword:(alignment))
 OR (Title:(retrieval) OR Abstract:(retrieval) OR Keyword:(retrieval))
 OR (Title:(retrieve) OR Abstract:(retrieve) OR Keyword:(retrieve))
 OR (Title:(selection) OR Abstract:(selection) OR Keyword:(selection))
 OR (Title:(association) OR Abstract:(association) OR Keyword:(association))
 OR (Title:(classification) OR Abstract:(classification) OR Keyword:(classification)))
AND ((Title:(text) OR Abstract:(text) OR Keyword:(text))
 OR (Title:(textual) OR Abstract:(textual) OR Keyword:(textual))
 OR (Title:(description) OR Abstract:(description) OR Keyword:(description))
 OR (Title:(descriptions) OR Abstract:(descriptions) OR Keyword:(descriptions))
 OR (Title:(specification) OR Abstract:(specification) OR Keyword:(specification))
 OR (Title:(specifications) OR Abstract:(specifications) OR Keyword:(specifications))
 OR (Title:(semantic) OR Abstract:(semantic) OR Keyword:(semantic))
 OR (Title:(semantics) OR Abstract:(semantics) OR Keyword:(semantics))
 OR (Title:(lexical) OR Abstract:(lexical) OR Keyword:(lexical))
 OR (Title:("natural language") OR Abstract:("natural language") OR Keyword:("natural language"))
 OR (Title:(NLP) OR Abstract:(NLP) OR Keyword:(NLP))
 OR (Title:("language model") OR Abstract:("language model") OR Keyword:("language model"))
 OR (Title:("language models") OR Abstract:("language models") OR Keyword:("language models"))
 OR (Title:(embedding) OR Abstract:(embedding) OR Keyword:(embedding))
 OR (Title:(embeddings) OR Abstract:(embeddings) OR Keyword:(embeddings))))
```

#### ACM 2

```text
(((Title:(construction) OR Abstract:(construction) OR Keyword:(construction))
 OR (Title:(building) OR Abstract:(building) OR Keyword:(building))
 OR (Title:(buildings) OR Abstract:(buildings) OR Keyword:(buildings))
 OR (Title:(BIM) OR Abstract:(BIM) OR Keyword:(BIM))
 OR (Title:("building information model") OR Abstract:("building information model") OR Keyword:("building information model"))
 OR (Title:("building information models") OR Abstract:("building information models") OR Keyword:("building information models"))
 OR (Title:("building information modeling") OR Abstract:("building information modeling") OR Keyword:("building information modeling"))
 OR (Title:("building information modelling") OR Abstract:("building information modelling") OR Keyword:("building information modelling"))
 OR (Title:("civil engineering") OR Abstract:("civil engineering") OR Keyword:("civil engineering")))
AND ((Title:("schedule of rates") OR Abstract:("schedule of rates") OR Keyword:("schedule of rates"))
 OR (Title:("cost composition") OR Abstract:("cost composition") OR Keyword:("cost composition"))
 OR (Title:("cost compositions") OR Abstract:("cost compositions") OR Keyword:("cost compositions"))
 OR (Title:(RSMeans) OR Abstract:(RSMeans) OR Keyword:(RSMeans))
 OR (Title:("building cost index") OR Abstract:("building cost index") OR Keyword:("building cost index"))
 OR (Title:("pay item") OR Abstract:("pay item") OR Keyword:("pay item"))
 OR (Title:("pay items") OR Abstract:("pay items") OR Keyword:("pay items"))
 OR (Title:("cost index") OR Abstract:("cost index") OR Keyword:("cost index"))
 OR (Title:("cost indexes") OR Abstract:("cost indexes") OR Keyword:("cost indexes"))
 OR (Title:("cost indices") OR Abstract:("cost indices") OR Keyword:("cost indices"))
 OR (Title:("price database") OR Abstract:("price database") OR Keyword:("price database"))
 OR (Title:("price list") OR Abstract:("price list") OR Keyword:("price list")))
AND ((Title:(match) OR Abstract:(match) OR Keyword:(match))
 OR (Title:(matches) OR Abstract:(matches) OR Keyword:(matches))
 OR (Title:(matched) OR Abstract:(matched) OR Keyword:(matched))
 OR (Title:(matching) OR Abstract:(matching) OR Keyword:(matching))
 OR (Title:(mapping) OR Abstract:(mapping) OR Keyword:(mapping))
 OR (Title:(link) OR Abstract:(link) OR Keyword:(link))
 OR (Title:(linking) OR Abstract:(linking) OR Keyword:(linking))
 OR (Title:(alignment) OR Abstract:(alignment) OR Keyword:(alignment))
 OR (Title:(retrieval) OR Abstract:(retrieval) OR Keyword:(retrieval))
 OR (Title:(retrieve) OR Abstract:(retrieve) OR Keyword:(retrieve))
 OR (Title:(selection) OR Abstract:(selection) OR Keyword:(selection))
 OR (Title:(association) OR Abstract:(association) OR Keyword:(association))
 OR (Title:(classification) OR Abstract:(classification) OR Keyword:(classification)))
AND ((Title:(text) OR Abstract:(text) OR Keyword:(text))
 OR (Title:(textual) OR Abstract:(textual) OR Keyword:(textual))
 OR (Title:(description) OR Abstract:(description) OR Keyword:(description))
 OR (Title:(descriptions) OR Abstract:(descriptions) OR Keyword:(descriptions))
 OR (Title:(specification) OR Abstract:(specification) OR Keyword:(specification))
 OR (Title:(specifications) OR Abstract:(specifications) OR Keyword:(specifications))
 OR (Title:(semantic) OR Abstract:(semantic) OR Keyword:(semantic))
 OR (Title:(semantics) OR Abstract:(semantics) OR Keyword:(semantics))
 OR (Title:(lexical) OR Abstract:(lexical) OR Keyword:(lexical))
 OR (Title:("natural language") OR Abstract:("natural language") OR Keyword:("natural language"))
 OR (Title:(NLP) OR Abstract:(NLP) OR Keyword:(NLP))
 OR (Title:("language model") OR Abstract:("language model") OR Keyword:("language model"))
 OR (Title:("language models") OR Abstract:("language models") OR Keyword:("language models"))
 OR (Title:(embedding) OR Abstract:(embedding) OR Keyword:(embedding))
 OR (Title:(embeddings) OR Abstract:(embeddings) OR Keyword:(embeddings))))
```

#### ACM 3

```text
(((Title:(construction) OR Abstract:(construction) OR Keyword:(construction))
 OR (Title:(building) OR Abstract:(building) OR Keyword:(building))
 OR (Title:(buildings) OR Abstract:(buildings) OR Keyword:(buildings))
 OR (Title:(BIM) OR Abstract:(BIM) OR Keyword:(BIM))
 OR (Title:("building information model") OR Abstract:("building information model") OR Keyword:("building information model"))
 OR (Title:("building information models") OR Abstract:("building information models") OR Keyword:("building information models"))
 OR (Title:("building information modeling") OR Abstract:("building information modeling") OR Keyword:("building information modeling"))
 OR (Title:("building information modelling") OR Abstract:("building information modelling") OR Keyword:("building information modelling"))
 OR (Title:("civil engineering") OR Abstract:("civil engineering") OR Keyword:("civil engineering")))
AND ((Title:("unit cost") OR Abstract:("unit cost") OR Keyword:("unit cost"))
 OR (Title:("unit costs") OR Abstract:("unit costs") OR Keyword:("unit costs"))
 OR (Title:("price book") OR Abstract:("price book") OR Keyword:("price book"))
 OR (Title:("cost reference") OR Abstract:("cost reference") OR Keyword:("cost reference"))
 OR (Title:("cost references") OR Abstract:("cost references") OR Keyword:("cost references")))
AND ((Title:(match) OR Abstract:(match) OR Keyword:(match))
 OR (Title:(matches) OR Abstract:(matches) OR Keyword:(matches))
 OR (Title:(matched) OR Abstract:(matched) OR Keyword:(matched))
 OR (Title:(matching) OR Abstract:(matching) OR Keyword:(matching))
 OR (Title:(mapping) OR Abstract:(mapping) OR Keyword:(mapping))
 OR (Title:(link) OR Abstract:(link) OR Keyword:(link))
 OR (Title:(linking) OR Abstract:(linking) OR Keyword:(linking))
 OR (Title:(alignment) OR Abstract:(alignment) OR Keyword:(alignment))
 OR (Title:(retrieval) OR Abstract:(retrieval) OR Keyword:(retrieval))
 OR (Title:(retrieve) OR Abstract:(retrieve) OR Keyword:(retrieve))
 OR (Title:(selection) OR Abstract:(selection) OR Keyword:(selection))
 OR (Title:(association) OR Abstract:(association) OR Keyword:(association))
 OR (Title:(classification) OR Abstract:(classification) OR Keyword:(classification)))
AND ((Title:(text) OR Abstract:(text) OR Keyword:(text))
 OR (Title:(textual) OR Abstract:(textual) OR Keyword:(textual))
 OR (Title:(description) OR Abstract:(description) OR Keyword:(description))
 OR (Title:(descriptions) OR Abstract:(descriptions) OR Keyword:(descriptions))
 OR (Title:(specification) OR Abstract:(specification) OR Keyword:(specification))
 OR (Title:(specifications) OR Abstract:(specifications) OR Keyword:(specifications))
 OR (Title:(semantic) OR Abstract:(semantic) OR Keyword:(semantic))
 OR (Title:(semantics) OR Abstract:(semantics) OR Keyword:(semantics))
 OR (Title:(lexical) OR Abstract:(lexical) OR Keyword:(lexical))
 OR (Title:("natural language") OR Abstract:("natural language") OR Keyword:("natural language"))
 OR (Title:(NLP) OR Abstract:(NLP) OR Keyword:(NLP))
 OR (Title:("language model") OR Abstract:("language model") OR Keyword:("language model"))
 OR (Title:("language models") OR Abstract:("language models") OR Keyword:("language models"))
 OR (Title:(embedding) OR Abstract:(embedding) OR Keyword:(embedding))
 OR (Title:(embeddings) OR Abstract:(embeddings) OR Keyword:(embeddings))))
```

#### ACM 4

```text
(((Title:(construction) OR Abstract:(construction) OR Keyword:(construction))
 OR (Title:(building) OR Abstract:(building) OR Keyword:(building))
 OR (Title:(buildings) OR Abstract:(buildings) OR Keyword:(buildings))
 OR (Title:(BIM) OR Abstract:(BIM) OR Keyword:(BIM))
 OR (Title:("building information model") OR Abstract:("building information model") OR Keyword:("building information model"))
 OR (Title:("building information models") OR Abstract:("building information models") OR Keyword:("building information models"))
 OR (Title:("building information modeling") OR Abstract:("building information modeling") OR Keyword:("building information modeling"))
 OR (Title:("building information modelling") OR Abstract:("building information modelling") OR Keyword:("building information modelling"))
 OR (Title:("civil engineering") OR Abstract:("civil engineering") OR Keyword:("civil engineering")))
AND ((Title:("price retrieval") OR Abstract:("price retrieval") OR Keyword:("price retrieval"))
 OR (Title:("cost-revenue") OR Abstract:("cost-revenue") OR Keyword:("cost-revenue"))
 OR (Title:("cost revenue") OR Abstract:("cost revenue") OR Keyword:("cost revenue"))
 OR (Title:("cost reconciliation") OR Abstract:("cost reconciliation") OR Keyword:("cost reconciliation")))
AND ((Title:(match) OR Abstract:(match) OR Keyword:(match))
 OR (Title:(matches) OR Abstract:(matches) OR Keyword:(matches))
 OR (Title:(matched) OR Abstract:(matched) OR Keyword:(matched))
 OR (Title:(matching) OR Abstract:(matching) OR Keyword:(matching))
 OR (Title:(mapping) OR Abstract:(mapping) OR Keyword:(mapping))
 OR (Title:(link) OR Abstract:(link) OR Keyword:(link))
 OR (Title:(linking) OR Abstract:(linking) OR Keyword:(linking))
 OR (Title:(alignment) OR Abstract:(alignment) OR Keyword:(alignment))
 OR (Title:(retrieval) OR Abstract:(retrieval) OR Keyword:(retrieval))
 OR (Title:(retrieve) OR Abstract:(retrieve) OR Keyword:(retrieve))
 OR (Title:(selection) OR Abstract:(selection) OR Keyword:(selection))
 OR (Title:(association) OR Abstract:(association) OR Keyword:(association))
 OR (Title:(classification) OR Abstract:(classification) OR Keyword:(classification)))
AND ((Title:(text) OR Abstract:(text) OR Keyword:(text))
 OR (Title:(textual) OR Abstract:(textual) OR Keyword:(textual))
 OR (Title:(description) OR Abstract:(description) OR Keyword:(description))
 OR (Title:(descriptions) OR Abstract:(descriptions) OR Keyword:(descriptions))
 OR (Title:(specification) OR Abstract:(specification) OR Keyword:(specification))
 OR (Title:(specifications) OR Abstract:(specifications) OR Keyword:(specifications))
 OR (Title:(semantic) OR Abstract:(semantic) OR Keyword:(semantic))
 OR (Title:(semantics) OR Abstract:(semantics) OR Keyword:(semantics))
 OR (Title:(lexical) OR Abstract:(lexical) OR Keyword:(lexical))
 OR (Title:("natural language") OR Abstract:("natural language") OR Keyword:("natural language"))
 OR (Title:(NLP) OR Abstract:(NLP) OR Keyword:(NLP))
 OR (Title:("language model") OR Abstract:("language model") OR Keyword:("language model"))
 OR (Title:("language models") OR Abstract:("language models") OR Keyword:("language models"))
 OR (Title:(embedding) OR Abstract:(embedding) OR Keyword:(embedding))
 OR (Title:(embeddings) OR Abstract:(embeddings) OR Keyword:(embeddings))
 OR (Title:(term) OR Abstract:(term) OR Keyword:(term))
 OR (Title:(terms) OR Abstract:(terms) OR Keyword:(terms))
 OR (Title:(keyword) OR Abstract:(keyword) OR Keyword:(keyword))
 OR (Title:(keywords) OR Abstract:(keywords) OR Keyword:(keywords))
 OR (Title:(word) OR Abstract:(word) OR Keyword:(word))
 OR (Title:(words) OR Abstract:(words) OR Keyword:(words))))
```

#### ACM 5

```text
(((Title:(construction) OR Abstract:(construction) OR Keyword:(construction))
 OR (Title:(building) OR Abstract:(building) OR Keyword:(building))
 OR (Title:(buildings) OR Abstract:(buildings) OR Keyword:(buildings))
 OR (Title:(BIM) OR Abstract:(BIM) OR Keyword:(BIM))
 OR (Title:("building information model") OR Abstract:("building information model") OR Keyword:("building information model"))
 OR (Title:("building information models") OR Abstract:("building information models") OR Keyword:("building information models"))
 OR (Title:("building information modeling") OR Abstract:("building information modeling") OR Keyword:("building information modeling"))
 OR (Title:("building information modelling") OR Abstract:("building information modelling") OR Keyword:("building information modelling"))
 OR (Title:("civil engineering") OR Abstract:("civil engineering") OR Keyword:("civil engineering")))
AND ((Title:("bill of quantity") OR Abstract:("bill of quantity") OR Keyword:("bill of quantity"))
 OR (Title:("bill of quantities") OR Abstract:("bill of quantities") OR Keyword:("bill of quantities"))
 OR (Title:("bills of quantity") OR Abstract:("bills of quantity") OR Keyword:("bills of quantity"))
 OR (Title:("bills of quantities") OR Abstract:("bills of quantities") OR Keyword:("bills of quantities"))
 OR (Title:(BOQ) OR Abstract:(BOQ) OR Keyword:(BOQ))
 OR (Title:(BOQs) OR Abstract:(BOQs) OR Keyword:(BOQs))
 OR (Title:("quantity takeoff") OR Abstract:("quantity takeoff") OR Keyword:("quantity takeoff"))
 OR (Title:("quantity takeoffs") OR Abstract:("quantity takeoffs") OR Keyword:("quantity takeoffs"))
 OR (Title:("quantity take off") OR Abstract:("quantity take off") OR Keyword:("quantity take off"))
 OR (Title:("quantity take offs") OR Abstract:("quantity take offs") OR Keyword:("quantity take offs"))
 OR (Title:("quantity take-off") OR Abstract:("quantity take-off") OR Keyword:("quantity take-off"))
 OR (Title:("quantity take-offs") OR Abstract:("quantity take-offs") OR Keyword:("quantity take-offs")))
AND ((Title:(text) OR Abstract:(text) OR Keyword:(text))
 OR (Title:(textual) OR Abstract:(textual) OR Keyword:(textual))
 OR (Title:("natural language processing") OR Abstract:("natural language processing") OR Keyword:("natural language processing"))
 OR (Title:(NLP) OR Abstract:(NLP) OR Keyword:(NLP))
 OR (Title:(semantic) OR Abstract:(semantic) OR Keyword:(semantic))
 OR (Title:(semantics) OR Abstract:(semantics) OR Keyword:(semantics))
 OR (Title:(lexical) OR Abstract:(lexical) OR Keyword:(lexical))
 OR (Title:(embedding) OR Abstract:(embedding) OR Keyword:(embedding))
 OR (Title:(embeddings) OR Abstract:(embeddings) OR Keyword:(embeddings))
 OR (Title:("language model") OR Abstract:("language model") OR Keyword:("language model"))
 OR (Title:("language models") OR Abstract:("language models") OR Keyword:("language models")))
AND ((Title:("life cycle assessment") OR Abstract:("life cycle assessment") OR Keyword:("life cycle assessment"))
 OR (Title:("life cycle assessments") OR Abstract:("life cycle assessments") OR Keyword:("life cycle assessments"))
 OR (Title:("life cycle inventory") OR Abstract:("life cycle inventory") OR Keyword:("life cycle inventory"))
 OR (Title:("life cycle inventories") OR Abstract:("life cycle inventories") OR Keyword:("life cycle inventories"))
 OR (Title:(schedule) OR Abstract:(schedule) OR Keyword:(schedule))
 OR (Title:(schedules) OR Abstract:(schedules) OR Keyword:(schedules))
 OR (Title:(scheduling) OR Abstract:(scheduling) OR Keyword:(scheduling))
 OR (Title:(match) OR Abstract:(match) OR Keyword:(match))
 OR (Title:(matches) OR Abstract:(matches) OR Keyword:(matches))
 OR (Title:(matching) OR Abstract:(matching) OR Keyword:(matching))
 OR (Title:(align) OR Abstract:(align) OR Keyword:(align))
 OR (Title:(alignment) OR Abstract:(alignment) OR Keyword:(alignment))
 OR (Title:(retrieve) OR Abstract:(retrieve) OR Keyword:(retrieve))
 OR (Title:(retrieval) OR Abstract:(retrieval) OR Keyword:(retrieval)) OR (Title:(classify) OR Abstract:(classify) OR Keyword:(classify)) OR (Title:(classifies) OR Abstract:(classifies) OR Keyword:(classifies)) OR (Title:(classified) OR Abstract:(classified) OR Keyword:(classified)) OR (Title:(classifying) OR Abstract:(classifying) OR Keyword:(classifying)) OR (Title:(classification) OR Abstract:(classification) OR Keyword:(classification))))
```

## **Origens de identificação dos trabalhos**

1. **Buscas sistemáticas nas quatro bases bibliográficas.** Serão registrados a base, a consulta, os campos pesquisados, os filtros, a data e o identificador de cada ocorrência.
2. **Matriz exploratória anterior.** As indicações registradas em *Matriz-comparativa-trabalhos-relacionados.csv* constituem a primeira fonte complementar. A seleção inicial examinou 19 indicações, das quais uma permanecia pendente de acesso.
3. **Pesquisa complementar para identificação de trabalhos de controle.** As publicações identificadas nessa pesquisa, incluindo Gatto et al. (2024) e Šebelle e Žák (2026), poderão integrar o novo corpus quando atenderem aos mesmos critérios de elegibilidade e à mesma data de corte. Será registrada a fonte pela qual cada trabalho foi identificado, com DOI ou outro identificador e endereço do registro, quando disponíveis.

Cada publicação será contabilizada uma vez após a deduplicação, com preservação de todas as origens verificadas. Um trabalho identificado exclusivamente por fonte complementar será contabilizado nessa origem. A recuperação pela expressão requer uma ocorrência registrada em uma das quatro bases.

### Referências para conferir a terceira rota

| Trabalho | Tarefa de associação a custos descrita no método |
| --- | --- |
| Gachkar et al. (2025), *Text-based algorithms for automating life cycle inventory analysis in building sector life cycle assessment studies* | Usa descrições de quantitativos para associar serviços às composições do catálogo BCCA como parte do inventário ambiental. [Artigo](https://doi.org/10.1016/j.jclepro.2024.144448) |
| Gachkar et al. (2026), *A data-driven workflow for automated life cycle assessment in building refurbishment* | Associa serviços de quantitativos a composições do BCCA em uma etapa do fluxo de avaliação ambiental. [Artigo](https://doi.org/10.1016/j.enbuild.2026.117460) |
| Donia et al. (2026), *An Integrated BIM–NLP Framework for Design-Informed Automated Construction Schedule Generation* | Compara descrições de itens dos quantitativos com entradas de uma tabela de preços em uma etapa do planejamento. [Artigo](https://doi.org/10.3390/designs10020043) |

# **1.6. Formulário de extração de dados**

## **Procedimento de extração**

A extração de dados será orientada pelas questões de pesquisa do mapeamento. Para cada trabalho incluído, serão registradas informações bibliográficas, características da tarefa de associação, características dos métodos computacionais, procedimentos de avaliação, resultados e limitações relatadas.

Quando um trabalho apresentar mais de uma tarefa de associação elegível, elas serão registradas separadamente, preservando sua vinculação ao trabalho de origem.

## **Campos de extração**

### **A. Identificação bibliográfica**

| ID  | Campo                                        | Tipo de dado        |
| --- | -------------------------------------------- | ------------------- |
| B01 | Identificador do trabalho                    | Identificador único |
| B02 | Título                                       | Texto               |
| B03 | Autores                                      | Texto               |
| B04 | Ano de publicação                            | Inteiro             |
| B05 | Tipo de publicação                           | Categoria           |
| B06 | Veículo de publicação ou instituição         | Texto               |
| B07 | DOI ou endereço eletrônico                   | Texto               |
| B08 | Fontes pelas quais o trabalho foi localizado | Lista               |

### **B. Caracterização da tarefa — QP1**

| ID  | Campo                                                       | Tipo de dado        |
| --- | ----------------------------------------------------------- | ------------------- |
| T01 | Identificador da tarefa                                     | Identificador único |
| T02 | Objetivo da tarefa de associação                            | Texto               |
| T03 | Origem das informações textuais                             | Categoria múltipla  |
| T04 | Características das informações utilizadas como entrada     | Texto               |
| T05 | Informações adicionais utilizadas conjuntamente com o texto | Texto               |
| T06 | Base de custos utilizada                                    | Texto               |
| T07 | Tipo de item de custo associado                             | Categoria múltipla  |
| T08 | Papel da associação no método apresentado                   | Categoria           |
| T09 | Resultado produzido pela associação                         | Texto               |

No campo T09, será registrado o tipo de saída da associação. As saídas previstas incluem seleção de um único item, lista ordenada de candidatos, conjunto não ordenado e abstenção.

### **C. Caracterização do método — QP2**

| ID  | Campo                                              | Tipo de dado       |
| --- | -------------------------------------------------- | ------------------ |
| M01 | Nome ou identificação do método                    | Texto              |
| M02 | Descrição geral do funcionamento                   | Texto              |
| M03 | Técnicas de processamento das informações textuais | Categoria múltipla |
| M04 | Estratégia de recuperação de candidatos            | Texto              |
| M05 | Estratégia de ordenação dos candidatos             | Texto              |
| M06 | Estratégia de seleção dos itens de custos          | Texto              |
| M07 | Utilização de características técnicas dos itens   | Texto              |
| M08 | Utilização de conhecimento estruturado             | Texto              |
| M09 | Utilização de modelos de linguagem                 | Texto              |
| M10 | Existência e papel da intervenção humana           | Texto              |

A distinção entre recuperação, ordenação e seleção deverá ser preservada. Essas operações podem ocorrer separadamente, conjuntamente ou não constituir etapas explícitas do método.

### **D. Caracterização da avaliação — QP3**

| ID  | Campo                                                     | Tipo de dado              |
| --- | --------------------------------------------------------- | ------------------------- |
| A01 | Existência de avaliação do método                         | Categoria                 |
| A02 | Tipo de avaliação realizada                               | Categoria múltipla        |
| A03 | Origem dos dados de avaliação                             | Texto                     |
| A04 | Quantidade de instâncias avaliadas                        | Número e unidade          |
| A05 | Quantidade de itens na base de custos                     | Número e unidade          |
| A06 | Origem e construção do padrão de referência               | Texto                     |
| A07 | Critério utilizado para considerar uma associação correta | Texto                     |
| A08 | Métodos ou configurações utilizados para comparação       | Texto                     |
| A09 | Métricas empregadas                                       | Lista                     |
| A10 | Resultados relatados                                      | Texto e valores numéricos |
| A11 | Avaliação do consumo computacional                        | Texto                     |
| A12 | Disponibilidade dos dados ou da implementação             | Categoria e texto         |

### **E. Caracterização das limitações — QP4**

| ID  | Campo                                                 | Tipo de dado |
| --- | ----------------------------------------------------- | ------------ |
| L01 | Limitações do método relatadas pelos autores          | Texto        |
| L02 | Limitações dos dados utilizados                       | Texto        |
| L03 | Limitações da avaliação                               | Texto        |
| L04 | Trabalhos futuros relacionados à tarefa de associação | Texto        |

As limitações identificadas durante a análise do mapeamento, mas não explicitamente reconhecidas pelos autores dos estudos, serão registradas separadamente das limitações relatadas.

Isso evita atribuir aos autores observações realizadas pelo pesquisador responsável pelo mapeamento.

## **Categorias iniciais de classificação**

Os campos categóricos utilizarão categorias inicialmente estabelecidas no protocolo, que poderão ser refinadas durante a extração dos dados.

| Campo                             | Categorias iniciais                                                                                                                                                                    |
| --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Tipo de publicação                | Artigo de periódico; artigo de conferência; TCC; dissertação; tese.                                                                                                                    |
| Origem das informações textuais   | Especificações técnicas; documentos de quantitativos; planilhas orçamentárias; cronogramas; modelos digitais de edificações; documentos de contratação; outras fontes.                 |
| Tipo de item de custo             | Composição de serviço; insumo; outro item individual de custo; tipo não especificado.                                                                                                  |
| Papel da associação               | Tarefa principal; etapa de um processo mais amplo.                                                                                                                                     |
| Técnicas de processamento textual | Regras e dicionários; recuperação lexical; recuperação semântica; recuperação híbrida; aprendizado de máquina; LLMs; outras técnicas.                                                  |
| Existência de avaliação           | Avaliação realizada; avaliação não realizada; informação não relatada.                                                                                                                 |
| Tipo de avaliação                 | Comparação com referências anotadas; avaliação por especialistas; comparação entre métodos; avaliação de consumo computacional; demonstração por exemplos; outras formas de avaliação. |

Um mesmo método poderá receber mais de uma classificação quando combinar diferentes técnicas ou procedimentos.

As distribuições da QP2 consideram as abordagens principais de cada tarefa. As configurações empregadas apenas para comparação experimental permanecem registradas na extração. A categoria de recuperação híbrida exige a integração explícita de resultados ou escores de recuperadores lexicais e semânticos para a mesma consulta. O emprego de técnicas lexicais e semânticas em etapas distintas ou em rotas alternativas constitui evidência das respectivas técnicas quando aplicáveis, mas não basta para atribuir a categoria de recuperação híbrida.

As categorias iniciais não constituem uma classificação definitiva da literatura. Novas categorias poderão ser estabelecidas a partir das características dos trabalhos incluídos, registrando-se as alterações e suas justificativas.

## **Tratamento de informações ausentes**

Serão adotadas as seguintes convenções:

| Valor | Significado                                                                      |
| ----- | -------------------------------------------------------------------------------- |
| NR    | Informação não relatada no trabalho.                                             |
| NA    | Campo não aplicável às características da tarefa ou do método.                   |
| IND   | Informação apresentada de maneira insuficiente para determinar o valor do campo. |

A ausência de informação no trabalho não será interpretada automaticamente como ausência da característica investigada.

## **Registro das evidências**

Para as informações metodológicas e experimentais extraídas, deverão ser registradas as respectivas evidências no trabalho de origem, indicando, quando possível, a página, a seção, a tabela ou a figura em que a informação foi localizada.

Os resultados quantitativos serão registrados juntamente com suas métricas, unidades de análise e condições experimentais, evitando a comparação de valores obtidos em condições distintas.

O campo de escopo indica se o resultado caracteriza a associação a itens de custos, uma etapa auxiliar, o consumo computacional, o esforço humano ou operacional, os dados ou a referência, ou o resultado do processo de aplicação, como a geração de quantitativos ou a estimativa monetária.

## **Validação do formulário**

Antes da extração formal, o formulário será aplicado a uma amostra de trabalhos que apresentem diferentes características de entrada, mecanismos de associação e procedimentos de avaliação.

Essa aplicação preliminar terá como finalidade verificar:

- A suficiência dos campos definidos.
- A clareza das categorias estabelecidas.
- A existência de ambiguidades na interpretação dos campos.
- A necessidade de incluir, remover ou modificar campos.
- A possibilidade de responder às questões de pesquisa utilizando as informações extraídas.

As alterações resultantes dessa etapa serão documentadas antes da consolidação do formulário.

Na aplicação realizada, foram selecionadas quatro publicações com diferentes entradas, técnicas de associação e desenhos de avaliação. Três passaram pela aplicação integral do formulário no início da extração formal. A quarta aplicação integral foi concluída posteriormente. Os campos centrais e os critérios de completude foram conferidos nas quatro publicações. A conferência manteve os 43 campos e os sete critérios, com registro das decisões de aplicação e da resolução dos julgamentos divergentes de completude.

# **1.7. Avaliação da completude e transparência do relato**

## **Objetivo da avaliação**

A avaliação examinará a completude das informações apresentadas pelos trabalhos incluídos, considerando os elementos necessários à compreensão dos métodos de associação e à interpretação das evidências relatadas. Os julgamentos serão feitos por critério, considerando a diversidade de desenhos metodológicos e tipos de avaliação.

## **Critérios de avaliação**

| ID  | Questão de avaliação                                                                                                         |
| --- | ---------------------------------------------------------------------------------------------------------------------------- |
| QA1 | O trabalho descreve claramente o problema ou a tarefa de associação investigada?                                             |
| QA2 | O trabalho caracteriza as informações utilizadas como entrada e os itens de custos que constituem o resultado da associação? |
| QA3 | O trabalho descreve suficientemente o procedimento computacional utilizado para realizar a associação?                       |
| QA4 | O trabalho caracteriza os dados utilizados na avaliação?                                                                     |
| QA5 | O trabalho descreve os procedimentos e critérios empregados na avaliação?                                                    |
| QA6 | O trabalho apresenta os resultados de maneira suficientemente clara para sua interpretação?                                  |
| QA7 | O trabalho explicita limitações relacionadas ao método ou à avaliação realizada?                                             |

## **Escala de avaliação**

Cada questão será avaliada conforme a seguinte escala:

| Julgamento    | Definição                                                                                                         |
| ------------- | ----------------------------------------------------------------------------------------------------------------- |
| Completo      | As informações necessárias à compreensão do aspecto avaliado são apresentadas.                                    |
| Parcial       | O aspecto é abordado, mas informações relevantes não são apresentadas ou permanecem insuficientemente detalhadas. |
| Ausente       | O trabalho não apresenta informações sobre o aspecto avaliado.                                                    |
| Não aplicável | O aspecto avaliado não se aplica às características do trabalho.                                                  |

As questões relacionadas especificamente à avaliação serão consideradas não aplicáveis aos trabalhos que não apresentem avaliação, sem que isso impeça o registro dessa ausência como uma característica do estudo.

No QA3, a descrição será julgada suficiente quando permitir compreender como o procedimento passa das informações de entrada à recuperação ou à seleção de itens de custos. A omissão de um parâmetro ou identificador será considerada conforme seu efeito sobre a compreensão dessa operação. No QA7, limitações do método ou da avaliação podem fundamentar o julgamento. A justificativa deve indicar o que o trabalho explicita sobre as consequências ou as condições de aplicação da limitação relatada.

## **Utilização dos resultados**

Os julgamentos serão utilizados para:

- Caracterizar a completude do relato dos trabalhos.
- Identificar informações frequentemente omitidas.
- Contextualizar a interpretação dos resultados experimentais.
- Identificar limitações das evidências disponíveis na literatura.

A avaliação não será utilizada como critério adicional de exclusão, nem será calculada uma pontuação global para ordenar os trabalhos segundo sua qualidade científica.

Cada julgamento será registrado juntamente com sua justificativa e, quando disponível, a localização das evidências que o fundamentam.

## **Validação dos critérios**

Os critérios serão aplicados preliminarmente a uma amostra de trabalhos para verificar a clareza das questões e a consistência dos julgamentos.

Eventuais ajustes serão documentados antes da aplicação formal da avaliação.

A aplicação dos critérios foi conferida na mesma amostra de quatro publicações usada para o formulário de extração. Os julgamentos por critério foram confrontados com as evidências dos textos e as divergências foram resolvidas no registro da conferência. Os sete critérios e a escala prevista foram mantidos.

# **1.8. Consolidação dos procedimentos metodológicos**

## **1.8.1. Unidade de análise**

A unidade principal de análise será o trabalho incluído no mapeamento.

Quando um trabalho apresentar mais de uma tarefa de associação elegível, cada tarefa será caracterizada separadamente. A relação entre o trabalho e suas respectivas tarefas será preservada durante a extração e a síntese dos dados.

Publicações distintas referentes ao mesmo estudo ou experimento serão identificadas e relacionadas, evitando a contabilização repetida das mesmas evidências.

As análises indicarão explicitamente se suas unidades de contagem correspondem a trabalhos, tarefas, métodos ou avaliações.

## **1.8.2. Procedimento de deduplicação**

Os registros recuperados nas diferentes fontes serão consolidados em um conjunto único.

A identificação de duplicatas considerará:

1. A coincidência de DOI ou de outro identificador persistente.
2. A correspondência entre títulos, autores e ano de publicação.
3. A inspeção individual dos casos em que as informações bibliográficas forem insuficientes ou divergentes.

Para cada conjunto de registros duplicados, será mantido um registro bibliográfico consolidado, preservando-se as informações sobre todas as fontes e consultas pelas quais o trabalho foi recuperado.

Publicações distintas relacionadas ao mesmo estudo não serão automaticamente tratadas como duplicatas bibliográficas.

## **1.8.3. Procedimento de seleção dos trabalhos**

A seleção será realizada em duas etapas, mediante a aplicação dos critérios IC1–IC4 e EC1–EC2 a todos os registros, independentemente da fonte.

### **Primeira etapa — Triagem de títulos e resumos**

Os títulos e resumos serão examinados mediante a aplicação dos critérios de elegibilidade.

Cada registro receberá uma das seguintes classificações:

- **Excluído** quando as informações disponíveis demonstrarem o não atendimento a um critério de inclusão ou o atendimento a um critério de exclusão.
- **Elegibilidade incerta** quando não houver evidência suficiente para excluir o trabalho e permanecer dúvida sobre a aplicação dos critérios. Será registrado o critério em dúvida.
- **Selecionado para leitura integral** quando as informações disponíveis indicarem que o trabalho atende aos critérios de elegibilidade.

Os registros selecionados e os de elegibilidade incerta serão encaminhados para leitura integral.

### **Segunda etapa — Leitura dos textos completos**

Os textos integrais recuperados serão examinados mediante a aplicação dos critérios de inclusão e exclusão. A inclusão requer evidências suficientes do atendimento a todos os critérios de inclusão e a não ocorrência dos critérios de exclusão. O texto integral avaliado será excluído se não houver evidências suficientes do atendimento a pelo menos um critério de inclusão ou se for constatada a ocorrência de um critério de exclusão.

O registro de cada trabalho incluirá os seguintes elementos.

- O resultado da análise de elegibilidade.
- O critério determinante, registrando se houve evidência de não atendimento ou se o atendimento não pôde ser demonstrado.
- Uma justificativa sucinta.
- A localização da evidência, quando pertinente.

### **Responsabilidade e conferência das decisões**

O pesquisador responsável toma as decisões definitivas de elegibilidade e confere a extração de dados e os julgamentos de completude com base nas fontes originais. Cada decisão terá sua justificativa, a indicação do critério aplicado e a localização da evidência, quando disponível. Em casos limítrofes ou divergentes, o pesquisador examinará as passagens pertinentes e, quando possível, discutirá a interpretação com o orientador. Serão registradas a divergência, a justificativa da decisão e a participação efetivamente realizada.

## **1.8.4. Tratamento de casos ambíguos**

Na leitura integral, as dúvidas de elegibilidade serão examinadas com base na descrição do método, nos resultados e nos materiais suplementares disponíveis. Em caso de dúvida sobre o IC1 ou o IC2, será verificado se o método utiliza informação textual para realizar a associação, se a saída identifica uma entrada individual de uma base de custos e se essa entrada existia antes da associação.

A elegibilidade será determinada considerando a operação efetivamente realizada pelo método, independentemente da terminologia empregada pelos autores.

Por exemplo, se um trabalho utilizar o termo *classificação* para descrever a seleção de um código individual de custo, a decisão será fundamentada nas características da operação.

Os textos integrais não recuperados serão registrados separadamente, com as tentativas de acesso, sem decisão de elegibilidade. Para os textos integrais avaliados, as dúvidas que persistirem após a conferência serão registradas na justificativa de exclusão pelo critério cujo atendimento não pôde ser confirmado. A elegibilidade incerta continua sendo um resultado da triagem inicial.

## **1.8.5. Procedimento de extração dos dados**

Após a determinação da elegibilidade, os trabalhos incluídos serão examinados mediante o formulário de extração.

A extração considerará exclusivamente as tarefas que atendam aos critérios temáticos do mapeamento, mesmo quando o trabalho apresentar outras operações computacionais.

As informações serão registradas preservando:

- Sua origem no trabalho.
- A tarefa de associação correspondente.
- O método ou configuração avaliada.
- As condições em que os resultados foram obtidos.

Após a extração, os registros serão revisados quanto à completude, à consistência das classificações e à correspondência com as evidências documentadas.

## **1.8.6. Procedimento de análise e síntese**

A análise dos dados combinará procedimentos quantitativos descritivos e síntese qualitativa, organizados segundo as questões de pesquisa.

| Questão | Procedimentos de análise previstos                                                                                  |
| ------- | ------------------------------------------------------------------------------------------------------------------- |
| QP1     | Classificação das entradas textuais, bases de custos, tipos de itens associados e contextos das tarefas.            |
| QP2     | Classificação e comparação das estratégias computacionais utilizadas na recuperação, ordenação e seleção dos itens. |
| QP3     | Caracterização dos dados, procedimentos, métricas, comparadores e resultados das avaliações.                        |
| QP4     | Identificação e agrupamento temático das limitações relatadas.                                                      |

As análises quantitativas poderão utilizar frequências absolutas e relativas, tabelas de distribuição e representações gráficas.

Quando uma tarefa ou um trabalho puder pertencer a múltiplas categorias, essa característica será considerada na interpretação das frequências, indicando-se os respectivos denominadores.

Os resultados quantitativos dos estudos serão interpretados considerando as particularidades dos conjuntos de dados, das tarefas, dos critérios de acerto e das métricas empregadas. Não serão agregados ou comparados diretamente resultados que não apresentem condições suficientemente comparáveis.

A comparação com o CostLink-KG considera duas dimensões. A proximidade da tarefa é examinada pela origem e pelo conteúdo das entradas textuais, pela granularidade dos itens de destino, pela base de custos e pela finalidade da associação. A proximidade metodológica é discutida a partir dos mecanismos de recuperação, ordenação e seleção, do papel do conhecimento estruturado e dos modelos de linguagem e da intervenção humana. As categorias direta, parcial e contextual da matriz referem-se à proximidade da tarefa.

## **1.8.7. Rastreabilidade do mapeamento**

Serão preservados os registros necessários à documentação das etapas do mapeamento, incluindo:

- Expressões de busca efetivamente utilizadas.
- Datas, fontes, campos e filtros das buscas.
- Registros bibliográficos recuperados.
- Registros de deduplicação.
- Decisões de elegibilidade.
- Motivos de exclusão.
- Dados extraídos.
- Julgamentos de completude do relato.
- Alterações realizadas no protocolo.

## **1.8.8. Alterações do protocolo**

Alterações posteriores à consolidação do protocolo serão documentadas mediante o registro:

- Do elemento modificado.
- Da descrição anterior e da descrição atualizada.
- Da justificativa da alteração.
- Da data em que a alteração foi realizada.
- Da etapa do mapeamento em que ocorreu.

Quando uma alteração afetar decisões ou dados anteriormente registrados, será examinada a necessidade de revisar os registros correspondentes.


### Registro da decisão de elegibilidade de 22 de dezembro de 2026

Em 22 de dezembro, o pesquisador responsável validou a aplicação de uma regra conclusiva à avaliação dos textos integrais recuperados. A regra substitui a possibilidade de um resultado inconclusivo nessa avaliação e explicita o nível de evidência necessário à inclusão. Foram registradas três exclusões por atendimento não demonstrado, duas por IC2 e uma por IC1. Os critérios, a triagem inicial e as 24 publicações incluídas foram preservados. As justificativas constam do [registro da validação](20-Decisoes-finais-de-elegibilidade.json) e as decisões anteriores permanecem na [versão histórica indicada nesse registro](19-Delimitacao-do-recorte.md).

### Registro da revisão de 19 de dezembro de 2026

As alterações foram consolidadas na Etapa 1 da auditoria metodológica, antes da revisão das expressões e da execução da próxima busca.

| Elemento | Redação ou situação anterior | Alteração e justificativa |
| --- | --- | --- |
| Objetivo e elegibilidade | O objetivo mencionava recuperação e seleção. As fronteiras do IC1 e do IC2 eram descritas de forma geral. | Incluiu-se a ordenação no objetivo e detalharam-se as entradas textuais, a identificação de itens preexistentes e o tratamento de trabalhos secundários para uniformizar a aplicação dos critérios. |
| Responsabilidade e divergências | As regras de decisão não explicitavam a responsabilidade pela conferência. | Identificou-se o pesquisador responsável pelas decisões e definiu-se a documentação da conferência e de eventuais divergências. |
| Fontes da busca | As quatro bases e a matriz exploratória compunham a seleção inicial. | Definiram-se três origens para a próxima busca e as regras de proveniência e contabilização dos trabalhos encontrados durante a calibração. |
| Recorte temporal | A próxima data de corte ainda seria definida. | Manteve-se 18 de dezembro de 2026 para comparar estratégias no mesmo recorte de publicação, considerando possíveis mudanças de indexação. |
| Trabalhos de controle | O texto indicava três ausências nas exportações. | Corrigiu-se a contagem para quatro e explicitou-se a finalidade da calibração. |
| Extração e completude do relato | O campo T09 descrevia a saída em texto e o título da avaliação era mais amplo que o seu objeto. | Especificaram-se tipos de saída no T09 e adequou-se o título da seção à completude e à transparência do relato. |
| Estratégia de busca | A expressão vigente já continha os dois termos incorporados no refinamento. O protocolo não descrevia sucintamente a elaboração da busca nem o fundamento desse ajuste. | Registraram-se a construção iterativa, o papel dos trabalhos de controle e as evidências complementares da incorporação de `work item*` e `classif*`, como insumos para a Seção 3.2.3. |

Os totais e as decisões da seleção inicial referem-se à execução anterior.

### Registro da revisão da extração de 19 de dezembro de 2026

Na Etapa 7 da auditoria metodológica, após a extração e antes da redação da síntese da dissertação, foram explicitados o papel dos comparadores, a definição de recuperação híbrida, a classificação do escopo dos resultados e a sequência efetivamente realizada na conferência do formulário. As categorias equivalentes foram padronizadas segundo os rótulos do protocolo. Os campos do formulário e os valores extraídos dos trabalhos foram preservados.

### Registro da revisão da completude de 19 de dezembro de 2026

Na Etapa 8 da auditoria metodológica, foi documentada a conferência dos critérios nas quatro publicações da amostra e foram explicitadas as regras de interpretação de QA3 e QA7. Os julgamentos consolidados foram preservados nesta revisão documental.
