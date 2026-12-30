.PHONY: help install run test lint seed reset openapi docker

help:
	@echo "install  - create venv + install dependencies"
	@echo "run      - start the API (which also serves ../client) on :8001"
	@echo "test     - run the pytest suite"
	@echo "seed     - recreate and reseed the local SQLite database"
	@echo "openapi  - export openapi.json"
	@echo "docker   - build and run the API + Postgres via docker compose"

install:
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

run:
	. .venv/bin/activate 2>/dev/null || true; uvicorn app.main:app --reload --port 8001 --host 0.0.0.0

test:
	. .venv/bin/activate 2>/dev/null || true; python -m pytest -q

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
