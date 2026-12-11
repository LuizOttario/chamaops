# 0003. PostgreSQL também nos testes

## Contexto
O SQLite deixaria os testes mais simples de rodar, mas se comporta de outro jeito.

## Decisão
Usar PostgreSQL 16 em desenvolvimento, teste e CI.

## Alternativas
- **SQLite nos testes:** ignora `select_for_update`, que vai proteger a numeração dos chamados. Um teste passaria sem provar nada.

## Consequências
Rodar os testes exige um PostgreSQL. O Compose e o CI já o fornecem.
