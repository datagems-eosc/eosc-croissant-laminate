# Development

## Set up

```bash
git clone https://github.com/datagems-eosc/eosc-croissant-laminate && cd eosc-croissant-laminate
uv sync --group dev --extra api --extra validate --extra ray
uv run laminate --version
```

## Layout

```text
src/croissant_laminate/
├── cli.py            laminate bake | validate | serve
├── bake.py           the pipeline: scan → tasks → one profile
├── scan.py           walks the folder into FileObjects and FileSets
├── tasks.py          the units of work: profile one file, one table
├── runner.py         SerialRunner and RayRunner
├── handlers/         one module per input type
│   ├── tabular.py        CSV and Excel
│   ├── json_records.py   JSON and JSON Lines
│   ├── documents.py      PDF and text
│   └── postgres.py       PostgreSQL and TimescaleDB
├── statistics.py     streaming statistics, type rules, seeded samples, memory budgets
├── context.py        the embedded JSON-LD context and conformsTo
├── ids.py            deterministic @ids
├── metadata.py       dataset-level metadata (dataset.yaml)
├── validate.py       mlcroissant checks
└── api.py            the optional HTTP API
```

A **handler** takes a file's path, its path relative to the dataset root, its `FileObject` id and the SHA-256 of its
content (which seeds its samples). It returns record sets, any extra distribution nodes, the problems it met, and a
corrected MIME type when the content shows the extension's is wrong. `handlers/__init__.py` maps extensions to
handlers.

The statistics and type rules in `statistics.py` are **shared with the DataGEMS dataset profiler** (same constants,
same regexes, same decisions), so both producers give the same values for the same column. Change them in both.

## Tests

```bash
uv run pytest
```

The suite profiles a sample folder with every supported type, nested folders and edge cases (a broken JSON
file, an empty sheet, a link pointing outside the dataset), validates the result and loads records through
mlcroissant. Among the other test files:

| File | Checks |
|---|---|
| `test_statistics_golden.py` | Exact medians, percentiles, variance and unique counts on the cases that used to be wrong; the t-digest above the budget; the boolean tie rule; the seeded reservoir |
| `test_types_and_problems.py` | The type rules, byte-identical output, malformed-row counts, JSON failures, MIME labels, the privacy switches |
| `test_vocabulary.py` | Every emitted `dg:` term is declared and not deprecated in `tests/data/datagems-vocabulary.ttl` (the 1.0.0 draft). `LAMINATE_CHECK_LIVE_VOCABULARY=1` also checks the published copy |
| `test_api.py` | Uploads, limits (413 before reading), privacy defaults and their precedence, the OpenAPI schema |
| `test_memory_wide.py` | Peak memory on 300-column files. Marked `slow`: run with `uv run pytest -m slow` (nightly in CI) |

Tests marked `ray` start a local Ray instance and need the `ray` extra.

The PostgreSQL tests need a disposable database:

```bash
docker run -d --name laminate-pg -e POSTGRES_PASSWORD=pw -e POSTGRES_DB=weather \
  -p 127.0.0.1:55432:5432 postgres:16-alpine
docker exec -i laminate-pg psql -U postgres -d weather < tests/postgres_fixture.sql
LAMINATE_TEST_PG_URI=postgresql://reader@127.0.0.1:55432/weather PGPASSWORD=readerpw uv run pytest
docker rm -f laminate-pg
```

## Documentation

The docs are built with [MkDocs](https://www.mkdocs.org/) and the Material theme, versioned with
[mike](https://github.com/jimporter/mike), like the other DataGEMS components.

```bash
uv sync --group docs --extra api
uv run mkdocs serve           # http://127.0.0.1:8000, reloads on change
uv run mkdocs build           # strict: broken links and missing snippets fail the build
```

Every JSON excerpt in the docs is generated, so the docs show what laminate really emits. After changing the
output, regenerate them (and the OpenAPI document) and commit the result:

```bash
uv run --extra api python docs/examples/generate.py
# with the PostgreSQL test database above, to refresh the database excerpts too:
LAMINATE_DOCS_PG_URI=postgresql://reader@127.0.0.1:55432/weather PGPASSWORD=readerpw \
  uv run --extra api python docs/examples/generate.py
```

Published versions are deployed to GitHub Pages with the "Deploy docs" workflow, which runs
`mike deploy --push --update-aliases <version> latest`.

## Changing the output

The profile format is the product: other tools read it. Before changing what laminate emits:

- keep it **valid Croissant 1.1**: `laminate validate` must report 0 errors;
- only emit `dg:` terms that are declared, and not deprecated, in the [vocabulary](https://datagems.eu/ns/)
  (`test_vocabulary.py` checks it), and keep `context.py` in line with the published `context.jsonld`;
- record the change in `CHANGELOG.md` under "Output changes", with before and after;
- update [Attributes by file type](profile/file-types.md) and regenerate the excerpts.

## Licences

`THIRD_PARTY_LICENSES.md` lists every package the full image ships, the native libraries their wheels bundle, and
their licence texts. Regenerate it whenever `uv.lock` changes, on CPython 3.12 and Linux x86_64 (the image's
platform):

```bash
uv sync --extra api --extra validate --extra ray --group dev
uv run python scripts/third_party_licenses.py           # writes the file
uv run python scripts/third_party_licenses.py --check   # what CI runs
```

The check fails when the file is out of date, or when a package or bundled library has a licence that isn't on the
allowed list: permissive licences, the weak-copyleft LGPL and MPL-2.0, and GPL with the GCC runtime exception. A
package whose metadata declares no licence needs an entry in `OVERRIDES`, checked against its upstream repository;
a new bundled library needs one in `BUNDLED`. Renovate's lock updates will fail the check until the file is
regenerated: that is intended, so every new dependency is looked at.

## Releasing

1. Set the version in `pyproject.toml`, `CITATION.cff` (`version`, and `date-released`), `codemeta.json`, and in
   `recipes/tosca/laminate-vm.yaml` (`template_version`, the `laminate_version` default and the tag in the
   playbook URL) and `recipes/tosca/laminate.yml`. Turn the CHANGELOG's "unreleased" heading into `## X.Y.Z (date)`.
2. Merge, then tag and push: `git tag vX.Y.Z && git push origin vX.Y.Z`.
3. The Release workflow checks that every version matches, builds, scans and pushes both images, and publishes the
   GitHub release; Zenodo then archives it and mints a DOI.
4. Publish the docs for the version (Deploy docs workflow) and update the Tools Hub entry to the new template.
5. Ask Software Heritage to archive the release ("Save code now", https://archive.softwareheritage.org/save/) and
   put the new `swh:1:dir:` identifier in `CITATION.cff`, `codemeta.json` and the README.

## Benchmarks

```bash
uv run --extra ray --extra validate python bench/bench.py FOLDER --per-dataset --out results.json
```

profiles `FOLDER` as one dataset serially and with Ray at 4 and 8 CPUs, and with `--per-dataset` each subfolder on its
own, validated. The numbers on [Performance](performance.md) come from it.
