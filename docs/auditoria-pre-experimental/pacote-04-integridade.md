# Pacote 4 — Integridade e validação pré-experimental

Nenhuma inferência foi executada. A validação estática utilizou o acervo e as configurações da publicação definitiva, o GraphDB local, a coleção Qdrant local e os metadados do Ollama. A validação integrada utilizou respostas e serviços sintéticos. O lote controlado e a campanha completa aguardam autorização expressa. A matriz que acompanha este relatório identifica as verificações pendentes.

## Configuração conferida

A pré-checagem confrontou as entradas, a proveniência documental, as referências originais, as referências A02 e o inventário dos 862 serviços de 30 obras. Foram gerados 80 manifestos de condição, com 862 entradas em cada um. A previsão é de 68.960 resultados individuais, distribuídos pelos quatro modelos, quatro métodos e cinco limites (k) de 5, 10, 15, 20 e 25.

O digest do grafo consultável coincidiu com o da campanha definitiva. O snapshot contém 271.522 declarações N-Quads. A coleção definitiva `costlink-corrigido-pt` contém 9.864 pontos. Seus 5.535 códigos elegíveis coincidiram com os do grafo no recorte das onze classes. A pré-checagem arquivou o snapshot nativo do Qdrant e um inventário completo dos pontos, incluindo vetores e metadados. Uma segunda leitura verificou o digest do inventário. As versões observadas foram GraphDB 10.8.14, Qdrant 1.18.2 e Ollama 0.23.3. O digest instalado do codificador coincidiu com o da indexação. O Ollama estava sem o codificador carregado na consulta de metadados. A janela efetiva do processo ativo deverá ser conferida no lote autorizado. O registro guarda a janela de 4.096 tokens observada na avaliação anterior.

A configuração distingue as seguintes mudanças:

| Item | Configuração deste pacote |
|---|---|
| Acervo, referências, modelos, parâmetros e recuperação | Identidades e valores da avaliação definitiva, conferidos no manifesto. |
| Grafo e coleção | Reutilização dos mesmos artefatos metodológicos, com cópias verificáveis e sem reconstrução da coleção. |
| Prompts e esquemas | Campos diagnósticos do Pacote 1. As regras programáticas aceitam a mesma decisão funcional quando recebem a mesma resposta. A solicitação de diagnóstico pode mudar a resposta e o consumo de geração. |
| Rastros e consultas | Registros introduzidos pelos Pacotes 1, 2 e 3, associados à condição pela nova identidade e pelos identificadores de etapas, chamadas, consultas e tentativas. |
| Persistência e retomada | Dossiê próprio da campanha. Recuperação de resposta já arquivada somente para a mesma chamada lógica e com o mesmo corpo. |
| Apuração | Entrada exclusiva de resultados da campanha identificada e referências congeladas. As métricas históricas servem apenas de comparação posterior. |

O plano estático inclui os hashes do código, dos scripts, dos insumos, dos prompts e dos esquemas versionados, além das versões instaladas das bibliotecas principais. Os artefatos lado a lado com a configuração incluem os manifestos, o catálogo elegível, a proveniência, o registro do grafo e o inventário do índice. A validação confirma o conteúdo observado no momento da pré-checagem. A coleção e o repositório ficam sujeitos às permissões da infraestrutura durante uma execução.

## Persistência e integridade

A validação de cada resultado novo exige o rastro, o diário de recuperação, os conteúdos referenciados e os recibos associados às chamadas. As requisições e as respostas são conferidas pelos hashes dos bytes. Um resultado cuja decisão final foi dispensada por ausência de candidatos exige o registro explícito do motivo. Uma abstenção regular é um resultado válido. Campos eventualmente omitidos pelo provedor ficam identificáveis pela leitura do recibo e do corpo original.

