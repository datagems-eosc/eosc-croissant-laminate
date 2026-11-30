# Getting started

## Install

laminate needs Python 3.10 to 3.13.

```bash
pip install "croissant-laminate[validate] @ git+https://github.com/datagems-eosc/eosc-croissant-laminate"
```

| Extra | Adds |
|---|---|
| `validate` | [mlcroissant](https://github.com/mlcommons/croissant), to check every profile against Croissant 1.1. Recommended |
| `ray` | [Ray](https://www.ray.io/), to run one task per file or table, locally or on a cluster ([Scaling with Ray](ray.md)) |
| `api` | The optional HTTP API (`laminate serve`) |

The command is `laminate`, also installed as `croissant-laminate` (PyPI's unrelated `laminate` package installs a
command of the same name).

Prefer a container? See [Deployment](deployment.md): `docker run … laminate:local bake /data`.

## Profile a folder

```bash
laminate bake ./my-dataset -o croissant.jsonld
```

laminate walks the folder at any depth, lists every file, and profiles the ones it can read
([which ones](profile/file-types.md)). It prints a short summary to standard error, with anything worth knowing:

```text
laminate: 9 files listed, 7 profiled, 0 tables profiled
  rows left out: stations.csv: 2 malformed rows with more fields than the header were left out (lines 4, 10)
  note: survey.xlsx#Empty: empty sheet, not profiled
laminate: Croissant validation: 0 errors, 0 warnings
```

The work runs in one process. For folders of many medium or large files, install the `ray` extra and add
`--executor ray` ([Scaling with Ray](ray.md)).

## Describe the dataset

Croissant recommends a licence, a citation and a publication date. Give them as flags:

```bash
laminate bake ./my-dataset -o croissant.jsonld \
  --name "Example weather stations" \
  --description "Hourly observations from 40 weather stations." \
  --license CC-BY-4.0 \
  --cite-as "Example Weather Service (2026). Example weather stations." \
  --date-published 2026-11-01
```

or keep them in a `dataset.yaml` next to the data and pass `--meta dataset.yaml` (flags override the file):

```yaml
name: Example weather stations
description: Hourly observations from 40 weather stations.
license: CC-BY-4.0
url: https://example.org/weather
cite_as: "Example Weather Service (2026). Example weather stations."
version: 1.2.0
date_published: 2026-11-01
keywords: [weather, stations]
in_language: [en]
headline: Hourly station observations
field_of_science: [EARTH_SCIENCES]
country: GR
doi: 10.1234/example
```

Every field is optional. The name defaults to the folder's (or the database's) name and the version to
`1.0.0`. Unknown fields are rejected, so typos don't pass silently.

## Add a database

```bash
PGPASSWORD=... laminate bake ./my-dataset \
  --db postgresql://reader@db.example.org:5432/weather -o croissant.jsonld
```

The folder and the database end up in one profile. See [Databases](databases.md).

## Check the result

```bash
laminate validate croissant.jsonld
```

```text
croissant.jsonld: 0 errors, 0 warnings
```

`laminate bake` already does this when mlcroissant is installed (`--validate auto`). A complete example
profile, made from the small dataset used throughout these docs, is
[examples/weather.jsonld](examples/weather.jsonld).

## Next

- [Attributes by file type](profile/file-types.md): what is in the profile.
- [Command line](cli.md): every option.
- [Data handling and privacy](data-handling.md): profiles contain values from your data.
