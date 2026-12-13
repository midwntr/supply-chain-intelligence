.PHONY: test eval demo generate etl forecast risk serve clean

test:
	python3 -m unittest discover -s tests -v

eval:
	python3 evals/run_evals.py

demo:
	python3 -m supply_chain.cli demo

generate:
	python3 -m supply_chain.cli generate

etl:
	python3 -m supply_chain.cli etl

forecast:
	python3 -m supply_chain.cli forecast

risk:
	python3 -m supply_chain.cli risk

serve:
	python3 -m supply_chain.cli serve

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf data