As baselines persistem cada condição antes de passar ao limite seguinte. O CostLink-KG preserva os recibos progressivamente. As cinco condições de um serviço e modelo compartilham os resultados intermediários e são publicadas ao terminar o processamento conjunto. Na retomada, as respostas completas podem ser recuperadas quando a associação à mesma chamada lógica, ao mesmo corpo e à mesma campanha é inequívoca. A falha após a reserva e antes da gravação do recibo mantém o desfecho financeiro incerto e interrompe o envio. Os testes cobriram persistência interrompida antes do resultado e reutilização com o SDK simulado, quebra de hash, exclusão de artefato e transferência para outra pasta. A interrupção concorrente dos quatro processos ainda precisa de ensaio integrado.

A execução usa bloqueio sobre o diretório da campanha. Cada modelo mantém seus próprios registros. O orçamento é compartilhado pelos processos, considera as reservas e é limitado pelo menor valor entre o teto aprovado e a disponibilidade de saldo. A margem mínima de armazenamento também deve ser informada. O executor confere essa margem antes dos envios. Em caso de parada, preservar o diretório, consultar `estado.json`, os recibos e as reservas e retomar com o mesmo caminho e a mesma configuração. Quando o motivo for integridade, resolver o vínculo ou a tentativa pendente antes de autorizar novos envios.

A cópia de segurança deve preservar a estrutura relativa do diretório. Fazer a primeira cópia após a pré-checagem e repetir em checkpoints com a execução pausada. Conferir os hashes de resultados, rastros, diários e objetos. Os arquivos ainda abertos ou incompletos precisam ser tratados como pendências. Usar um destino distinto da unidade de trabalho e manter o histórico de cópias.

## Investigações verificadas

| Investigação | Evidência simulada | Alcance |
|---|---|---|
| Caminho de uma composição, perda de rota e perda depois da recuperação | Consulta e ocorrência no diário, identificação da ramificação, registro de seleção e classificação de rotas pelo grafo arquivado | As associações reconstruídas no grafo são análises posteriores. As consultas observadas ficam individualizadas. |
| Pontuação, filtragem, correção e limites | A composição sintética 4, com 75 MM, é rastreada até o conflito. Outra ramificação mostra o fallback e um limite que elimina uma ocorrência. A correção de 40 MM para 50 MM conserva as duas buscas. | A posição e a pontuação são evidências da recuperação. |
| Listas por (k) e pelas três baselines | RRF e ordenação observados no teste Qdrant, mais a matriz sintética com 160 resultados | O servidor retorna o resultado fusionado. As listas preliminares que ele não retornou não foram consultadas novamente. |
| Disponibilidade comum, decisões, abstenções e justificativas | Rastros simulados da decisão final, base compacta, contrastes, partições de disponibilidade e justificativa declarada | A justificativa é uma informação declarada pelo modelo. |
| Chamadas com candidatos idênticos e configurações efetivas | Corpos brutos, esquema, identificação do provedor, recibo e vínculo com as etapas | A igualdade do corpo pode ser verificada integralmente. |
| Consumo, falhas e tentativas | Contabilidade sintética, recibo e reserva, teste de interrupção com recibo ausente | Recibos ausentes preservam a incerteza de envio e cobrança. |
| Recortes por obra, classe e origem | Identificadores congelados, base compacta e tabelas derivadas | A matriz sintética contém duas obras e duas origens. |

## Armazenamento e custo

A campanha histórica local ocupa 13 GiB. O snapshot e o inventário comprimido do índice somaram cerca de 168 MiB. A dimensão dos diários adicionais depende dos resultados SPARQL, dos vetores de consulta, do tamanho dos prompts e respostas e do reaproveitamento dos objetos comprimidos. Para planejar provisoriamente, considerar entre 30 e 80 GiB na unidade de trabalho e capacidade semelhante para o backup. A unidade Linux tinha cerca de 418 GiB livres. Downloads tinha cerca de 19 GiB livres. A medição do lote deve substituir essa faixa provisória antes da campanha completa.

