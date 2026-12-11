# 0012. Indicadores calculados na hora, pelo banco

## Contexto
O painel soma meses de chamados e precisa responder rápido. O supervisor só pode ver números da própria unidade.

## Decisão
- Cada indicador é uma função que recebe o recorte (usuário, período, unidade) e agrega no PostgreSQL.
- O recorte parte das mesmas regras de acesso das telas, então nenhum indicador precisa repetir a permissão.
- Os gráficos leem `/api/v1/metrics/<indicador>/`, que também faz parte da API pública.
- Um teste fixa o número de consultas de cada indicador.

## Alternativas
- **Somar em Python:** traria todos os chamados para a memória.
- **Guardar totais prontos:** seria mais rápido, mas exige mantê-los em dia. Não compensa nesse volume.
- **Um endereço com tudo:** um indicador lento atrasaria os outros.

## Consequências
- Os tempos médios são em horas corridas. Em horas de expediente, o cálculo teria de sair do banco.
- O SLA cumprido considera o prazo de resolução dos chamados resolvidos no período. Os sem prazo e os cancelados ficam de fora.
