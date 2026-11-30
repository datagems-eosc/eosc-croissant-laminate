# Changelog

All notable changes. Versions follow [semantic versioning](https://semver.org/). Changes to what a profile
contains are listed under **Output changes**, with before and after, because other tools read profiles.

## 0.3.0 (30/11/2026): first release with published images

The first release meant for use: public, scanned container images, release files, a Zenodo DOI, and the EOSC
recipe. No output changes: profiles are the same as with 0.2.0.

### Other changes

- Container images are public on `ghcr.io/datagems-eosc/eosc-croissant-laminate` (`0.3.0`, `latest`, `0.3.0-slim`,
  `slim`). Each was scanned with Trivy before it was pushed (no fixable critical vulnerabilities), and its SPDX SBOM
  is attached to the GitHub release.
- The GitHub release carries the wheel, the sdist, both SBOMs and the TOSCA recipe.
- EOSC recipe: the defaults are now 2 vCPU and 8 GB RAM, which fit the EU Node's "Small" VM environment; the "EOSC EU
  Node" page explains how to reserve resources, deploy and clean up.
- Release workflow: no longer fails on the image build-record artifacts, and adds its files to a release that was
  already created in the GitHub UI instead of failing.

## 0.2.0 (30/11/2026): correctness, privacy and hygiene

Responds to an independent review of 0.1.0. 0.2.0 is meant as the first public release.

### Output changes

| What | 0.1.0 | 0.2.0 |
|---|---|---|
| `median`, `percentile05`, `percentile95` | Interpolated in a 10-bin histogram: on skewed data off by orders of magnitude (median 50,011 for data whose median is 1) | Exact while a file holds at most 20 million numeric values; above that, t-digest estimates (noted in the run's problems) |
| `variance`, `standardDeviation` | Naive formula: 0 for values near 1e9 with spread 1 | Chan's parallel algorithm: exact to floating-point precision |
| `uniqueCount` | Capped at 100,000 without saying so; a lower bound beyond | Exact (64-bit hashes) within a per-file budget; **left out** when it can't be exact |
| `dataType` (CSV, Excel) | From 3 random values: could change between runs; `01234` typed `sc:Integer` | The first of Boolean, Integer, Float, Date, DateTime that **every** value matches, else Text. `01234` → `sc:Text`; `0`/`1` → `sc:Integer`; ISO date-times → `sc:DateTime` |
| `dataType` (JSON strings) | Date/DateTime from a random sample | Date (DateTime) when every string is an ISO date (date-time) |
| `sample` | Random, unseeded | Seeded from the file's content hash and the column: the same file gives the same sample. CSV samples keep the original strings of text columns (`"01234"`) |
| `examples` (CSV, Excel) | pandas values (`01234` → `1234`, integers with gaps → floats) | The original values converted to the column's type (`"01234"`, `1`, `true`) |
| `generatedAt` | Per column, the moment it was computed | One timestamp per run; honours `SOURCE_DATE_EPOCH` |
| Boolean columns | `median` interpolated | `median` is the majority value (a tie gives 0) |
| JSON files that can't be parsed | A record set with no fields and `recordCount: 0` | No record set; the file is listed and the run reports it (`failed`) |
| `encodingFormat` of tab-separated files | `text/csv` | `text/tab-separated-values` (`.tsv` files are now profiled too) |
| `encodingFormat` of compressed files | The inner type (`data.csv.gz` → `text/csv`) | The compression (`application/gzip`, `application/x-bzip2`, `application/x-xz`) |
| Database tables | Every table and view of `public`, partitions twice | Base tables and partitioned tables only; views, materialized views, foreign tables and partitions are reported, not profiled |
| Database samples and examples | Arbitrary rows; `jsonb`/array samples as Python reprs (`{'k': 1}`) | Rows in primary-key order when there is one; `jsonb`/array samples as JSON (`{"k": 1}`); `json` columns now get samples |
| `--no-examples`, `--no-samples` | – | New switches (CLI, API, Python) that leave out values copied from the data |

### API changes

- `summary.not_profiled` (`[{item, reason}]`) is replaced by `summary.problems` (`[{item, kind, message}]`, `kind` one of
  `failed`, `partial`, `skipped`, `info`).
- **Values copied from the data are off by default**: set `LAMINATE_EXAMPLES=on` and `LAMINATE_SAMPLES=on` to include
  them. Requests can turn them off (`examples=false`, `samples=false`) but not on. `summary.values` says what applied.
- Limits are enforced before the upload is read (request body size), and uploads of more than 1,000 files work up to
  `LAMINATE_MAX_FILES`. Over a limit is always `413`.
- Uploads are spooled on the scratch volume (`$LAMINATE_SCRATCH_DIR/tmp`), not the system temporary directory.
- Job folders left by an earlier process are removed at start-up.

### Other changes

- **Ray is optional**: `pip install 'croissant-laminate[ray]'`. The default executor is `serial`. Ray's usage reporting is
  disabled.
- Malformed CSV rows are counted and reported (rows with too many fields are left out, short rows are padded), as are
  partly invalid JSON files, non-UTF-8 files, duplicate column names and skipped database objects.
- A second command name, `croissant-laminate`, for installations where PyPI's unrelated `laminate` is also present.
- Container: a multi-stage build (811 MB, was 1.41 GB) and a `slim` variant without Ray (551 MB).
- New dependency: `fastdigest` (t-digest), pinned to 0.14.x so estimates don't change silently.
- CI (tests on Python 3.10 and 3.13 with PostgreSQL 16, a run without Ray, docs, image builds with Trivy scans,
  nightly wide-file memory tests), Renovate, `SECURITY.md`, `CONTRIBUTING.md`.
- Licence clearance:
  - `NOTICE` carries the disclaimer: EU funding, no warranty and no service, what comes from DataGEMS (the
    profiler's MIT notice is included), and the main third-party licences.
  - `THIRD_PARTY_LICENSES.md` lists every shipped package and bundled native library, with their licence texts. It is
    generated by `scripts/third_party_licenses.py`; a CI job fails when it is stale or a licence isn't allowed.
  - The image ships `LICENSE`, `NOTICE` and `THIRD_PARTY_LICENSES.md` in `/usr/share/doc/laminate/`.
- EOSC recipe: `recipes/tosca/laminate-vm.yaml` deploys laminate on a VM from the EU Node Tools Hub or the EGI
  Infrastructure Manager (SSH only; a `laminate` command; the API optional, on localhost). Documented in
  "EOSC EU Node".
- Releases: a `v*` tag publishes the images on `ghcr.io/datagems-eosc/eosc-croissant-laminate` (scanned, with SPDX
  SBOMs) and a GitHub release with the wheel, the SBOMs and the recipe; Zenodo archives it with a DOI.
- `CITATION.cff`, `codemeta.json`, `.zenodo.json`, `SUPPORT.md` and a support and maintenance policy with a
  deprecation rule for after the project; `SECURITY.md` names a security contact.
- The repository is `datagems-eosc/eosc-croissant-laminate`.

## 0.1.0

First version: folders and PostgreSQL/TimescaleDB databases to Croissant 1.1 with the DataGEMS extension, CLI, HTTP
API, Ray executor.
