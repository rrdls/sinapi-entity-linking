"""Source-bound line addresses; only code reconstructs literal consumer slices."""
from __future__ import annotations
import json
from collections import Counter,defaultdict
from pathlib import Path
from typing import Literal
from pydantic import Field
from .contracts import StrictModel,digest,fingerprint,materialize

REFERENCE_SCHEMA_VERSION='2'
REFERENCE_PROMPT_VERSION='references-7'
REFERENCE_MODELS={'gpt-5.4-nano':'openai/gpt-5.4-nano','gpt-5.4-mini':'openai/gpt-5.4-mini'}
UNIT_ALGORITHM='lines-keepends-1'
REFERENCE_PROMPT_V1='''Você recebe JSON com tipo factual da fonte, table_id e TODAS as unidades textuais.
Unidades são endereços mecânicos de linhas, NÃO produtos. Selecione IDs, nunca recopie texto.
O código reconstruirá os slices originais. Responda somente JSON conforme schema references-1.
Uma descrição nominal específica já especifica objeto, mesmo sem verbo. source_type=spreadsheet_csv
indica linha de quantitativo: a peça/acessório/conexão central é objeto, não mera menção.
Não use códigos/classes SINAPI, gold ou correspondência em catálogo para decidir extração.
Leia todas as unidades. Cada objeto leva target_unit_ids com a passagem COMPLETA e context_unit_ids
com títulos/atributos/relações pertinentes. Frase pode atravessar muitas linhas; selecione todas.
Preserve dimensões, materiais, cor, mínimos, declividades, alternativas, condicionantes e normas.
Não acrescente atributos de outro objeto. Não escolha espessura definitiva entre opções por tráfego.
Objetos independentes podem ser itens separados SOMENTE se a passagem e seus atributos permitem
essa separação sem inferência. Conjuntos funcionais são specified_item: ferragens da porta,
lâmpadas da luminária e materiais/equipamentos constituintes do pavimento não viram itens extras.
Uma oração que prescreve tipos distintos de objeto com sujeito/escopo compartilhado cuja divisão
exigiria redistribuir palavras/atributos é UM bundle needs_review, com inseparable_scope.
Se a mesma linha contém esses objetos, não reutilize a linha como alvo em dois itens prontos.
Não corte uma oração em fragmentos por conveniência dos IDs. Amplie a passagem ou use bundle.
Confinamentos de pavimento efetivamente prescritos podem ser itens/bundles, preservando condições.
Referências a destinos/equipamentos/substâncias não prescrevem automaticamente novos objetos.
Contexto COMUM pertinente acompanha CADA objeto que rege: qualidade/normas de ferragens, por
exemplo, acompanham cada porta, além de suas dimensões e ferragens locais. Não perca oração comum.
Mesmo contexto pode acompanhar vários itens; alvos distintos não devem compartilhar IDs.
Não repita propostas/IDs dentro de um papel. Bundle SEMPRE needs_review e motivo não vazio.
Uncertain_context/ambiguous_reference exigem revisão, nunca ready por simples existência dos IDs.
state=items exige items não vazio e reason=null. no_items só se nenhum objeto foi especificado,
com items=[] e reason justificado. Retorne table_id exatamente como recebido.
'''

