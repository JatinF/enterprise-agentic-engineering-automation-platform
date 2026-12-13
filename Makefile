## siliconforge-ai Makefile

.PHONY: help install install-dev dev test test-cov lint benchmark docs

help: ## Show this help message
	@grep -E '^[a-zA-Z_-]+:.*?## .+$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "} {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

install: ## Install Python dependencies
	pip install -r requirements.txt

install-dev: ## Install editable package with dev dependencies
	pip install -e ".[dev,llm]"

dev: ## Start development environment
	docker compose up -d --build

test: ## Run all unit and integration tests (offline-safe)
	pytest backend/tests/ -m "not live_llm" -x --tb=short

test-cov: ## Run tests with coverage report
	pytest backend/tests/ -m "not live_llm" --cov=backend/app --cov-report=term-missing

lint: ## Run ruff static analysis
	ruff check backend/

benchmark: ## Run orchestration and RAG benchmarks
	python -m backend.app.orchestration.benchmarks

docs: ## Generate documentation
	sphinx-build docs -b html docs/_build/html
