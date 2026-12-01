# Contributing

## Setup

1. Install Python 3.12 or newer.
2. Run `python3 -m venv .venv` and `source .venv/bin/activate`.
3. Run `pip install -e ".[dev]"`.
4. Run `cp .env.example .env` and fill in your values.
5. Run `uvicorn order_updates.main:app --reload --port 8000`.

## Checks

Run these before you open a pull request. CI runs the same steps.

```bash
ruff check .
ruff format --check .
mypy order_updates
python scripts/lint_prose.py
pytest
pip-audit
```

`pytest` runs on SQLite. To run the same tests on Postgres, start a database and set `TEST_DATABASE_URL`, for example `TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/orders_test pytest`. The tests drop and recreate the app tables in that database.

The prose check fails on dashes, stock marketing words, "not just X but Y" phrasing, placeholder names and bold-label bullets. It is a local pattern check and not a statistical AI detector, so it catches the habits that make text read as machine-written. Add `lint-prose: ignore` to a line that has to stay as it is.

## Pull requests

- Make one change per pull request.
- Explain why the change is needed, not only what it does.
- Keep the existing style: typed Python that passes `mypy --strict`, no comments unless they are needed, and plain wording in docs and UI text.

## Reporting security issues

Open a private security advisory on GitHub. Do not file a public issue that contains credentials or phone numbers.
