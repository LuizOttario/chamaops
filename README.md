# ChamaOps

[![CI](https://github.com/LuizOttario/chamaops/actions/workflows/ci.yml/badge.svg)](https://github.com/LuizOttario/chamaops/actions/workflows/ci.yml)

Sistema de chamados e inventário de TI para empresas com várias filiais. Em desenvolvimento.

**Pronto até agora**

- Login por e-mail e quatro perfis de acesso, por unidade.
- Chamados do início ao fim: abertura, fila, atendimento, comentários, notas internas, anexos e histórico.
- Prioridade calculada por impacto e urgência.
- Prazos (SLA) em horas de expediente, com feriados por filial e relógio que para enquanto o chamado aguarda alguém.
- Inventário por filial, com histórico de movimentações, alerta de garantia, importação e exportação em CSV e vínculo com os chamados.

**Próxima etapa:** painel de indicadores.

## Como rodar

Você precisa de Docker e Make.

```bash
make up         # http://localhost:8000
make superuser  # cria o primeiro administrador
make test       # testes com cobertura
```

Antes de abrir chamados, defina a unidade do seu usuário em Administração › Usuários.

`make help` lista os outros comandos. Os e-mails enviados em desenvolvimento aparecem em http://localhost:8025.

## Decisões técnicas

Cada escolha relevante está registrada em [docs/decisoes](docs/decisoes).

## Licença

[MIT](LICENSE)