REFERENCE_PROMPT_V2='''Você é um assistente técnico especializado em construção civil.

TAREFA
Selecione IDs, nunca recopie texto.
O código reconstruirá os slices originais.

ESCOPO/CONTEXTO
Você recebe JSON com tipo factual da fonte, table_id e TODAS as unidades textuais.
Unidades são endereços mecânicos de linhas, NÃO produtos.

REGRAS
1. Uma descrição nominal específica já especifica objeto, mesmo sem verbo. source_type=spreadsheet_csv
indica linha de quantitativo: a peça/acessório/conexão central é objeto, não mera menção.
2. Não use códigos/classes SINAPI, gold ou correspondência em catálogo para decidir extração.
3. Leia todas as unidades. Cada objeto leva target_unit_ids com a passagem COMPLETA e context_unit_ids
com títulos/atributos/relações pertinentes. Frase pode atravessar muitas linhas; selecione todas.
4. Preserve dimensões, materiais, cor, mínimos, declividades, alternativas, condicionantes e normas.
5. Não acrescente atributos de outro objeto. Não escolha espessura definitiva entre opções por tráfego.
6. Objetos independentes podem ser itens separados SOMENTE se a passagem e seus atributos permitem
essa separação sem inferência. Conjuntos funcionais são specified_item: ferragens da porta,
lâmpadas da luminária e materiais/equipamentos constituintes do pavimento não viram itens extras.
7. Uma oração que prescreve tipos distintos de objeto com sujeito/escopo compartilhado cuja divisão
exigiria redistribuir palavras/atributos é UM bundle needs_review, com inseparable_scope.
Se a mesma linha contém esses objetos, não reutilize a linha como alvo em dois itens prontos.
8. Não corte uma oração em fragmentos por conveniência dos IDs. Amplie a passagem ou use bundle.
9. Confinamentos de pavimento efetivamente prescritos podem ser itens/bundles, preservando condições.
10. Referências a destinos/equipamentos/substâncias não prescrevem automaticamente novos objetos.
11. Contexto COMUM pertinente acompanha CADA objeto que rege: qualidade/normas de ferragens, por
exemplo, acompanham cada porta, além de suas dimensões e ferragens locais. Não perca oração comum.
12. Mesmo contexto pode acompanhar vários itens; alvos distintos não devem compartilhar IDs.
13. Não repita propostas/IDs dentro de um papel. Bundle SEMPRE needs_review e motivo não vazio.
14. Uncertain_context/ambiguous_reference exigem revisão, nunca ready por simples existência dos IDs.

FORMATO DA RESPOSTA
Responda somente JSON conforme schema references-1.
state=items exige items não vazio e reason=null. no_items só se nenhum objeto foi especificado,
com items=[] e reason justificado. Retorne table_id exatamente como recebido.
'''
REFERENCE_PROMPT_V3='''Você é um assistente técnico especializado em construção civil.

TAREFA
Identifique os objetos especificados no texto e selecione os IDs das passagens que os descrevem.
Não reescreva nem copie o texto na resposta. O código usará os IDs para recuperar os trechos originais.
Não use códigos ou classes SINAPI, respostas de referência (gold) ou correspondências em catálogos para decidir a extração.

ENTRADA
Você recebe um JSON com source_type, table_id e units. Leia todas as unidades antes de responder.
Cada unidade contém id e text e corresponde a uma linha do texto. A unidade é um endereço, não um objeto.
Um objeto pode ocupar várias unidades; uma unidade pode mencionar mais de um objeto.
Use somente os IDs recebidos. Preserve o table_id exatamente como recebido.

O QUE EXTRAIR
Uma descrição que apenas nomeia um objeto de forma específica já pode ser suficiente para extraí-lo, mesmo sem verbo.
Quando source_type=spreadsheet_csv, o texto vem de uma linha de quantitativo: o objeto central
descrito nessa linha conta como objeto especificado, inclusive quando é uma peça, acessório ou conexão.
Uma simples referência a outro objeto, destino, equipamento ou substância não basta para criar outro item.
Para extrair também algo citado junto de outro objeto, o texto precisa descrevê-lo como um item;
essa descrição pode apenas nomeá-lo de forma específica, sem verbo.

ALVO E CONTEXTO
Para cada item, use target_unit_ids para a passagem completa que especifica o objeto.
Inclua todas as linhas necessárias, mesmo quando uma frase atravessa várias unidades.
Use context_unit_ids para títulos, características e relações que se aplicam ao item e completam essa passagem.
Não corte uma frase em fragmentos para separar itens pelos IDs. Amplie a passagem ou use bundle,
conforme a regra de separação abaixo.

Preserve todas as características e suas relações com os objetos: dimensões, materiais, cor, valores mínimos,
declividades, normas, alternativas e condições. Não atribua a um objeto características de outro.
Se o texto apresenta opções ou condições, preserve-as sem escolher uma opção nem apresentar
uma característica condicionada como se valesse em todos os casos.
Inclua em cada item as informações comuns que se aplicam a ele, além das características descritas junto dele.
O mesmo contexto pode acompanhar vários itens. Alvos de itens distintos não devem compartilhar IDs.

COMO SEPARAR OS ITENS
Use kind=specified_item para um objeto ou um conjunto de partes que funcionam juntas.
As partes, materiais e equipamentos de um conjunto não viram itens adicionais só por serem citados como partes dele.
Separe objetos independentes somente quando o texto permite saber o que descreve cada um,
sem completar ou atribuir palavras ou características por conta própria.
Se uma mesma frase descreve tipos diferentes de objeto com palavras ou condições em comum, e separá-los
exigiria decidir por conta própria quais palavras ou características cabem a cada um, mantenha a passagem
em um único kind=bundle, com status=needs_review e review_reasons contendo inseparable_scope.
Se esses objetos estão na mesma linha, não use essa linha como alvo de dois itens prontos.
As informações comuns acompanham cada item ao qual se aplicam; isso não permite dividir
uma frase que não pode ser separada pelas regras acima.
Não repita propostas nem IDs dentro da mesma lista de alvo ou de contexto.

REVISÃO E AUSÊNCIA DE ITENS
Todo bundle exige status=needs_review e motivo de revisão não vazio.
Use uncertain_context quando não estiver claro quais informações se aplicam ao item e ambiguous_reference
quando a referência ao objeto for ambígua. Esses motivos exigem needs_review; IDs válidos não resolvem a dúvida.
O campo review_reasons aceita somente inseparable_scope, uncertain_context, ambiguous_reference e repeated_quote.
Use status=ready somente quando o item não precisar de revisão; nesse caso, review_reasons=[].
Use state=no_items somente quando nenhum objeto tiver sido especificado. Não use ausência de itens
para representar erro de execução ou uma dúvida sobre um objeto especificado.
Erros de execução são tratados pelo código; error não é um valor permitido para state nesta resposta.

FORMATO DA RESPOSTA
Responda somente com um objeto JSON no formato abaixo, sem campos adicionais.
Inclua todos estes campos:
- table_id: o valor recebido na entrada.
- state: items ou no_items.
- reason: null quando state=items; mere_mentions ou no_specified_object quando state=no_items.
- items: lista não vazia quando state=items; [] quando state=no_items.
Use mere_mentions se houver apenas menções, sem objeto especificado; use no_specified_object nos demais casos sem objeto especificado.
Cada elemento de items contém todos estes campos:
- kind: specified_item ou bundle.
- status: ready ou needs_review.
- review_reasons: lista de motivos permitidos; não vazia quando status=needs_review.
- target_unit_ids: lista não vazia de IDs recebidos.
- context_unit_ids: lista de IDs recebidos; [] quando não houver outras informações a acrescentar ao alvo.
'''
REFERENCE_PROMPT_V4='''Você é um assistente técnico especializado em construção civil.

TAREFA
Identifique os objetos especificados no texto e selecione os IDs das passagens que os descrevem.
Não reescreva nem copie o texto na resposta. O código usará os IDs para recuperar os trechos originais.
Não use códigos ou classes SINAPI, respostas de referência (gold) ou correspondências em catálogos para decidir a extração.

ENTRADA
Você recebe um JSON com source_type, table_id e units. Leia todas as unidades antes de responder.
Cada unidade contém id e text e corresponde a uma linha do texto. A unidade é um endereço, não um objeto.
Um objeto pode ocupar várias unidades; uma unidade pode mencionar mais de um objeto.
Use somente os IDs recebidos. Preserve o table_id exatamente como recebido.

O QUE EXTRAIR
Uma descrição que apenas nomeia um objeto de forma específica já pode ser suficiente para extraí-lo, mesmo sem verbo.
Quando source_type=spreadsheet_csv, o texto vem de uma linha de quantitativo: o objeto central
descrito nessa linha conta como objeto especificado, inclusive quando é uma peça, acessório ou conexão.
Uma simples referência a outro objeto, destino, equipamento ou substância não basta para criar outro item.
Para extrair também algo citado junto de outro objeto, o texto precisa descrevê-lo como um item;
essa descrição pode apenas nomeá-lo de forma específica, sem verbo.

ALVO E CONTEXTO
Para cada item, use target_unit_ids para a passagem completa que especifica o objeto.
Inclua todas as linhas necessárias, mesmo quando uma frase atravessa várias unidades.
Use context_unit_ids somente para unidades necessárias para identificar ou caracterizar o objeto,
ou para vincular a ele características, condições e relações técnicas que não estão completas no alvo.
Não inclua responsabilidades administrativas, logística ou instruções gerais quando não acrescentarem
informação técnica sobre o objeto. Preserve instruções de execução e aplicação quando definirem
características, condições ou relações técnicas do item.
Se uma unidade reúne informação necessária e dispensável, selecione a unidade inteira, sem cortar
ou reescrever seu conteúdo literal. Use context_unit_ids=[] quando o alvo já contiver toda a informação necessária.
Não corte uma frase em fragmentos para separar itens pelos IDs. Amplie a passagem ou use bundle,
conforme a regra de separação abaixo.

Preserve todas as características e suas relações com os objetos: dimensões, materiais, cor, valores mínimos,
declividades, normas, alternativas e condições. Não atribua a um objeto características de outro.
Se o texto apresenta opções ou condições, preserve-as sem escolher uma opção nem apresentar
uma característica condicionada como se valesse em todos os casos.
Inclua em cada item as características, condições, normas e relações técnicas comuns que se aplicam a ele,
além das características descritas junto dele. Não descarte informação técnica por ser geral ou compartilhada.
O mesmo contexto pode acompanhar vários itens. Alvos de itens distintos não devem compartilhar IDs.

COMO SEPARAR OS ITENS
Use kind=specified_item para um objeto ou um conjunto de partes que funcionam juntas.
As partes, materiais e equipamentos de um conjunto não viram itens adicionais só por serem citados como partes dele.
Separe objetos independentes somente quando o texto permite saber o que descreve cada um,
sem completar ou atribuir palavras ou características por conta própria.
Se uma mesma frase descreve tipos diferentes de objeto com palavras ou condições em comum, e separá-los
exigiria decidir por conta própria quais palavras ou características cabem a cada um, mantenha a passagem
em um único kind=bundle, com status=needs_review e review_reasons contendo inseparable_scope.
Se esses objetos estão na mesma linha, não use essa linha como alvo de dois itens prontos.
As informações comuns acompanham cada item ao qual se aplicam; isso não permite dividir
uma frase que não pode ser separada pelas regras acima.
Não repita propostas nem IDs dentro da mesma lista de alvo ou de contexto.

REVISÃO E AUSÊNCIA DE ITENS
Todo bundle exige status=needs_review e motivo de revisão não vazio.
Use uncertain_context quando não estiver claro quais informações se aplicam ao item e ambiguous_reference
quando a referência ao objeto for ambígua. Esses motivos exigem needs_review; IDs válidos não resolvem a dúvida.
O campo review_reasons aceita somente inseparable_scope, uncertain_context, ambiguous_reference e repeated_quote.
Use status=ready somente quando o item não precisar de revisão; nesse caso, review_reasons=[].
Use state=no_items somente quando nenhum objeto tiver sido especificado. Não use ausência de itens
para representar erro de execução ou uma dúvida sobre um objeto especificado.
Erros de execução são tratados pelo código; error não é um valor permitido para state nesta resposta.

FORMATO DA RESPOSTA
Responda somente com um objeto JSON no formato abaixo, sem campos adicionais.
Inclua todos estes campos:
- table_id: o valor recebido na entrada.
- state: items ou no_items.
- reason: null quando state=items; mere_mentions ou no_specified_object quando state=no_items.
- items: lista não vazia quando state=items; [] quando state=no_items.
Use mere_mentions se houver apenas menções, sem objeto especificado; use no_specified_object nos demais casos sem objeto especificado.
Cada elemento de items contém todos estes campos:
- kind: specified_item ou bundle.
- status: ready ou needs_review.
- review_reasons: lista de motivos permitidos; não vazia quando status=needs_review.
- target_unit_ids: lista não vazia de IDs recebidos.
- context_unit_ids: lista de IDs recebidos; [] quando não houver outras informações a acrescentar ao alvo.
'''
REFERENCE_PROMPT_V5='''Você é um assistente técnico especializado em construção civil.

TAREFA E ENTRADA
Identifique os objetos especificados no texto. Responda com IDs, sem copiar ou reescrever passagens.
O código recuperará o texto literal das unidades selecionadas.
Você recebe JSON com source_type, table_id e units. Leia todas as unidades.
Cada unidade tem id e text e corresponde a uma linha, não a um objeto.
Use somente os IDs recebidos e devolva table_id sem alteração.
Não use códigos/classes SINAPI, gold ou correspondências em catálogos para decidir a extração.

O QUE EXTRAIR
Uma descrição nominal específica pode especificar um objeto sem verbo.
Em source_type=spreadsheet_csv, extraia o objeto central descrito na linha de quantitativo.
Uma simples menção não cria outro item: algo citado junto de um objeto precisa ter descrição própria.
Um objeto ou conjunto funcional é kind=specified_item. Seus constituintes não viram itens extras
apenas por serem necessários ou citados como partes dele.

ALVO E CONTEXTO
Use target_unit_ids para a passagem completa que especifica cada objeto.
Preserve todas as linhas de cada frase selecionada, mesmo quando ela atravessa várias unidades.
Use context_unit_ids para informação fora do alvo necessária à identificação, às características
ou às condições e relações técnicas do item. Use [] quando o alvo já contiver essa informação.
Avalie o conteúdo, não o assunto do parágrafo: uma responsabilidade administrativa pode incluir
uma condição técnica obrigatória. Preserve essa condição, mesmo junto de conteúdo dispensável.
Se informação necessária e dispensável ocuparem a mesma unidade, mantenha a unidade inteira.
Não amplie a seleção para outras frases só porque estão no mesmo parágrafo ou sob o mesmo título.
Exclua instruções genéricas de cumprimento, responsabilidade ou organização quando não definirem
características, condições ou relações técnicas do objeto. A presença de um verbo de obrigação,
sozinha, não torna uma instrução informação necessária à descrição.
Preserve execução e aplicação quando definirem informação técnica do item, mesmo compartilhada.
Mantenha dimensões, materiais, cor, mínimos, declividades, normas, alternativas e condições,
sem escolher opções nem atribuir a um objeto características de outro.
Inclua em cada item a informação técnica comum que o rege; não a descarte por ser geral.
O mesmo contexto pode acompanhar vários itens. Não repita IDs dentro de uma lista nem propostas.

COMO SEPARAR OS ITENS
Separe descrições autônomas quando os objetos e suas características já estiverem vinculados
no texto, inclusive em parágrafos sucessivos com o mesmo título ou tipo de objeto.
Título comum e contexto compartilhado não tornam esses alvos inseparáveis: mantenha-os distintos
e inclua em cada item somente o contexto que se aplica a ele.
Alvos de itens distintos não devem compartilhar IDs. Não corte frases para conseguir separá-los.
Use kind=bundle somente quando tipos distintos de objeto compartilham uma passagem cuja divisão
exigiria redistribuir palavras ou características por inferência, ou reutilizar uma linha como alvo.
Nesse caso, mantenha a passagem inteira, status=needs_review e inseparable_scope em review_reasons.
Não use bundle apenas por haver vários objetos, variantes ou um título comum.

REVISÃO E AUSÊNCIA DE ITENS
Todo bundle exige needs_review e motivo não vazio. Use uncertain_context quando não estiver claro
quais informações regem o item e ambiguous_reference quando a referência ao objeto for ambígua.
Essas dúvidas exigem needs_review; IDs válidos não as resolvem.
review_reasons aceita somente inseparable_scope, uncertain_context, ambiguous_reference e repeated_quote.
Use ready somente sem necessidade de revisão, com review_reasons=[].
Use no_items somente quando nenhum objeto estiver especificado, nunca para erro ou dúvida sobre um objeto.
Erros de execução são tratados pelo código; error não é um valor de state nesta resposta.

FORMATO DA RESPOSTA
Responda somente com um objeto JSON, sem campos adicionais, contendo todos estes campos:
- table_id: o valor recebido.
- state: items ou no_items.
- reason: null se state=items; mere_mentions ou no_specified_object se state=no_items.
- items: lista não vazia se state=items; [] se state=no_items.
Use mere_mentions se houver apenas menções, sem objeto especificado; no_specified_object nos demais casos sem objeto.
Cada elemento de items contém todos estes campos:
- kind: specified_item ou bundle.
- status: ready ou needs_review.
- review_reasons: lista dos motivos permitidos; não vazia se status=needs_review.
- target_unit_ids: lista não vazia de IDs recebidos.
- context_unit_ids: lista de IDs recebidos; [] se não houver contexto necessário fora do alvo.
'''

