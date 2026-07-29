.PHONY: install build index eval serve test cov

install:
	python -m pip install -r requirements.txt

build:
	python -m data.build_db

index:
	python -m src.tour_historian.index

eval:
	python -m evals.run

serve:
	python -m uvicorn src.tour_historian.app:app --reload --port 8000

test:
	python -m pytest -q

cov:
	python -m pytest -q --cov=src/tour_historian --cov-report=term-missing
