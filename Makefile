.PHONY: install test run clean

install:
	pip install -e .

test:
	pytest tests/

run:
	streamlit run app/main.py

clean:
	rm -rf __pycache__ .pytest_cache
