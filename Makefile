.PHONY: help install install-embeddings lock upgrade sync format format-check lint lint-ci lint-fix lint-loc lint-readme lint-all typecheck typecheck-fast typecheck-stop typecheck-fresh test test-fast test-unit test-integration test-cov test-all check ci-local precommit clean dev serve benchmark-smoke benchmark-pubmedqa benchmark-bioasq benchmark-compare db-init embeddings-model embeddings-backfill eval-rerank docker-build docker-up docker-down docker-logs docker-prod-config docker-npm-config

DOCKER_COMPOSE := $(shell if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then echo "docker compose"; elif command -v docker-compose >/dev/null 2>&1; then echo "docker-compose"; else echo "docker compose"; fi)

.DEFAULT_GOAL := help

help: ## Display this help message
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n"} /^[a-zA-Z0-9_-]+:.*?##/ { printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

install: ## Install project and development dependencies with uv
	uv sync --group dev

install-embeddings: ## Install dev deps + the embeddings extra (local review rerank)
	uv sync --group dev --extra embeddings

sync: install ## Alias for install

lock: ## Resolve and update uv.lock
	uv lock

upgrade: ## Upgrade locked dependencies
	uv lock --upgrade

format: ## Format Python code
	uv run ruff format pubtator_link tests

format-check: ## Check formatting without writing
	uv run ruff format --check pubtator_link tests

lint: ## Lint Python code
	uv run ruff check pubtator_link tests

lint-ci: ## Lint Python code without modifying files
	uv run ruff check pubtator_link tests --output-format=github

lint-fix: ## Lint and apply safe fixes
	uv run ruff check pubtator_link tests --fix

lint-loc: ## Enforce per-file line budget (see AGENTS.md "File Size Discipline")
	uv run python scripts/check_file_size.py

lint-readme: ## Enforce the GeneFoundry README Standard v1
	uv run python scripts/check_readme.py

typecheck: ## Type check package
	uv run mypy pubtator_link

typecheck-fast: ## Type check with mypy daemon and fallback
	@tmp_log=$$(mktemp); \
	if uv run dmypy run -- pubtator_link >$$tmp_log 2>&1; then \
		cat $$tmp_log; \
	elif grep -Eq "Daemon crashed!|INTERNAL ERROR" $$tmp_log; then \
		echo "dmypy crashed; retrying with a fresh daemon..."; \
		uv run dmypy stop >/dev/null 2>&1 || true; \
		if uv run dmypy run -- pubtator_link >$$tmp_log 2>&1; then \
			cat $$tmp_log; \
		else \
			cat $$tmp_log; \
			echo "Falling back to plain mypy..."; \
			uv run dmypy stop >/dev/null 2>&1 || true; \
			uv run mypy pubtator_link; \
		fi; \
	else \
		cat $$tmp_log; \
		rm -f $$tmp_log; \
		exit 1; \
	fi; \
	rm -f $$tmp_log

typecheck-stop: ## Stop mypy daemon
	uv run dmypy stop

typecheck-fresh: ## Clear mypy cache and run typecheck
	rm -rf .mypy_cache
	uv run mypy pubtator_link

test: ## Run tests quickly
	uv run pytest tests -q

test-fast: ## Run tests in parallel with pytest-xdist
	uv run pytest tests -q -n auto

test-unit: ## Run unit tests in parallel
	uv run pytest tests -q -n auto -m "not integration and not slow"

test-integration: ## Run integration tests serially
	uv run pytest tests -q -m "integration"

test-cov: ## Run tests with coverage
	uv run pytest tests --cov=pubtator_link --cov-report=term-missing --cov-report=html

test-all: test-cov ## Alias for full test run with coverage

check: format lint ## Format and lint

lint-all: format-check lint-ci lint-loc lint-readme typecheck-fast ## Run all static checks without pytest

ci-local: format-check lint-ci lint-loc lint-readme typecheck-fast test-fast ## Run fast local CI-equivalent checks

precommit: ci-local ## Run checks expected before commit

clean: ## Remove local caches and generated reports
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage

