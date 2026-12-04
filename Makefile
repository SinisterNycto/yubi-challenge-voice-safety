.PHONY: test bench run image

export PYTHONPATH := src

test:
	python -m pytest -q

bench:
	python -m yubi_safety bench --n 100000 --seed 2 --policy policy/collection_v1.json --out out/bench.json

image:
	docker build -t yubi-voice-safety .

run: image
	docker run --rm -v $(PWD)/out:/out yubi-voice-safety
