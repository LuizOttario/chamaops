# 0009. Cálculo do SLA: função pura e vencimentos gravados

## Contexto
O prazo corre só no expediente, pula feriados e para enquanto o chamado aguarda alguém. A fila precisa filtrar por "em risco" e "violado" sem carregar todos os chamados na memória.

## Decisão
- `sla/calculator.py` calcula, a partir de datas, sem banco.
- O chamado guarda os horários em que o prazo entra em risco (80%) e vence (100%). Eles são refeitos na abertura, ao fim de uma pausa e na troca de prioridade.
- A situação é uma comparação de datas, feita pelo banco. Em pausa, compara-se com o início da pausa; depois de resolvido, com a hora da resolução.
- O chamado copia os prazos da política na abertura.

## Alternativas
- **Calcular na leitura:** obriga a trazer todos os chamados para o Python só para filtrar.
- **Gravar a situação:** ela muda com o tempo e exigiria uma tarefa atualizando sem parar.

## Consequências
- Vencido é passar do vencimento, mesmo fora do expediente: um prazo que termina sexta às 18h está violado às 18h01.
- Feriado cadastrado depois só vale para um chamado aberto quando algo nele mudar.
