# Convenience targets; each maps to a plain command documented in README.md.
PYTHON ?= python
PSQL = docker compose exec -T postgres psql -U postgres -d commerce -v ON_ERROR_STOP=1

.PHONY: install lint test run-sample db-up db-down load-members seed-demo queries

install:
	$(PYTHON) -m pip install -e ".[dev,db]"

lint:
	ruff check .

test:
	$(PYTHON) -m pytest -q

run-sample:
	$(PYTHON) -m membership_pipeline --input-dir data/input/sample --output-dir data/output --batch-id sample

db-up:
	docker compose up -d --build --wait

db-down:
	docker compose down

load-members:
	$(PYTHON) -m membership_pipeline.member_store --input data/output/successful/sample.csv

seed-demo:
	$(PSQL) -f - < db/seed/demo_sales.sql

queries:
	$(PSQL) -f - < db/queries/top_10_members_by_spending.sql
	$(PSQL) -f - < db/queries/top_3_items_by_purchase_frequency.sql
