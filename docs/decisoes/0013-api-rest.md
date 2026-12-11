# 0013. API REST sobre os mesmos serviços, com JWT

## Contexto
Outros sistemas precisam abrir e acompanhar chamados. As regras já existem e são usadas pelas telas.

## Decisão
- Django REST Framework, em `/api/v1/`. As views só traduzem HTTP: a regra fica nos serviços, e o que cada um vê, nas políticas.
- O chamado muda por ações (`POST /tickets/<código>/resolve/`), e não editando o campo de situação.
- Login por JWT: acesso de 15 minutos e renovação de um dia. A sessão do navegador também vale, para os gráficos do painel.
- Regra violada responde 400, ação fora de hora, 409, e o que a pessoa não pode ver, 404.
- No máximo cinco tentativas de login por minuto.

## Alternativas
- **PATCH na situação:** esconde que cancelar exige motivo e reabrir tem prazo.
- **Token fixo do DRF:** não expira; vazado, vale até alguém perceber.
- **django-ninja:** menor, mas o DRF já traz permissões, filtros, paginação e limite de requisições.

## Consequências
- Um JWT não pode ser cancelado um a um. O prazo curto limita o estrago, e trocar a senha ou desativar o usuário invalida todos.
- O limite de requisições é contado por processo enquanto não houver um cache compartilhado.
- Anexos ainda só pelas telas.
