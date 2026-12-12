.DEFAULT_GOAL := help
# Os alvos dependem da ordem; sem isto, `make -j` os executaria em paralelo.
.NOTPARALLEL:
.PHONY: help up down logs shell migrate superuser demo test lint format

RUN := docker compose run --rm web

help: ## Lista os comandos
	@grep -hE '^[a-z]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 14

.env:
	cp .env.example .env

up: .env ## Sobe tudo em http://localhost:8000
	docker compose up --detach --build --wait

down: ## Derruba os contêineres (mantém os dados)
	docker compose down

logs: ## Acompanha os logs
	docker compose logs --follow

shell: .env ## Abre o shell do Django
	$(RUN) python manage.py shell

migrate: .env ## Aplica as migrations
	$(RUN) python manage.py migrate

superuser: .env ## Cria um administrador
	$(RUN) python manage.py createsuperuser

demo: .env ## Cria dados fictícios num banco vazio (senha: chamaops-demo)
	$(RUN) sh -c "python manage.py migrate && python manage.py seed_demo"

test: .env ## Roda os testes com cobertura
	$(RUN) pytest --cov

lint: .env ## Confere estilo e erros comuns
	$(RUN) sh -c "ruff check --no-cache . && ruff format --no-cache --check ."

format: .env ## Formata o código
	$(RUN) sh -c "ruff check --no-cache --fix . && ruff format --no-cache ."