Os recibos históricos informaram US$ 92,85 de custo. O estado final contabilizou US$ 93,96 incluindo as reservas históricas sem recibo. Usando o primeiro valor como referência, cenários aritméticos de aumento de 20% e 50% correspondem a aproximadamente US$ 111,42 e US$ 139,27 para a campanha completa. São cenários de planejamento, sujeitos à quantidade de tentativas, ao cache, à geração diagnóstica e aos valores cobrados. A proposta de orçamento completo fica para depois do lote. O piloto deve medir tokens de entrada e saída, frequência de truncamento ou limite de geração, uso de cache e crescimento dos artefatos. Os tetos de geração seguem os registros definitivos.

## Proposta de lote controlado

Selecionaram-se previamente as entradas centrais da distribuição de comprimento de cada origem, ordenadas pelo comprimento do texto e pelo identificador. A seleção não usa desfechos nem anotações de desempenho.

| Origem | Serviço | Obra |
|---|---|---|
| Memorial | `ind-lins-escola-mem-S18-U01` | Lins |
| Quantitativos | `indep-parnaiba-joaz-rabelo-quant-hidro-af-16` | Parnaíba |

As 80 condições por serviço totalizam 160 resultados. A frequência histórica indica cerca de 203 requisições concluídas para dois serviços. O custo proporcional histórico é de aproximadamente US$ 0,22 e os cenários de acréscimo resultam em cerca de US$ 0,26 a US$ 0,32. O teto proposto é US$ 2 para o lote, sujeito à aprovação expressa. A validação observará a cobertura de artefatos, os vínculos, a retomada, a completude diagnóstica, a janela efetiva do codificador e o consumo. Alterações posteriores na configuração congelada exigem avaliar a comparabilidade antes de integrar esses resultados à campanha.

## Execução estática e apuração

O primeiro comando é a pré-checagem usada nesta entrega. Ele consulta apenas os serviços locais de dados e produz o plano e os snapshots no diretório indicado. O segundo comando requer uma nova campanha íntegra, com 68.960 resultados. O parâmetro de evidência pode ser repetido para exportar casos específicos.

```bash
PYTHONPATH=src:. .venv/bin/python \
  analises/refinamento-pipeline-30-obras-20261128/executar_independente.py \
  --new-campaign --preflight --work-dir CAMINHO_NOVO \
  --definitive-fixture CAMINHO_DA_PUBLICACAO_DEFINITIVA

.venv/bin/python scripts/apurar_nova_campanha.py \
  CAMINHO_DA_CAMPANHA CAMINHO_DA_PUBLICACAO_DEFINITIVA CAMINHO_NOVO_DA_APURACAO \
  --evidencias-servico IDENTIFICADOR
```

O exportador produz a base compacta, a matriz, os contrastes pareados, as transições, os diagnósticos de rota e A02, os recortes, os dados de figuras, os índices dos registros brutos e o consumo físico e atribuído. Os dados do subconjunto são exportados com a estrutura relativa das referências. Os geradores de figuras existentes podem consumir os CSVs correspondentes. Suas escalas e as categorias exibidas precisam ser conferidas com a nova distribuição. A renderização dos gráficos finais e a publicação das tabelas no manuscrito ainda não foram realizadas. O fluxo de reprodução histórica permanece separado.

## Resultado da validação

Passaram 437 testes automatizados e 18 subtestes com a rede bloqueada, incluindo comparação funcional, chamadas simuladas com o SDK, transferência de artefatos, verificação de corrupção e apuração de 160 resultados sintéticos em 80 condições. Os avisos registrados referem-se a depreciações do ambiente de testes.

A campanha completa ainda não está pronta para liberação. Faltam medir o volume e o consumo em execução controlada, confirmar a janela efetiva do codificador e validar a interrupção concorrente e a geração dos produtos finais em escala integral. Limitações de observabilidade já existentes incluem os resultados internos da fusão RRF e indicadores de truncamento que o codificador não informe. As diferenças de origem de metadados em casos de deduplicação permanecem rastreáveis no diário.
