# Contributing to KaasLens

Use invented examples throughout. [Report vulnerabilities privately](SECURITY.md). Check [the roadmap](roadmap.md), [accepted decisions](docs/adr.md) and [repository guide](AGENTS.md) before starting. For a new bank layout follow [the fixture guide](docs/bank-formats.md).

## First change

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/). Fork the project and clone your fork. From the clone, run these commands.

```sh
git switch -c fix/example
uv python install 3.14
uv sync --locked
uv run pre-commit install
uv run --locked python -m app --port 8765
```

Open [the local app](http://127.0.0.1:8765). Upload `tests/fixtures/axis_reversed_columns.csv`, inspect the debit and credit mapping and confirm the report. Try a search and CSV download. Close the server with Ctrl+C. Keep experiments in this clean clone or set `KAASLENS_DATA_DIR` to a new empty folder you control. Never run deletion or retention checks in your everyday profile.

## Before submitting

1. Add a regression test. For every app change, increment the project version (patch by default), run `uv lock` and include both metadata files. Keep the roadmap task ID, acceptance criteria, results and any new decisions current.
2. Format the Python, JavaScript, HTML and CSS files you touched. Skip the Jinja report template. Use the commands below with your own paths.
3. Run both test suites. Exercise the affected UI with synthetic statements, including errors, console output, reopening, Private cleanup and affected offline exports. On Windows, use the existing virtual environment executables for pytest, Ruff and mypy as described in AGENTS.md.
4. Stage only intended source files. Inspect `git diff --cached` privately. Run the index check. The first hook run can download Node and Prettier. Review and re-stage any formatting changes.
5. Commit on your branch and open a pull request to main. Include the task ID, user impact, checks performed and any gaps. Use only synthetic screenshots and examples. Never publish a suspect commit to see whether CI catches it.

```sh
uv run --locked ruff format app/const.py
uv run --locked pre-commit run prettier --files app/templates/js/report.js
uv run --locked pytest
uv run --locked --group browser playwright install --only-shell chromium
uv run --locked --group browser pytest tests/browser
uv run --locked ruff check .
uv run --locked mypy
uv lock --check
uv pip check
uv run --locked python scripts/check_privacy.py
```

For launcher tests, set `KAASLENS_DATA_DIR` to an isolated directory before starting `uv run --locked --no-dev python -m app --open` or `Start KaasLens.bat`. Follow the [source release checks](docs/releasing.md). Contributions are covered by [Apache 2.0](LICENSE). Include applicable third-party notices and only submit material you can license.

## What CI runs

For Markdown edits and JPG or PNG screenshots under `docs/`, check the affected links, examples and images and run the sensitive-file check. You can skip the local application suites for these edits alone.

On pull requests and pushes to `main`, the `changes` job scans tracked files for sensitive data and checks the entire diff, including both sides of renames.

| Changes | Checks after the privacy scan |
| --- | --- |
| Only `*.md` anywhere or `*.jpg` and `*.png` under `docs/` | None |
| Other changes, including ordinary application and browser code | Ubuntu runs dependency checks, Ruff, mypy, pytest, the Makefile test and Chromium workflows |
| Windows scripts, launcher, profile or PDF worker code, relevant tests, workflow or dependency changes | Ubuntu runs the full suite and Windows checks the batch launcher, profile location, server lifecycle and PDF worker in parallel |
| Release rehearsals, publication or an unavailable comparison | Both platforms |

The required `test` status checks that every selected job passed. GitHub skips it when the privacy scan succeeds and the diff contains only documentation. See [Checks](.github/workflows/checks.yml) for the exact paths. Update the Windows selection when adding platform-specific behavior.
