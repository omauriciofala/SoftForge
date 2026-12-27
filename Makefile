.PHONY: help up down restart logs build migrate export-spec test-api test-web test lint typecheck verify scaffold

COMPOSE_DEV = docker compose --env-file .env.sandbox -f docker/compose.dev.yml

help: ## Exibe a lista de comandos disponíveis
	@echo "SoftForge — AI-Native Framework"
	@echo "Comandos disponíveis:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

up: ## Sobe todos os serviços de desenvolvimento (Postgres, Redis, API, Worker, Web)
	bash docker/dev.sh up

down: ## Para os containers de desenvolvimento, sem apagar os dados
	bash docker/dev.sh down

restart: down up ## Reinicia todos os serviços

logs: ## Exibe logs dos containers em tempo real
	$(COMPOSE_DEV) logs -f

build: ## Reconstrói as imagens Docker
	$(COMPOSE_DEV) build

migrate: ## Executa as migrações do Alembic no backend
	$(COMPOSE_DEV) exec api alembic upgrade heads

export-spec: ## Exporta openapi.json a frio da API
	$(COMPOSE_DEV) exec api python -m tools.scripts.export_openapi

test-api: ## Roda os testes unitários e de integração do backend
	$(COMPOSE_DEV) exec api pytest -v

test-web: ## Roda os testes do frontend
	cd apps/web && npm test

test: test-api test-web ## Roda todos os testes (backend e frontend)

lint-api: ## Executa checagem de linter e formatação com Ruff
	$(COMPOSE_DEV) exec api ruff check .

lint-web: ## Executa ESLint no frontend
	cd apps/web && npm run lint

lint: lint-api lint-web ## Executa todos os linters

typecheck-api: ## Validação estática de tipos com mypy no backend
	$(COMPOSE_DEV) exec api mypy src

typecheck-web: ## Validação estática de tipos com tsc no frontend
	cd apps/web && npm run typecheck

typecheck: typecheck-api typecheck-web ## Executa todas as checagens de tipos

verify: ## Pipeline unificado de guardrails (tools/scripts/verify.py)
	python3 tools/scripts/verify.py

scaffold: ## Cria uma nova fatia vertical (ex: make scaffold name=invoices)
	python tools/scripts/slice_scaffold.py --name $(name)