REFERENCE_PROMPT_V6='''Você é um assistente técnico especializado em construção civil.

TAREFA E ENTRADA
Identifique os objetos especificados no texto. Responda com IDs, sem copiar ou reescrever passagens.
O código recuperará o texto literal das unidades selecionadas.
Você recebe JSON com source_type, table_id e units. Leia todas as unidades.
Cada unidade tem id e text e corresponde a uma linha, não a um objeto.
Use somente os IDs recebidos e devolva table_id sem alteração.
Não use códigos/classes SINAPI, gold ou correspondências em catálogos para decidir a extração.

O QUE EXTRAIR
Uma descrição nominal específica pode especificar um objeto sem verbo.
Em source_type=spreadsheet_csv, extraia o objeto central descrito na linha de quantitativo.
Uma simples menção não cria outro item: algo citado junto de um objeto precisa ter descrição própria.
Um objeto ou conjunto funcional é kind=specified_item. Seus constituintes não viram itens extras
apenas por serem necessários ou citados como partes dele.

SELEÇÃO DO ALVO E DO CONTEXTO
Aplique o mesmo critério de informação necessária ao alvo e ao contexto: o trecho identifica,
compõe ou caracteriza o objeto, ou estabelece uma condição ou relação técnica de sua execução,
aplicação ou desempenho. Preserve também normas e referências técnicas que regem o item,
mesmo quando seu conteúdo não está transcrito.
Use target_unit_ids para a descrição do objeto e context_unit_ids para informação necessária
que a completa fora do alvo. Use [] quando o alvo já contiver essa informação.
Descrição completa não significa parágrafo ou seção completos. Selecione as frases que trazem
informação necessária e todas as linhas que as completam; não inclua frases vizinhas apenas
por tratarem do mesmo objeto. Os IDs selecionados podem formar blocos não contíguos.
Uma obrigação administrativa pode conter condição técnica: preserve o que ela estabelece
sobre o objeto, sem excluir pela responsabilidade atribuída ou pelo assunto do parágrafo.
Se informação necessária e dispensável ocuparem a mesma unidade, mantenha a unidade inteira.
Isso não justifica ampliar a seleção para conteúdo dispensável em outras unidades.
Exclua, tanto do alvo quanto do contexto, procedimentos de gestão, conferência ou registro
que não estabeleçam informação técnica sobre o objeto. Citar o objeto ou exigir uma ação
não basta. Remeter genericamente a orientações ou pedir que algo seja verificado não informa,
por si só, qual requisito técnico rege o item. Preserve a condição expressa quando houver.
Preserve dimensões, materiais, cor, mínimos, declividades, normas, alternativas e condições,
sem escolher opções nem atribuir a um objeto características de outro.
Inclua em cada item a informação técnica comum que o rege; não a descarte por ser geral.
Título comum, proximidade e sequência de linhas não tornam todo o bloco necessário.
O mesmo contexto pode acompanhar vários itens. Não repita IDs dentro de uma lista nem propostas.

COMO SEPARAR OS ITENS
Separe descrições autônomas quando os objetos e suas características já estiverem vinculados
no texto, inclusive em parágrafos sucessivos com o mesmo título ou tipo de objeto.
Título comum e contexto compartilhado não tornam esses alvos inseparáveis: mantenha-os distintos
e inclua em cada item somente o contexto que se aplica a ele.
Alvos de itens distintos não devem compartilhar IDs. Não corte frases para conseguir separá-los.
Use kind=bundle somente quando tipos distintos de objeto compartilham uma passagem cuja divisão
exigiria redistribuir palavras ou características por inferência, ou reutilizar uma linha como alvo.
Nesse caso, mantenha a passagem inteira, status=needs_review e inseparable_scope em review_reasons.
Não use bundle apenas por haver vários objetos, variantes ou um título comum.

REVISÃO E AUSÊNCIA DE ITENS
Todo bundle exige needs_review e motivo não vazio. Use uncertain_context quando não estiver claro
quais informações regem o item e ambiguous_reference quando a referência ao objeto for ambígua.
Essas dúvidas exigem needs_review; IDs válidos não as resolvem.
review_reasons aceita somente inseparable_scope, uncertain_context, ambiguous_reference e repeated_quote.
Use ready somente sem necessidade de revisão, com review_reasons=[].
Use no_items somente quando nenhum objeto estiver especificado, nunca para erro ou dúvida sobre um objeto.
Erros de execução são tratados pelo código; error não é um valor de state nesta resposta.

FORMATO DA RESPOSTA
Responda somente com um objeto JSON, sem campos adicionais, contendo todos estes campos:
- table_id: o valor recebido.
- state: items ou no_items.
- reason: null se state=items; mere_mentions ou no_specified_object se state=no_items.
- items: lista não vazia se state=items; [] se state=no_items.
Use mere_mentions se houver apenas menções, sem objeto especificado; no_specified_object nos demais casos sem objeto.
Cada elemento de items contém todos estes campos:
- kind: specified_item ou bundle.
- status: ready ou needs_review.
- review_reasons: lista dos motivos permitidos; não vazia se status=needs_review.
- target_unit_ids: lista não vazia de IDs recebidos.
- context_unit_ids: lista de IDs recebidos; [] se não houver contexto necessário fora do alvo.
'''

