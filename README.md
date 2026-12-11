# ChamaOps

[![CI](https://github.com/LuizOttario/chamaops/actions/workflows/ci.yml/badge.svg)](https://github.com/LuizOttario/chamaops/actions/workflows/ci.yml)

Sistema de chamados e inventário de TI para empresas com várias filiais. Em desenvolvimento.

**Pronto até agora:** login por e-mail, perfis de acesso, unidades e setores.
**Próxima etapa:** abertura e atendimento de chamados.

## Como rodar

Você precisa de Docker e Make.

```bash
make up         # http://localhost:8000
make superuser  # cria o primeiro administrador
make test       # testes com cobertura
```

`make help` lista os outros comandos. Os e-mails enviados em desenvolvimento aparecem em http://localhost:8025.

## Decisões técnicas

Cada escolha relevante está registrada em [docs/decisoes](docs/decisoes).

## Licença

[MIT](LICENSE)
