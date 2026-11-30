# Contributing

Issues and pull requests are welcome on [datagems-eosc/eosc-croissant-laminate](https://github.com/datagems-eosc/eosc-croissant-laminate).

## Set up

```bash
uv sync --group dev --group docs --extra api --extra validate --extra ray
uv run pytest
```

PostgreSQL tests need a disposable database; see [docs/development.md](docs/development.md).

## Rules for changes

- **The output format is the product.** Profiles must stay valid Croissant 1.1 (`laminate validate`: 0 errors), and
  every `dg:` term must be declared, and not deprecated, in the vocabulary (`tests/test_vocabulary.py`).
- **Statistics and type rules are shared with the DataGEMS dataset profiler.** Change them in both, and keep the golden
  tests (`tests/test_statistics_golden.py`, `tests/test_types_and_problems.py`) passing.
- **Record every output change** in `CHANGELOG.md` under "Output changes", with before and after.
- **No network calls at runtime, no LLMs.**
- Regenerate the documentation excerpts when the output changes: `uv run --extra api python docs/examples/generate.py`.
