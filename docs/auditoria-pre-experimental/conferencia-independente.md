# Conferência independente da auditoria pré-experimental

A branch pública `auditoria-pre-experimental` contém os quatro pacotes de instrumentação e o complemento de verificação. Os artefatos desta conferência ficam em um único ZIP na release `auditoria-pre-experimental-4-pacotes`. O LEIA-ME do ZIP identifica a revisão anterior, o commit que conclui os quatro pacotes e o commit do complemento.

A campanha e o piloto permanecem suspensos. A pré-checagem usou apenas a infraestrutura local de dados. A instrumentação de preservação dos rastros anteriores é o único ajuste do executor neste complemento. Ela conserva os bytes de um rastro de condição ainda não concluída antes que uma retomada escreva o rastro ativo. O delineamento experimental permanece o mesmo.

## Teste de interrupção dos quatro processos

O teste executa a fila nativa dos quatro modelos em processos distintos iniciados pelo modo `spawn`. O SDK do provedor recebe respostas simuladas, os resultados GraphDB são sintéticos e o Qdrant funciona em memória. As condições usam um serviço fictício e dois candidatos produzidos pela fixture. O acesso à rede fica bloqueado no supervisor e nos processos filhos.

Em cada cenário, os quatro processos param em uma barreira depois de gravar os recibos e antes de persistir determinado resultado. O teste envia SIGKILL ao grupo de processos e inicia um novo supervisor sobre o mesmo diretório. A contagem de envios é observada por um registro independente do transporte. Os hashes dos resultados persistidos e dos corpos, reservas, recibos e rastros anteriores são confrontados com os arquivos disponíveis após a retomada.

| Interrupção | Resultados já gravados | Envios antes da parada | Respostas recuperadas | Rastros anteriores arquivados |
|---|---:|---:|---:|---:|
| CostLink-KG em k = 10, com k = 5 concluído | 4 | 40 | 36 | 16 |
| Baseline híbrida em k = 5, após o CostLink-KG | 20 | 44 | 4 | 4 |

Cada cenário terminou com 80 resultados válidos, 100 envios simulados únicos, 100 tentativas ligadas aos rastros e zero chamadas pagas. Os resultados já publicados permaneceram byte a byte iguais. Os corpos, as reservas e os recibos gravados antes da interrupção também preservaram seus hashes. A associação de métodos e condições do teste pode ser inspecionada pelos campos de cada manifesto, recibo e rastro.

O teste reproduz duas interrupções depois de uma resposta conhecida. Se o envio foi reservado e o recibo falta, o teste de regressão separado verifica que o executor preserva a incerteza e bloqueia a repetição.

## Reprodução

```bash
git clone -b auditoria-pre-experimental https://github.com/rrdls/sinapi-entity-linking.git
cd sinapi-entity-linking
PYTHONPATH=tests/offline:src:. python -m pytest -vv -o verbosity_subtests=2 \
  tests/evaluation_kg tests/chain_kg
```

A publicação contém a seleção de testes de auditoria e regressão utilizável com o código público. O relatório dos 437 testes e 18 subtestes registra a bateria mais ampla executada no ambiente de desenvolvimento ao fim do Pacote 4. O complemento acrescenta os dois cenários concorrentes a essa bateria. Os relatórios em texto e XML acompanham o ZIP.

A nova pré-checagem verificou o mesmo delineamento e as identidades do grafo, do índice, do acervo e das referências da versão definitiva. A janela efetiva do codificador em execução, o volume de registros em produção e a apuração com as 68.960 novas observações permanecem pendentes da validação posterior. Os resultados e os arquivos da campanha definitiva permanecem disponíveis na release original.
