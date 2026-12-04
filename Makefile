.PHONY: install run test all
install:
	pip install -r requirements.txt
run:
	python scripts/run_analysis.py
test:
	python -m pytest -q
all: install run test