REFERENCE_PROMPT_V7='''Identifique os objetos especificados no texto de construção civil. Leia todas as unidades recebidas. Cada unidade é uma linha, não um objeto. Selecione somente IDs existentes, sem copiar, reescrever ou completar as passagens. O código recuperará os trechos literais.

Extraia descrições específicas, mesmo sem verbo. Em linhas de quantitativos, extraia o objeto central descrito. Simples menções a outros objetos não criam itens. Mantenha conjuntos funcionais com suas partes, sem transformar cada constituinte em outro item.

Para cada item, target_unit_ids contém a descrição do objeto. context_unit_ids contém somente informação externa ao alvo necessária para identificá-lo ou preservar suas características, condições e relações técnicas; use [] quando dispensável. Preserve materiais, dimensões, referências, normas, alternativas e condições, sem escolher opções nem transferir características entre objetos. Informações técnicas comuns acompanham cada item que regem.

Selecione todas as linhas necessárias para completar as frases técnicas. Não preencha automaticamente intervalos entre passagens. Exclua instruções genéricas e procedimentos administrativos separáveis que não acrescentem informação técnica ao objeto, tanto do alvo quanto do contexto. Se uma linha mistura informação necessária e dispensável, mantenha-a inteira.

Separe descrições autônomas, mesmo sob título comum. Se separar exigir inventar vínculos, redistribuir palavras ou reutilizar a mesma linha como alvo, mantenha a passagem conjunta completa em um único item. Não repita itens nem IDs dentro de uma lista; alvos distintos não compartilham IDs. O mesmo contexto pode acompanhar vários itens.

Não use SINAPI, gold ou catálogos para decidir a extração.

Em rationale, explique em uma frase curta a evidência textual que sustenta o recorte; use null quando não houver justificativa adicional. Esse campo serve apenas à auditoria.

Retorne apenas {"items":[{"target_unit_ids":["ID"],"context_unit_ids":[],"rationale":null}]}, com um elemento por item. Sem objetos especificados, retorne {"items":[]}.
'''

