IMAGE ?= yubi-bond-engine

.PHONY: run test bench serve local-run local-test

run:
	docker build -t $(IMAGE) . && docker run --rm $(IMAGE)

test:
	docker build -t $(IMAGE) . && docker run --rm --entrypoint python $(IMAGE) -m pytest -q

bench:
	docker build -t $(IMAGE) . && docker run --rm $(IMAGE) bench

serve:
	docker build -t $(IMAGE) . && docker run --rm -p 8000:8000 $(IMAGE) serve

local-run:
	pip install -r requirements.txt && PYTHONPATH=src python -m yubi_bond demo

local-test:
	pip install -r requirements.txt && python -m pytest -q