dev: ## Start REST plus MCP development server (auto-reload)
	uv run pubtator-link serve --transport unified --host 127.0.0.1 --port 8000 --dev

serve: ## Start the unified REST + MCP Streamable HTTP server
	uv run pubtator-link serve --transport unified --host 127.0.0.1 --port 8000

benchmark-smoke: ## Run PubMedQA benchmark smoke
	uv run python -m pubtator_link.benchmarks run --suite benchmarks/suites/pubmedqa_smoke.yaml --answer-stack $${ANSWER_STACK:-dry_run:deterministic} $${BENCHMARK_ARGS:-}

benchmark-pubmedqa: ## Run PubMedQA benchmark
	uv run python -m pubtator_link.benchmarks run --suite benchmarks/suites/pubmedqa_smoke.yaml --mode $${MODE:-mcp_oracle_pmid} --case-count $${CASE_COUNT:-10} --answer-stack $${ANSWER_STACK:-dry_run:deterministic}

benchmark-bioasq: ## Run BioASQ ideal-answer benchmark
	uv run python -m pubtator_link.benchmarks run --suite benchmarks/suites/bioasq_ideal_smoke.yaml --answer-stack $${ANSWER_STACK:-dry_run:deterministic}

benchmark-compare: ## Compare two benchmark runs
	uv run python -m pubtator_link.benchmarks compare --left "$${LEFT}" --right "$${RIGHT}"

embeddings-model: ## Fetch the pinned ONNX embedding model to .models/ (sha256-verified)
	./scripts/fetch_embedding_model.sh .models/bge-small-en-v1.5

embeddings-backfill: ## Embed missing review passages (ARGS="--all" or "--review-id ID"); resumable
	uv run pubtator-link embeddings backfill $${ARGS:---all}

eval-rerank: ## Offline lexical-vs-embedding ranking eval (SUITE=review|search)
	uv run python benchmarks/rerank_eval/eval.py $${SUITE:-review}

db-init: ## Apply bootstrap review re-RAG schema to empty databases
	test -n "$$PUBTATOR_LINK_DATABASE_URL"
	psql "$$PUBTATOR_LINK_DATABASE_URL" -f pubtator_link/db/review_schema.sql

db-migrate: ## Apply idempotent review re-RAG PostgreSQL migrations
	test -n "$$PUBTATOR_LINK_DATABASE_URL"
	uv run python -m pubtator_link.db.migrate

docker-build: ## Build Docker image
	$(DOCKER_COMPOSE) -f docker/docker-compose.yml build

docker-up: ## Start Docker development stack
	$(DOCKER_COMPOSE) -f docker/docker-compose.yml up -d

docker-down: ## Stop Docker development stack
	$(DOCKER_COMPOSE) -f docker/docker-compose.yml down

docker-logs: ## Follow Docker logs
	$(DOCKER_COMPOSE) -f docker/docker-compose.yml logs -f

# Config-validation only: throwaway values so the prod/npm `${VAR:?}` guards
# render during `docker compose config`. These are NOT real secrets — production
# supplies the real DB password and MCP service token from a secret store at
# deploy time. Injecting them here (shell env wins over --env-file) keeps the
# structure check deterministic instead of failing for lack of a secret.
COMPOSE_CONFIG_DUMMY_ENV := \
	PUBTATOR_LINK_IMAGE=ghcr.io/berntpopp/pubtator-link@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa \
	PUBTATOR_LINK_MCP_SERVICE_TOKEN=ci-compose-validation-only \
	PUBTATOR_LINK_POSTGRES_PASSWORD=ci-compose-validation-only

docker-prod-config: ## Render production Compose configuration
	$(COMPOSE_CONFIG_DUMMY_ENV) $(DOCKER_COMPOSE) -f docker/docker-compose.yml -f docker/docker-compose.prod.yml config

docker-npm-config: ## Render NPM Compose configuration
	$(COMPOSE_CONFIG_DUMMY_ENV) $(DOCKER_COMPOSE) -f docker/docker-compose.yml -f docker/docker-compose.prod.yml -f docker/docker-compose.npm.yml --env-file .env.docker.example config
