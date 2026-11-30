# croissant-laminate

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24684281.svg)](https://doi.org/10.5281/zenodo.24684281)
[![SWH](https://archive.softwareheritage.org/badge/origin/https://github.com/datagems-eosc/eosc-croissant-laminate/)](https://archive.softwareheritage.org/browse/origin/?origin_url=https://github.com/datagems-eosc/eosc-croissant-laminate)

`laminate` turns a dataset folder, at any depth, and/or a PostgreSQL database into
[Croissant 1.1](https://docs.mlcommons.org/croissant/docs/croissant-spec-1.1.html) metadata, layered with
the [DataGEMS profile extension](https://datagems.eu/ns/), a published vocabulary. The extension adds column
statistics and histograms, document and JSON profiles, and database schema descriptions.

- **Standalone.** It makes no network calls at runtime, calls no LLMs, and uses no external services.
- **Correct, reproducible statistics.** Exact medians and percentiles (t-digest above a per-file memory budget),
  types decided over every value, seeded samples: the same input gives a byte-identical profile.
- **Optional Ray.** One process by default; with the `ray` extra, one task per file or table, locally or on a
  cluster. That helps folders of many medium or large files, not one large file.
- **Privacy switches.** `--no-examples --no-samples` leaves out the values a profile would otherwise copy from the
  data; the HTTP API leaves them out unless its deployer enables them.
- **Valid output.** Every profile declares
  `conformsTo: ["http://mlcommons.org/croissant/1.1", "https://datagems.eu/ns/"]` and is checked with
  [mlcroissant](https://github.com/mlcommons/croissant) when it is installed.

```text
data layers:  dg:  (DataGEMS profile extension)
                ↓ extends
              cr:  (MLCommons Croissant 1.1)
                ↓ extends
              schema.org Dataset
```

**Documentation:** https://datagems-eosc.github.io/eosc-croissant-laminate/ (source in [`docs/`](docs/); build it locally
with `uv sync --group docs --extra api && uv run mkdocs serve`). The
[attribute reference](docs/profile/file-types.md) lists everything a profile holds, per file type.

## Install

```bash
pip install "croissant-laminate[validate] @ git+https://github.com/datagems-eosc/eosc-croissant-laminate"
# extras: validate (mlcroissant checks), ray (Ray executor), api (HTTP API)
```

Python 3.10–3.13. The command is `laminate`, also installed as `croissant-laminate`.

**Related tools.** [Croissant Baker](https://lcp.mit.edu/croissant-baker/) covers far more formats (Parquet, imaging,
genomics, HDF5); laminate is complementary, adding statistics, JSON-structure and document profiles, and PostgreSQL.
Hugging Face, Kaggle, OpenML and Dataverse generate Croissant for data they host.

## Use

```bash
# A folder
laminate bake ./my-dataset -o croissant.jsonld --license CC-BY-4.0 --description "Weather stations"

# A database (password from PGPASSWORD, ~/.pgpass or --db-password-file; never written to the profile)
PGPASSWORD=... laminate bake --db postgresql://reader@db.example.org:5432/weather -o croissant.jsonld

# Both, with metadata from a file (flags override it)
laminate bake ./my-dataset --db timescaledb://reader@db/weather --meta dataset.yaml -o croissant.jsonld

# Leave out values copied from the data (example rows, samples, min/max, histograms, PDF authors)
laminate bake ./my-dataset --no-examples --no-samples -o croissant.jsonld

# Join a Ray cluster (needs the 'ray' extra)
laminate bake /shared/my-dataset --ray-address ray://ray-head:10001 -o croissant.jsonld

# Validate any Croissant file
laminate validate croissant.jsonld
```

`dataset.yaml` holds optional dataset-level fields. The name defaults to the folder or database name,
and the version to `1.0.0`:

```yaml
name: Greek weather stations
description: Hourly observations from 14 stations.
license: CC-BY-4.0
url: https://example.org/stations
cite_as: "Doe J. (2026). Greek weather stations."
version: 1.2.0
date_published: 2026-11-01
keywords: [weather, stations]
in_language: [en]
headline: Hourly station observations
field_of_science: [EARTH_SCIENCES]
country: GR
doi: 10.1234/example
```

Everything runs in one process by default. `--executor ray` (with the `ray` extra) runs one task per file or table on a
local Ray; on a Ray cluster, the folder must be readable at the same path on every node, e.g. on shared storage. Ray
processes listen on the network: use them on a trusted network only.

Problems never fail the run silently: files that can't be parsed, rows left out, files profiled only in part and
unusual encodings are listed on standard error (and in the API's `summary.problems`).

## What is profiled

### Files

Every file is listed as a `cr:FileObject` with its relative path, size, MIME type and SHA-256 of its
content. Every folder that directly holds files is also described as a `cr:FileSet`. Symbolic links that
resolve outside the dataset are not listed.

| Input | Record set | Contents | Loads with mlcroissant |
|---|---|---|---|
| `.csv`, `.tsv` | one per file | Fields with `dataType` (decided over every value); statistics (count, missing, unique, mean, median, sd, variance, min, max, range, p05/p95, 10-bin histogram); 10 seeded sample values per field; first 30 rows as `examples` | yes, for comma- and tab-separated UTF-8 files (tab-separated files are labelled `text/tab-separated-values`). Croissant cannot declare another delimiter or an encoding, so `;`/`\|`-separated and non-UTF-8 files are described but not loadable |
| `.xlsx` | one per non-empty sheet | Same as CSV; each sheet is also a `cr:FileObject` contained in the workbook | no (no Excel reader in Croissant tools) |
| `.json`, `.geojson`, `.jsonl`, `.ndjson` | one per file; fields are JSONPaths | Record path and layout (`jsonShape`), record count, depth, schema consistency, per-type counts (`jsonTypes`), most frequent values (`topValues`), statistics, samples, 3 example records. Streamed, so file size is not limited | yes, when every field has a scalar path (and, for JSON Lines, is a top-level key). mlcroissant loads a record set whole, so one field under an array (`isArray: true`, e.g. `tags[*]`) makes the file's records unloadable, though they are fully described |
| `.pdf` | one per file | Title, author, subject, creator, producer, creation and modification dates, page count. The text layer is not read and no OCR is run | n/a (no fields) |
| `.txt` | one per file | Language, lines, words, characters, paragraphs, average sentence length, Flesch–Kincaid grade | n/a (no fields) |
| anything else, including `.xls`, `.docx`, `.html`, images, archives | none | Listed only | n/a |

### Databases

| | |
|---|---|
| What | A **schema description with sample values**, not column statistics |
| Engines | PostgreSQL and TimescaleDB (hypertables are described as plain tables) |
| Scope | Base tables of the `public` schema (partitioned tables through their parent). Views, materialized views, partitions and other schemas' tables are reported, not described |
| Per table | A `cr:FileObject` contained in the database's node, and a record set whose fields have `dataType` (PostgreSQL types mapped to `sc:` types), up to 3 distinct sample values (the smallest among the first 1000 rows; JSON text for `jsonb` and arrays), and the first 30 rows as `examples`, in primary-key order when there is one |
| Database node | Typed `["cr:FileObject", "dg:DatabaseConnection"]`. `contentUrl` is `postgresql://host:port/db`, without user or password. `sha256` is computed over the canonical JSON of the introspected schema (tables, columns, types, keys), so it changes when the schema changes |
| Not supported | Other schemas, column statistics, row counts, primary and foreign keys in the output, views as such |
| Safety | Read-only sessions (`default_transaction_read_only`), a per-statement timeout (`--statement-timeout`, default 30 s). Use a read-only database user |

## Profiles contain values from your data

By default a profile is not anonymous. It copies data values:

- sample values and the first rows of tables (`sample`, `examples`);
- the most frequent JSON values (`topValues`);
- min, max, median, percentiles and histograms;
- PDF author and title metadata;
- file, table and column names.

`--no-examples --no-samples` removes all but the names (and leaves out the mean of columns with fewer than 5 values).
Through the HTTP API these values are **off by default**. If the data is personal or confidential, use the switches,
or treat the profile like the data.

## HTTP API (optional)

```bash
pip install "croissant-laminate[api,validate] @ git+https://github.com/datagems-eosc/eosc-croissant-laminate"
laminate serve                       # 127.0.0.1:8000; no authentication
```

```bash
# Upload a folder: one part per file, named by its path relative to the dataset root
curl -F "files=@data/stations.csv;filename=stations.csv" \
     -F "files=@data/raw/readings.jsonl;filename=raw/readings.jsonl" \
     -F 'metadata={"name": "Stations", "license": "CC0-1.0"}' \
     http://127.0.0.1:8000/jobs                       # → {"id": "...", "status": "queued", ...}
curl http://127.0.0.1:8000/jobs/<id>                  # status, problems, validation result
curl http://127.0.0.1:8000/jobs/<id>/croissant        # the profile (application/ld+json)
curl -X DELETE http://127.0.0.1:8000/jobs/<id>
```

Instead of uploading, a client can send `path=<folder under LAMINATE_DATA_ROOT>`, and/or
`databases=[{"uri": "postgresql://user@host/db", "password_secret": "<file in LAMINATE_DB_SECRETS_DIR>"}]`
for hosts in `LAMINATE_DB_ALLOWED_HOSTS`. Passwords are never accepted in requests. Uploaded files are
deleted when the job ends, and results when they expire. Interactive docs are at `/docs`.

| Variable | Default | |
|---|---|---|
| `LAMINATE_SCRATCH_DIR` | system temp dir | Job folders (uploads and results) |
| `LAMINATE_MAX_UPLOAD_BYTES` | `2147483648` | Per job |
| `LAMINATE_MAX_FILES` | `10000` | Per job |
| `LAMINATE_MAX_DEPTH` | `16` | Folder levels |
| `LAMINATE_JOB_TIMEOUT` | `7200` s | The job's process is stopped after this |
| `LAMINATE_MAX_CONCURRENT_JOBS` | `4` | Further requests get HTTP 429 |
| `LAMINATE_RESULT_TTL` | `86400` s | Results are deleted after this |
| `LAMINATE_DATA_ROOT` | unset (off) | Enables `path=` for folders under it |
| `LAMINATE_DB_ALLOWED_HOSTS` | unset (off) | Comma-separated hosts; enables `databases=` |
| `LAMINATE_DB_SECRETS_DIR` | unset | Folder of password files named by `password_secret` |
| `LAMINATE_DB_STATEMENT_TIMEOUT` | `30` s | Per query |
| `LAMINATE_DB_MAX_TABLES` | `500` | Per database |
| `LAMINATE_EXAMPLES` | `off` | `on` includes example rows in API profiles |
| `LAMINATE_SAMPLES` | `off` | `on` includes samples and value statistics (min/max, median, percentiles, histograms) |
| `LAMINATE_RAY_ADDRESS` | unset | Ray cluster for jobs (needs the `ray` extra). Unset: jobs run in their own process |
| `LAMINATE_EXECUTOR` | `ray` if an address is set, else `serial` | |

## Containers and a Ray cluster

The full image (~0.8 GB) serves every role: the CLI, the API, and the Ray head and workers. The slim image
(~0.55 GB) has no Ray.

```bash
docker pull ghcr.io/datagems-eosc/eosc-croissant-laminate:slim   # released images: :<version>, :<version>-slim
docker build -t laminate:local .
docker build -t laminate:local-slim --build-arg EXTRAS="--extra api --extra validate" .
docker run --rm -v "$PWD/data:/data/shared:ro" laminate:local-slim bake /data/shared

# Ray head + 2 workers + API on 127.0.0.1:8000 (shared "jobs" volume on every node)
docker compose -f docker/compose.yaml up --build --scale ray-worker=2
```

## EOSC EU Node

[`recipes/tosca/laminate-vm.yaml`](recipes/tosca/laminate-vm.yaml) is the EOSC recipe: a TOSCA template for the EU
Node Tools Hub (or the EGI Infrastructure Manager) that deploys laminate on a VM of your own, with only SSH open.
See [EOSC EU Node](https://datagems-eosc.github.io/eosc-croissant-laminate/latest/eosc/).

## Python

```python
from croissant_laminate import DatasetMetadata, bake
from croissant_laminate.handlers.postgres import DatabaseSource
from croissant_laminate.runner import RayRunner

runner = RayRunner()                       # 'ray' extra; RayRunner(address="ray://head:10001"); default is serial
result = bake("my-dataset", databases=[DatabaseSource("postgresql://reader@db/weather")],
              metadata=DatasetMetadata(license="CC-BY-4.0"), runner=runner)
runner.close()
result.profile          # the JSON-LD document
result.problems         # files or tables that could not be profiled, with the reason
```

## Development

```bash
uv sync --group dev --extra api --extra validate --extra ray
uv run pytest

# PostgreSQL tests: a disposable database with tests/postgres_fixture.sql loaded
docker run -d --name laminate-pg -e POSTGRES_PASSWORD=pw -e POSTGRES_DB=weather -p 127.0.0.1:55432:5432 postgres:16-alpine
docker exec -i laminate-pg psql -U postgres -d weather < tests/postgres_fixture.sql
LAMINATE_TEST_PG_URI=postgresql://reader@127.0.0.1:55432/weather PGPASSWORD=readerpw uv run pytest

# Docs: regenerate the profile excerpts after changing the output, then build (strict)
uv run --extra api python docs/examples/generate.py
uv sync --group docs --extra api && uv run mkdocs build
```

laminate's profiling code comes from the [DataGEMS dataset profiler](https://github.com/datagems-eosc/dg-dataset-profiler).
The LLM-based enrichments of the DataGEMS platform (semantic types, summaries, keywords, data-quality
detection) are not part of laminate.

## Citation and support

Cite laminate as [doi:10.5281/zenodo.24684281](https://doi.org/10.5281/zenodo.24684281) (all versions; each
release also has its own DOI on that Zenodo page), or use [`CITATION.cff`](CITATION.cff) (GitHub's "Cite this
repository"). The source code of each release is archived at
[Software Heritage](https://archive.softwareheritage.org/browse/origin/?origin_url=https://github.com/datagems-eosc/eosc-croissant-laminate)
(0.3.0: `swh:1:dir:e4148a67397eba5cf9eb73dde22071ff464ce4dc`). Support is best effort through GitHub issues; see [`SUPPORT.md`](SUPPORT.md) and
[`SECURITY.md`](SECURITY.md).

## License, notices and funding

MIT; see [LICENSE](LICENSE). Third-party packages keep their own licences: see
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md). The full disclaimer is in [NOTICE](NOTICE).

laminate is developed in the DataGEMS project, which has received funding from the European Union's Horizon Europe
research and innovation programme under grant agreement No 101188416. Views and opinions expressed are those of the
authors only and do not necessarily reflect those of the European Union or the European Commission. Neither the
European Union nor the granting authority can be held responsible for them.

laminate is provided "as is": you install and run it yourself, and neither DataGEMS nor its partners operate it as a
service. Its statistics and file handlers are derived from the
[DataGEMS dataset profiler](https://github.com/datagems-eosc/dg-dataset-profiler) (MIT). It has no run-time dependency
on any DataGEMS package or service.