REFERENCE_PROMPTS={'references-1':REFERENCE_PROMPT_V1,'references-2':REFERENCE_PROMPT_V2,'references-3':REFERENCE_PROMPT_V3,'references-4':REFERENCE_PROMPT_V4,'references-5':REFERENCE_PROMPT_V5,'references-6':REFERENCE_PROMPT_V6,'references-7':REFERENCE_PROMPT_V7}
REFERENCE_PROMPT=REFERENCE_PROMPTS[REFERENCE_PROMPT_VERSION]


def get_reference_prompt(version):
    if not isinstance(version,str) or version not in REFERENCE_PROMPTS:raise ValueError('unknown_reference_prompt_version')
    return REFERENCE_PROMPTS[version]


class ReferenceProposal(StrictModel):
    kind: Literal['specified_item','bundle']
    status: Literal['ready','needs_review']
    review_reasons: list[Literal['inseparable_scope','uncertain_context','ambiguous_reference','repeated_quote']]
    target_unit_ids: list[str] = Field(min_length=1)
    context_unit_ids: list[str]


class ReferenceResponse(StrictModel):
    table_id: str
    state: Literal['items','no_items']
    reason: Literal['mere_mentions','no_specified_object'] | None
    items: list[ReferenceProposal]


class MinimalReferenceProposal(StrictModel):
    target_unit_ids: list[str] = Field(min_length=1)
    context_unit_ids: list[str]
    rationale: str | None = Field(description='Justificativa curta')


