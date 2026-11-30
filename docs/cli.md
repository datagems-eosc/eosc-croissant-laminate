# Command line

```text
laminate [--version] {bake,validate,serve} ...
```

The same command is installed as `croissant-laminate`, for systems where PyPI's unrelated `laminate` package also
installs a `laminate` command.

## `laminate bake`

Profiles a folder, one or more databases, or both, into one Croissant document.

```text
laminate bake [folder] [--db URI ...] [options]
```

### Inputs and output

| Option | Default | |
|---|---|---|
| `folder` | — | The dataset folder. Walked at any depth |
| `--db URI` | — | A database to profile: `postgresql://user@host:5432/name` or `timescaledb://…`. Repeatable |
| `--db-password-file FILE` | — | File holding the database password. Alternatives: `PGPASSWORD`, `~/.pgpass` |
| `--statement-timeout SECONDS` | `30` | Per-query timeout on the database |
| `-o`, `--output FILE` | standard output | Where to write the profile |
| `--indent N` | `2` | JSON indentation; `0` writes one line |
| `-v`, `--verbose` | off | Log progress (to standard error) |

At least a folder or one `--db` is required.

### Values copied from the data

By default a profile contains values from the data: example rows, sample values, min and max, and more
([full list](data-handling.md#the-profile-contains-values-from-your-data)). For sensitive data, leave them out:

| Option | Leaves out |
|---|---|
| `--no-examples` | `examples` (the first rows of every table and JSON file) |
| `--no-samples` | every field's `sample`; the statistics `min`, `max`, `range`, `median`, `percentile05`, `percentile95`, `histogram` and `topValues`; PDF `dg:title`, `dg:author`, `dg:subject`, `dg:creator` and `dg:producer`. Columns with fewer than 5 values also lose `mean`, `standardDeviation` and `variance` |

What stays: names, sizes, hashes, types, counts, `uniqueCount`, `mean`, `standardDeviation`, `variance`, `jsonTypes`,
and the text and JSON structure measures.

### Dataset metadata

These set the dataset-level properties. They override the values of `--meta`.

| Option | Profile property |
|---|---|
| `--meta FILE` | A YAML file with any of the fields below ([format](getting-started.md#describe-the-dataset)) |
| `--name` | `name` (default: the folder or database name) |
| `--description` | `description` |
| `--license` | `license`: an SPDX id such as `CC-BY-4.0`, or a licence URL |
| `--url` | `url`: the dataset's landing page |
| `--cite-as` | `citeAs` |
| `--dataset-version` | `version`, `MAJOR.MINOR.PATCH` (default `1.0.0`) |
| `--date-published` | `datePublished` |
| `--headline` | `headline` |
| `--keyword` | `keywords` (repeatable) |
| `--language` | `inLanguage` (repeatable) |
| `--field-of-science` | `dg:fieldOfScience` (repeatable) |
| `--country` | `dg:country` |
| `--doi` | `dg:doi` |

### Execution

| Option | Default | |
|---|---|---|
| `--executor serial\|ray` | `serial` | `serial`: everything in this process. `ray`: one parallel task per file or table; needs the `ray` extra |
| `--ray-address ADDRESS` | — | Join a Ray cluster (`ray://head:10001`, or `auto` on a cluster node) instead of starting a local Ray. Implies `--executor ray` |
| `--num-cpus N` | all cores | CPUs for a local Ray instance |
| `--validate auto\|always\|never` | `auto` | Check the profile with mlcroissant. `auto`: when mlcroissant is installed. `always`: fail if it isn't |

See [Scaling with Ray](ray.md). Set `SOURCE_DATE_EPOCH` (seconds since 1970) to fix the profile's `generatedAt`
timestamps, for byte-identical output.

### Messages and exit codes

The profile goes to the output; everything else goes to standard error. Problems are listed worst first:

```text
laminate: 9 files listed, 7 profiled, 1 tables profiled
  not profiled: broken.json: not valid JSON: parse error: premature EOF
  profiled in part: data.jsonl: 2 lines are not valid JSON and were left out: Expecting value: line 1 column 1
  rows left out: stations.csv: 2 malformed rows with more fields than the header were left out (lines 4, 10)
  note: latin.csv: encoded as cp1252: profiled, but Croissant readers such as mlcroissant read UTF-8 only
laminate: Croissant validation: 0 errors, 2 warnings
  warning: Property "https://schema.org/datePublished" is recommended, but does not exist.
```

| Label | Kind | Meaning |
|---|---|---|
| `not profiled` | `failed` | The file or table has no record set (it stays listed in the distribution) |
| `profiled in part` | `partial` | Profiled up to an error |
| `rows left out` | `skipped` | Some rows could not be read and are not counted |
| `note` | `info` | Worth knowing; nothing was lost (padded rows, encodings, skipped views, estimated quantiles…) |

A file or table that fails does not fail the run.

| Exit code | Meaning |
|---|---|
| `0` | Profile written; no validation errors (warnings allowed) |
| `1` | Profile written, but validation found errors |
| `2` | Usage or input error (no input, folder missing, database unreachable, bad metadata, Ray not installed) |

## `laminate validate`

```text
laminate validate FILE
```

Checks any Croissant file with mlcroissant and prints its errors and warnings. Exit code `0` when there are
no errors, `1` when there are, `2` when the file can't be read or mlcroissant isn't installed.

## `laminate serve`

```text
laminate serve [--host 127.0.0.1] [--port 8000]
```

Runs the optional [HTTP API](api.md). Needs the `api` extra. It binds to `127.0.0.1` by default because
the API has no authentication of its own.
