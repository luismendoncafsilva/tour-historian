.PHONY: install build index eval serve test

install:
	python -m pip install -r requirements.txt

build:
	python -m data.build_db

index:
	python -m src.tour_historian.index

eval:
	python -m evals.run

serve:
	python -m uvicorn src.tour_historian.app:app --reload --host 127.0.0.1 --port 8000

test:
	python -m pytest -q
