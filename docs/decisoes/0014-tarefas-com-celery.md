# 0014. Tarefas em segundo plano com Celery e Redis

## Contexto
Algumas coisas não acontecem por um clique: avisar que um prazo está perto de vencer, fechar o chamado que ninguém reabriu, mandar a pesquisa de satisfação. E-mail também não deve atrasar a resposta da tela.

## Decisão
- Celery com Redis como fila. O worker executa as tarefas; o beat agenda os alertas a cada 5 minutos e o fechamento a cada hora.
- As [tarefas](../../apps/tickets/tasks.py) só chamam os serviços. Os mesmos serviços rodam pelos comandos `send_sla_alerts` e `close_resolved_tickets`, para quem preferir o cron.
- Cada alerta enviado vira uma linha de `SLANotification`, única por chamado, prazo e situação. Rodar duas vezes, ou em dois processos ao mesmo tempo, não manda o aviso de novo. Se o e-mail falhar, a linha é desfeita e a próxima rodada tenta outra vez.
- Fechamento automático no fim do prazo para reabrir (5 dias úteis da unidade): a regra é a mesma do botão Reabrir.
- A pesquisa sai depois do commit (`transaction.on_commit`), para o worker não buscar um chamado ainda não gravado.
- O Redis também guarda o cache, e com ele os limites de requisição da API, que passam a valer para todos os processos juntos.
- Nos testes, as tarefas rodam na hora (`CELERY_TASK_ALWAYS_EAGER`) e o cache fica na memória: não é preciso Redis para testar.

## Alternativas
- **Só cron com comandos:** simples, mas o e-mail da pesquisa voltaria a rodar dentro da requisição.
- **Fila no PostgreSQL (django-q, Procrastinate):** um serviço a menos, mas o cache compartilhado ainda pediria o Redis.
- **Sinais do Django (`post_save`):** escondem o efeito colateral longe do serviço que fecha o chamado.

## Consequências
- Mais dois contêineres (worker e beat) e o Redis para manter.
- Unidade sem expediente cadastrado não tem prazo para reabrir, então seus chamados não fecham sozinhos.
- Se o Redis cair, o `/health/` responde 503 e o login na API deixa de contar tentativas.
