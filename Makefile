.PHONY: demo test lint fmt run

demo:
	uv run loom --demo --speed 8

test:
	uv run pytest -q

lint:
	uv run ruff check loom tests

fmt:
	uv run ruff format loom tests

run:
	uv run loom --demo
