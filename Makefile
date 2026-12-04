# One-command local workflow. Needs Python 3.12+ and network access to github.com for `make dev`.
PY ?= python3
VENV := .venv
BIN := $(VENV)/bin

.PHONY: dev build offline serve check test lint clean

$(BIN)/python:
	$(PY) -m venv $(VENV)
	$(BIN)/pip install --quiet -r requirements-dev.txt

dev: $(BIN)/python          ## create the virtualenv and install pinned dependencies
	@echo "Ready. Next: make build && make serve"

build: $(BIN)/python        ## fetch the schedule, simulate, write data/latest.json and _site/
	$(BIN)/python -m pipeline --data data --site _site

offline: $(BIN)/python      ## rebuild from the committed copy of the data, no network
	$(BIN)/python -m pipeline --data data --site _site --offline

serve:                      ## preview the built site at http://localhost:8000
	$(PY) -m http.server 8000 --directory _site

lint: $(BIN)/python
	$(BIN)/ruff check pipeline tests

test: $(BIN)/python
	$(BIN)/pytest

check: lint test            ## what CI runs

clean:
	rm -rf _site .pytest_cache .ruff_cache