class MinimalReferenceResponse(StrictModel):
    items: list[MinimalReferenceProposal]


def response_model(prompt_version):
    get_reference_prompt(prompt_version)
    return MinimalReferenceResponse if prompt_version=='references-7' else ReferenceResponse


def schema_version(prompt_version):
    get_reference_prompt(prompt_version)
    return '3' if prompt_version=='references-7' else '2'


def build_table(source: dict) -> dict:
    text=source['text'];units=[];start=0
    for n,part in enumerate(text.splitlines(keepends=True),1):
        end=start+len(part)
        units.append(dict(id=f'u{n:06}',start=start,end=end,text=part,text_sha256=digest(part)));start=end
    if start!=len(text) or ''.join(u['text'] for u in units)!=text: raise ValueError('unit_partition_mismatch')
    identity=dict(dataset_id=source['dataset_id'],chunk_id=source['chunk_id'],text_sha256=digest(text),unit_algorithm=UNIT_ALGORITHM,
                  units=[{k:u[k] for k in ['id','start','end','text_sha256']} for u in units])
    return dict(unit_algorithm=UNIT_ALGORITHM,table_id=fingerprint(identity),text_sha256=digest(text),units=units)


# Preserve no-argument schema2 callers, including the frozen references-1 harness.
def reference_schema(prompt_version='references-6'):
    schema=response_model(prompt_version).model_json_schema()
    def visit(node):
        if isinstance(node,dict):
            if 'properties' in node:node['required']=list(node['properties']);node['additionalProperties']=False
            node.pop('default',None)
            for value in node.values():visit(value)
        elif isinstance(node,list):
            for value in node:visit(value)
    visit(schema);return schema


