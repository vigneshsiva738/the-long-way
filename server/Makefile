.PHONY: help install run test lint format fmt-check client-test gate audit seed openapi docker install-ci client

help:
	@echo "install  - create venv + install dependencies"
	@echo "run      - start the API (which also serves ../client) on :8001"
	@echo "lint     - ruff lint (correctness, imports, bugbear)"
	@echo "format   - apply ruff formatting"
	@echo "fmt-check - verify formatting without changing files"
	@echo "test     - run the pytest suite"
	@echo "client-test - node tests for the static client"
	@echo "gate     - everything CI runs: lint + fmt-check + test + client-test"
	@echo "audit    - known-vulnerability scan of requirements.txt (needs network)"
	@echo "install-ci - copy the CI workflow into .github/workflows (needs workflow scope)"
	@echo "seed     - recreate and reseed the local SQLite database"
	@echo "openapi  - export openapi.json"
	@echo "docker   - build and run the API + Postgres via docker compose"

install:
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install ruff==0.17.8 pytest==9.0.3 httpx==0.28.1

run:
	. .venv/bin/activate 2>/dev/null || true; uvicorn app.main:app --reload --port 8001 --host 0.0.0.0

lint:
	. .venv/bin/activate 2>/dev/null || true; ruff check .

format:
	. .venv/bin/activate 2>/dev/null || true; ruff format .

fmt-check:
	. .venv/bin/activate 2>/dev/null || true; ruff format --check .

test:
	. .venv/bin/activate 2>/dev/null || true; python -m pytest

client-test:
	@if [ -d ../client/tests ]; then node --test ../client/tests/; else echo 'client-test: no client tests yet'; fi

audit:
	. .venv/bin/activate 2>/dev/null || true; pip-audit -r requirements.txt --progress-spinner off

gate: lint fmt-check test client-test
	@echo "gate: all green"

install-ci:
	mkdir -p ../.github/workflows && cp ../docs/ci/server.yml ../.github/workflows/server.yml

seed:
	rm -f data/travel.db data/travel.db-wal data/travel.db-shm
	. .venv/bin/activate 2>/dev/null || true; python -c "from app.database import init_db, SessionLocal; from app.seed import seed_if_empty; init_db(); s=SessionLocal(); print('seeded:', seed_if_empty(s)); s.commit()"

openapi:
	. .venv/bin/activate 2>/dev/null || true; python -c "import json; from app.main import app; json.dump(app.openapi(), open('openapi.json','w'), indent=2); print('wrote openapi.json')"

docker:
	cd .. && docker compose up --build

.PHONY: client
client:
	@echo "serving ../client on http://localhost:8000 (static only, no API)"
	python3 -m http.server 8000 --directory ../client
