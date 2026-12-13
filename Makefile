## enterprise-agentic-engineering-automation-platform Makefile

.PHONY: help install dev test benchmark docs

help: ## Show this help message
	@grep -E '^[a-zA-Z_-]+:.*?## .+$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "} {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

install: ## Install Python dependencies
	pip install -r requirements.txt

dev: ## Start development environment
	docker-compose up -d

test: ## Run all tests
	pytest backend/tests/ -x --tb=short

benchmark: ## Run benchmarks
	cd benchmarks && python run_benchmarks.py

docs: ## Generate documentation
	sphinx-build docs -b html docs/_build/html