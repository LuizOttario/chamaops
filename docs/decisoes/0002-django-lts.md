# 0002. Django 5.2 LTS

## Contexto
Já existe Django 6, mas a API vai usar o djangorestframework-simplejwt.

## Decisão
Usar Django 5.2, a versão com suporte estendido.

## Alternativas
- **Django 6:** o simplejwt 5.5.1, versão atual, declara suporte só até o Django 5.2.

## Consequências
Correções de segurança garantidas por mais tempo, sem as novidades do Django 6. Reavaliar quando o simplejwt declarar suporte.
