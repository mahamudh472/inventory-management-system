VENV ?= .venv
PYTHON ?= python3

.PHONY: help install migrate seed seed-reset run test schema docker-up clean

help:
	@echo "install     Create a virtualenv and install dependencies"
	@echo "migrate     Apply database migrations"
	@echo "seed        Load demo data (idempotent)"
	@echo "seed-reset  Rebuild demo data from scratch"
	@echo "run         Start the development server"
	@echo "test        Run the test suite"
	@echo "schema      Validate and write the OpenAPI schema"

install:
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/pip install --upgrade pip
	$(VENV)/bin/pip install -r requirements.txt

migrate:
	$(VENV)/bin/python manage.py migrate

seed:
	$(VENV)/bin/python manage.py seed_demo

seed-reset:
	$(VENV)/bin/python manage.py seed_demo --reset

run:
	$(VENV)/bin/python manage.py runserver

test:
	$(VENV)/bin/python manage.py test

schema:
	$(VENV)/bin/python manage.py spectacular --file schema.yml --validate

docker-up:
	docker compose up --build

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf .pytest_cache htmlcov coverage.xml
