.PHONY: run help

run:
	@test -f pyproject.toml && test -f uv.lock && test -f app/__main__.py || { \
		echo "Extract the entire KaasLens ZIP into a writable folder and run make there." >&2; exit 1; }
	@command -v uv >/dev/null 2>&1 || { \
		echo "Install uv from https://docs.astral.sh/uv/getting-started/installation/ and reopen Terminal." >&2; exit 1; }
	@echo "Starting KaasLens. The first run may download Python and dependencies."
	@uv run --locked --no-dev python -m app --open

help:
	@echo "make run   Open KaasLens in your default browser (also the default for make)."
	@echo "           Keep Terminal open. Press Ctrl+C here to stop KaasLens."
