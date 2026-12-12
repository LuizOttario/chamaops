# ChamaOps

[![CI](https://github.com/LuizOttario/chamaops/actions/workflows/ci.yml/badge.svg)](https://github.com/LuizOttario/chamaops/actions/workflows/ci.yml)

Sistema de chamados e inventário de TI para empresas com várias filiais, feito com Django e PostgreSQL.

![Painel com chamados abertos, em risco e violados, tempos médios e gráficos por mês](docs/imagens/painel.png)

## Por que este projeto

Sou analista de suporte de TI e estou migrando para o desenvolvimento com Python e Django. Escolhi um problema que conheço: prazos que só correm no expediente, chamados parados esperando o usuário, equipamentos que mudam de filial sem registro.

Para ver funcionando, o `make demo` cria uma empresa fictícia com seis meses de chamados ([Como rodar](#como-rodar)).

## O que ele faz

- **Chamados:** abertura, fila, atendimento, notas internas, anexos e histórico de cada mudança.
- **SLA:** prazo em horas de expediente, com feriados por filial. O relógio para enquanto o chamado aguarda alguém.
- **Alertas e automação:** e-mail quando um prazo entra em risco ou vence, fechamento dos resolvidos que ninguém reabriu em 5 dias úteis e pesquisa de satisfação (CSAT) ao fechar.
- **Inventário:** movimentações entre filiais, setores e responsáveis, alerta de garantia, importação e exportação em CSV.
- **Painel:** indicadores por período e unidade, incluindo a nota média da pesquisa, para supervisores e administradores.
- **API REST:** os mesmos chamados, inventário e indicadores, com login por JWT e documentação interativa.
- **Quatro perfis:** solicitante, técnico, supervisor e administrador, cada um com o que pode ver e fazer.

| Fila de atendimento | Detalhe do chamado |
|---|---|
| ![Fila com prioridade, situação e prazo de cada chamado](docs/imagens/fila.png) | ![Chamado com histórico, ações e prazos](docs/imagens/chamado.png) |

## Destaques técnicos

### Cálculo de SLA
Um chamado aberto na sexta às 17h, com prazo de quatro horas e expediente das 8h às 18h, vence na segunda às 11h. Feriados e pausas também entram na conta. O cálculo é uma [função pura](apps/sla/calculator.py), sem banco, e os vencimentos ficam gravados para a fila [filtrar por SQL](apps/tickets/sla.py). [Decisão 0009](docs/decisoes/0009-calculo-do-sla.md)

### Numeração sem repetição
Dois chamados abertos no mesmo instante não podem receber o mesmo código. A linha do contador é travada com `select_for_update`, e um [teste](apps/tickets/tests/test_services.py) abre oito chamados em paralelo para provar. [Decisão 0008](docs/decisoes/0008-codigo-do-chamado.md)

### Permissões em um lugar só
Quem vê e quem faz o quê está em [policies.py](apps/tickets/policies.py). As telas apenas consultam. Um chamado que a pessoa não pode ver responde 404, para não confirmar que ele existe. [Decisão 0007](docs/decisoes/0007-permissoes-centralizadas.md)

### Importação tudo ou nada
O [CSV](apps/inventory/csv_files.py) é validado inteiro antes de gravar. Com um erro que seja, nada entra e todos são listados com o número da linha. A exportação neutraliza fórmulas que uma planilha executaria. [Decisão 0011](docs/decisoes/0011-importacao-de-inventario.md)

### Painel sem N+1
Os [indicadores](apps/dashboard/metrics.py) são agregados no PostgreSQL, e um [teste](apps/dashboard/tests/test_metrics.py) fixa quantas consultas cada um faz. [Decisão 0012](docs/decisoes/0012-indicadores-do-painel.md)

### API sem regra duplicada
A [API](apps/api/views.py) chama os mesmos serviços e as mesmas permissões das telas, então as duas não divergem. Uma ação fora de hora, como resolver um chamado que ninguém assumiu, responde 409 com a explicação. [Decisão 0013](docs/decisoes/0013-api-rest.md)

### Alerta que não se repete
O beat roda a cada 5 minutos, mas cada prazo em risco ou vencido gera um e-mail só. Quem garante é uma [restrição única](apps/tickets/models.py) no banco, e não um `if`: vale até com dois workers ao mesmo tempo. Se o envio falhar, o registro é desfeito e a próxima rodada tenta de novo. [Decisão 0014](docs/decisoes/0014-tarefas-com-celery.md)

## Arquitetura

```mermaid
flowchart LR
    W[Telas<br>Django + HTMX] --> S[Serviços<br>regras de negócio]
    R[API REST] --> S
    A[Admin e comandos] --> S
    C[Celery<br>worker e beat] --> S
    C --> Q[(Redis)]
    W --> P[Políticas<br>permissões]
    S --> P
    S --> M[(PostgreSQL)]
    W --> D[Indicadores<br>agregações]
    D --> P
    D --> M
```

As views recebem o pedido e mostram o resultado. Toda mudança de um chamado ou equipamento passa por um serviço, que confere a permissão, aplica a regra e registra o histórico na mesma transação.

| App | Responsabilidade |
|---|---|
| [`accounts`](apps/accounts) | Login por e-mail e perfis |
| [`organization`](apps/organization) | Unidades e setores |
| [`sla`](apps/sla) | Políticas, expediente, feriados e cálculo dos prazos |
| [`tickets`](apps/tickets) | Chamados |
| [`inventory`](apps/inventory) | Equipamentos e movimentações |
| [`dashboard`](apps/dashboard) | Indicadores |
| [`api`](apps/api) | API REST |

## Tecnologias

| Camada | Escolha | Motivo |
|---|---|---|
| Back-end | Python 3.12, Django 5.2 | Versão do Django com suporte estendido ([0002](docs/decisoes/0002-django-lts.md)) |
| API | Django REST Framework, JWT, OpenAPI | Documentação gerada do próprio código ([0013](docs/decisoes/0013-api-rest.md)) |
| Tarefas | Celery, Redis | Alertas e e-mails fora da requisição; o Redis também é o cache ([0014](docs/decisoes/0014-tarefas-com-celery.md)) |
| Banco | PostgreSQL 16 | O mesmo em desenvolvimento, teste e CI ([0003](docs/decisoes/0003-postgresql-nos-testes.md)) |
| Front-end | Templates, HTMX, Bootstrap, Chart.js | Interação sem um segundo projeto nem build ([0005](docs/decisoes/0005-templates-htmx-bootstrap.md)) |
| Qualidade | pytest, Ruff, GitHub Actions | Lint, testes e imagem Docker a cada push |

As outras escolhas, com as alternativas que descartei, estão em [docs/decisoes](docs/decisoes).

## Testes

São mais de 500 testes, com 99% de cobertura; o CI reprova abaixo de 85%. Eles cobrem as regras de negócio, as permissões de cada perfil nas telas e na API, e o número de consultas das listagens.

```bash
make test
```

## Como rodar

Requer Docker e Make.

```bash
make up         # http://localhost:8000
make superuser  # cria o primeiro administrador
```

Antes de abrir chamados com o seu administrador, defina a unidade dele em Administração › Usuários. `make help` lista os outros comandos.

Para ver o sistema com movimento, use dados fictícios num banco vazio:

```bash
make demo
```

São três unidades e seis meses de chamados, gerados pelos próprios serviços ([decisão 0015](docs/decisoes/0015-dados-de-demonstracao.md)). A senha de todos é `chamaops-demo`:

| Perfil | Login |
|---|---|
| Administrador | `admin@example.com` |
| Supervisor | `supervisor.sp@example.com` (também `.cps` e `.cwb`) |
| Técnico | `tecnico1.sp@example.com` |
| Solicitante | `usuario1.sp@example.com` |

Sobem também o worker e o beat do Celery, o Redis e o [Mailpit](http://localhost:8025), que recebe os e-mails enviados em desenvolvimento.

## API

A documentação fica em `/api/docs/` e permite testar cada endereço.

![Documentação da API, com os endereços agrupados por recurso](docs/imagens/api.png)

```bash
# entrar
curl localhost:8000/api/v1/auth/token/ -H 'Content-Type: application/json' \
  -d '{"email": "voce@example.com", "password": "sua-senha"}'

# chamados em risco, do mais urgente para o menos
curl 'localhost:8000/api/v1/tickets/?sla=at_risk&ordering=priority' -H 'Authorization: Bearer <access>'

# assumir um chamado
curl -X POST localhost:8000/api/v1/tickets/CH-2026-00042/start/ -H 'Authorization: Bearer <access>'
```

## Ideias para continuar

- Avisar o solicitante por e-mail quando o chamado for resolvido.
- Enviar anexos também pela API.
- Publicar uma demonstração on-line, com os dados do `make demo` recriados toda noite.

## Autor

Luiz Ottario · [github.com/LuizOttario](https://github.com/LuizOttario)

## Licença

[MIT](LICENSE)
