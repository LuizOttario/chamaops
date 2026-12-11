# 0006. Regras em uma camada de serviços

## Contexto
Um chamado muda pela web, vai mudar pela API e por tarefas automáticas. As regras precisam ser as mesmas nos três casos.

## Decisão
Toda escrita passa por `tickets/services.py`. Cada serviço trava o chamado, confere permissão e situação, grava e registra o histórico, numa transação só. Views apenas chamam serviços. No admin, chamados são só leitura.

## Alternativas
- **Signals:** a regra roda escondida, sem saber quem pediu a mudança, o que o histórico precisa registrar.
- **Regras no `save()` do model:** têm o mesmo problema e disparam em qualquer gravação.
- **Biblioteca de máquina de estados:** as transições cabem em um dicionário.

## Consequências
A regra é testada sem passar por HTTP. Em troca, nada impede alguém de chamar `ticket.save()` direto: é uma convenção da equipe.
