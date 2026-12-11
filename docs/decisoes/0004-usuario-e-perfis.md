# 0004. Usuário próprio, com perfil em um campo

## Contexto
O login é por e-mail e há quatro perfis. O que cada um vê depende da linha: o próprio chamado, a própria unidade.

## Decisão
- Usuário próprio desde a primeira migration, com e-mail único sem diferenciar maiúsculas.
- Perfil no campo `role`.

## Alternativas
- **Groups e permissões do Django:** respondem "pode editar chamados?", mas não "pode editar este chamado?". A regra por objeto teria de existir do mesmo jeito.
- **Trocar o usuário depois:** exige refazer migrations que já apontam para a tabela antiga.

## Consequências
Cada pessoa tem um só perfil. Criar um perfil novo exige mudar o código, o que é aceitável porque cada um tem regras próprias.

O perfil não libera o admin do Django, que continua dependendo de `is_staff` e `is_superuser`.