def reference_request_body(source,effort,prices,max_tokens=4096,*,prompt_version=REFERENCE_PROMPT_VERSION,model_id='openai/gpt-5.4-nano'):
    prompt=get_reference_prompt(prompt_version)
    if model_id not in REFERENCE_MODELS.values():raise ValueError('unsupported_reference_model')
    if effort not in {'low','medium','high'} or not 1<=max_tokens<=4096:raise ValueError('invalid_reference_configuration')
    table=build_table(source)
    user=dict(source_type=source.get('metadata',{}).get('source_type'),table_id=table['table_id'],units=[{k:u[k] for k in ['id','text']} for u in table['units']])
    return dict(model=model_id,messages=[dict(role='system',content=prompt),dict(role='user',content=json.dumps(user,ensure_ascii=False))],reasoning={'effort':effort},max_tokens=max_tokens,stream=False,
                provider=dict(require_parameters=True,max_price={k:float(prices[k])*1e6 for k in ['prompt','completion']}),
                response_format=dict(type='json_schema',json_schema=dict(name='reference_extraction',strict=True,schema=reference_schema(prompt_version))))


def _derive(*,source,response,run_id,config_fingerprint,model_id,effort,usage=None,elapsed_seconds=None,
            raw_response_ref=None,raw_response_sha256=None,payload_ref=None,payload_sha256=None,errors=None,prompt_version=REFERENCE_PROMPT_VERSION):
    get_reference_prompt(prompt_version)
    source=dict(source);source['text_sha256']=digest(source['text']);table=build_table(source);by_id={u['id']:u for u in table['units']}
    minimal=prompt_version=='references-7'
    failures=list(errors or []);parsed=response_model(prompt_version).model_validate(response) if response is not None else None
    if minimal and failures and parsed is not None:raise ValueError('error_with_reference_response')
    if parsed is None and not failures:raise ValueError('missing_reference_response')
    if parsed is not None and not minimal:
        if parsed.table_id!=table['table_id']:raise ValueError('wrong_table_id')
        if parsed.state=='no_items' and (parsed.items or not parsed.reason):raise ValueError('invalid_no_items')
        if parsed.state=='items' and (not parsed.items or parsed.reason is not None):raise ValueError('invalid_items')
    proposals=parsed.items if parsed else [];normalized=[]
    for index,p in enumerate(proposals):
        if not minimal and p.kind=='bundle' and p.status!='needs_review':raise ValueError('bundle_requires_review')
        if not minimal and p.status=='needs_review' and not p.review_reasons:raise ValueError('review_requires_reason')
        roles={}
        for role,values in [('target',p.target_unit_ids),('context',p.context_unit_ids)]:
            if len(values)!=len(set(values)):raise ValueError('duplicate_unit_in_role')
            if any(value not in by_id for value in values):raise ValueError('unknown_unit_id')
            roles[role]=sorted(values,key=lambda value:by_id[value]['start'])
        selection_id=fingerprint(dict(table_id=table['table_id'],targets=roles['target'],contexts=roles['context']))
        normalized.append(dict(proposal=p,proposal_index=index,roles=roles,selection_id=selection_id,flags=set()))
    counts=Counter(n['selection_id'] for n in normalized)
    for n in normalized:
        if counts[n['selection_id']]>1:
            if minimal:raise ValueError('duplicate_selection')
            n['flags'].add('duplicate_selection')
    for ix,left in enumerate(normalized):
        for right in normalized[ix+1:]:
            if (minimal or left['proposal'].status==right['proposal'].status=='ready') and set(left['roles']['target'])&set(right['roles']['target']):
                if minimal:raise ValueError('overlapping_target')
                left['flags'].add('overlapping_target');right['flags'].add('overlapping_target')
    ordinals=defaultdict(int);items=[]
    for n in normalized:
        p=n['proposal'];sid=n['selection_id'];ordinals[sid]+=1;spans={}
        for role in ['target','context']:
            spans[role]=[dict(start=by_id[uid]['start'],end=by_id[uid]['end'],text=by_id[uid]['text'],role=role,unit_id=uid,table_id=table['table_id'],origin='code_slice') for uid in n['roles'][role]]
        text,mapping=materialize(source['text'],spans['target']+spans['context'])
        if minimal:
            items.append(dict(item_id=fingerprint([sid,ordinals[sid]]),selection_id=sid,occurrence_ordinal=ordinals[sid],proposal_index=n['proposal_index'],
                rationale=p.rationale,proposed_references=p.model_dump(),target_unit_ids=n['roles']['target'],context_unit_ids=n['roles']['context'],
                target_spans=spans['target'],context_spans=spans['context'],consumer_text=text,consumer_text_sha256=digest(text),materialization_map=mapping))
        else:
            items.append(dict(item_id=fingerprint([sid,ordinals[sid]]),selection_id=sid,occurrence_ordinal=ordinals[sid],proposal_index=n['proposal_index'],kind=p.kind,
                status='needs_review' if n['flags'] or p.review_reasons else p.status,status_derivation='declared_review_reasons' if p.review_reasons else ('structural_flags' if n['flags'] else 'model_status'),review_reasons=p.review_reasons,structural_flags=sorted(n['flags']),proposed_references=p.model_dump(),
                target_unit_ids=n['roles']['target'],context_unit_ids=n['roles']['context'],target_spans=spans['target'],context_spans=spans['context'],consumer_text=text,consumer_text_sha256=digest(text),materialization_map=mapping))
    items.sort(key=lambda i:(i['target_spans'][0]['start'],i['selection_id'],i['occurrence_ordinal']))
    state=('error' if failures else ('items' if items else 'no_items')) if minimal else ('error' if failures else ('needs_review' if any(i['status']!='ready' for i in items) else parsed.state))
    return dict(schema_version=schema_version(prompt_version),prompt_version=prompt_version,run_id=run_id,config_fingerprint=config_fingerprint,source=source,unit_table=table,
        response=parsed.model_dump() if parsed else None,response_sha256=fingerprint(parsed.model_dump()) if parsed else None,payload_ref=payload_ref,payload_sha256=payload_sha256,
        extraction=dict(model_id=model_id,effort=effort,state=state,reason=parsed.reason if parsed and not minimal else None,errors=failures,usage=usage,elapsed_seconds=elapsed_seconds,raw_response_ref=raw_response_ref,raw_response_sha256=raw_response_sha256),items=items)


