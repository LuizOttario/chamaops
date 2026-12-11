# 0008. Numeração dos chamados

## Contexto
O código é `CH-2026-00042`: recomeça todo ano e não pode repetir nem com duas aberturas no mesmo instante.

## Decisão
Uma tabela guarda o último número de cada ano. Ao abrir, a linha do ano é lida com `select_for_update`, que faz a segunda abertura esperar a primeira.

## Alternativas
- **Contar os chamados e somar um:** duas aberturas simultâneas leem o mesmo total.
- **Sequence do PostgreSQL:** é mais rápida, mas não recomeça por ano e pula números quando a abertura falha.
- **Usar o id:** não recomeça por ano.

## Consequências
Aberturas acontecem uma de cada vez, o que não pesa no volume de um service desk. Um teste abre oito chamados em paralelo e confere a numeração.