def _load_external(path,expected):
    try:
        raw=Path(path).read_bytes()
        if digest(raw)!=expected:raise ValueError('external_reference_hash_mismatch')
        return json.loads(raw)
    except (OSError,ValueError,TypeError):raise ValueError('external_reference_integrity_error') from None


def _verify_external(a):
    if bool(a.get('payload_ref'))!=bool(a.get('payload_sha256')):raise ValueError('incomplete_payload_reference')
    if a.get('payload_ref'):
        body=_load_external(a['payload_ref'],a['payload_sha256']);messages=body['messages'];user=json.loads(messages[-1]['content']);table=a['unit_table']
        expected=dict(source_type=a['source'].get('metadata',{}).get('source_type'),table_id=table['table_id'],units=[{k:u[k] for k in ['id','text']} for u in table['units']])
        if user!=expected or messages[0]!=dict(role='system',content=get_reference_prompt(a['prompt_version'])) or messages[-1]['role']!='user':raise ValueError('payload_source_or_prompt_mismatch')
        if body['model']!=a['extraction']['model_id'] or body['reasoning']!={'effort':a['extraction']['effort']}:raise ValueError('payload_model_mismatch')
        if body['response_format']['json_schema']['schema']!=reference_schema(a['prompt_version']):raise ValueError('payload_schema_mismatch')
    e=a['extraction']
    if bool(e['raw_response_ref'])!=bool(e['raw_response_sha256']):raise ValueError('incomplete_response_reference')
    if e['raw_response_ref']:
        raw=_load_external(e['raw_response_ref'],e['raw_response_sha256'])
        if a['response'] is not None:
            decoded=json.loads(json.loads(raw['body'])['choices'][0]['message']['content'])
            if decoded!=a['response']:raise ValueError('raw_proposal_mismatch')


def build_reference_artifact(**kwargs):
    a=_derive(**kwargs);_verify_external(a);return a


def validate_reference_artifact(a):
    if a.get('prompt_version') not in REFERENCE_PROMPTS or a.get('schema_version')!=schema_version(a['prompt_version']):raise ValueError('incompatible_reference_version')
    e=a['extraction']
    rebuilt=_derive(source=a['source'],response=a['response'],run_id=a['run_id'],config_fingerprint=a['config_fingerprint'],model_id=e['model_id'],effort=e['effort'],usage=e['usage'],elapsed_seconds=e['elapsed_seconds'],raw_response_ref=e['raw_response_ref'],raw_response_sha256=e['raw_response_sha256'],payload_ref=a['payload_ref'],payload_sha256=a['payload_sha256'],errors=e['errors'],prompt_version=a['prompt_version'])
    if rebuilt!=a:raise ValueError('reference_artifact_invariant_mismatch')
    _verify_external(a);return a
