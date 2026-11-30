# laminate

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24684281.svg)](https://doi.org/10.5281/zenodo.24684281)
[![SWH](https://archive.softwareheritage.org/badge/origin/https://github.com/datagems-eosc/eosc-croissant-laminate/)](https://archive.softwareheritage.org/browse/origin/?origin_url=https://github.com/datagems-eosc/eosc-croissant-laminate)

**laminate turns a dataset folder, or a PostgreSQL or TimescaleDB database, into
[Croissant 1.1](https://docs.mlcommons.org/croissant/docs/croissant-spec-1.1.html) metadata**, with per-column
statistics, JSON-structure and document profiles in the [DataGEMS profile extension](https://datagems.eu/ns/)
(`dg:`). It runs locally and offline.

```text
data layers:  dg:  (DataGEMS profile extension: statistics, document and JSON profiles, databases)
                ↓ extends
              cr:  (MLCommons Croissant 1.1: files, record sets, fields)
                ↓ extends
              schema.org Dataset
```

A Croissant file says what a dataset contains: which files, which tables, which columns and of what type.
laminate adds what a plain Croissant file leaves out, the same way for every dataset:

- **column statistics** inside the Croissant file: counts, missing values, unique values, mean, exact median and
  percentiles, spread and a 10-bin histogram;
- **JSON and JSON Lines profiles**: where the records are, how consistent their schema is, which types and most
  frequent values each path holds;
- **document profiles**: PDF metadata and page counts, text-file language, size and readability;
- **database schema descriptions** of PostgreSQL and TimescaleDB, with sample values and a schema checksum.

Every profile is valid Croissant 1.1. Tools that only know Croissant read it as Croissant and skip the `dg:` terms;
tools that know the extension get the rest. The extension is a published vocabulary, and the DataGEMS platform ingests profiles in
the same format.

## What laminate is

- **Standalone.** One command or one container. No network calls while it runs (except to the databases you name),
  no LLMs, no external services.
- **Reproducible.** The same input gives a byte-identical profile, for the same laminate version and the same locked
  dependencies (set `SOURCE_DATE_EPOCH` to fix the timestamp). Identifiers come from paths and names, samples are
  seeded from the file's content, and types are decided over every value. Database tables without a primary key are
  the exception: their samples depend on the row order PostgreSQL returns.
- **Scalable when you need it.** It runs in one process by default. With the optional Ray extra it runs one task per
  file or table, locally or on a cluster, which helps folders of many medium or large files.
- **Honest about what it copies.** Profiles contain values from your data (example rows, samples, min and max).
  `--no-examples --no-samples` leaves them out; the HTTP API leaves them out unless its deployer enables them.
- **Open.** MIT-licensed, developed by the [DataGEMS](https://datagems.eu/) project.

## Related tools

laminate is not the only way to get Croissant. Pick the tool that fits:

| Tool | Use it when |
|---|---|
| [Croissant Baker](https://lcp.mit.edu/croissant-baker/) | You need the broadest format coverage: Parquet, imaging (DICOM, NIfTI), genomics, HDF5, compressed files, RAI fields. laminate is complementary: it adds statistics, JSON-structure and document profiles, and PostgreSQL |
| Hugging Face, Kaggle, OpenML, Dataverse | Your data is (or will be) hosted there: they generate Croissant for hosted datasets |
| [ydata-profiling](https://docs.profiling.ydata.ai/), [qsv](https://github.com/dathere/qsv) | You want a statistics report or very fast tabular statistics, without Croissant |
| **laminate** | You want one Croissant file with statistics for a local folder or database, without uploading anything, in the format DataGEMS uses |

## Start here

<div class="grid cards" markdown>

- [**Getting started**](getting-started.md): install laminate and profile your first folder.
- [**Attributes by file type**](profile/file-types.md): exactly what a profile holds for CSV, Excel, JSON,
  PDF, text and databases.
- [**Data handling and privacy**](data-handling.md): what laminate copies from your data, and how to leave it out.
- [**Performance**](performance.md): measured times and memory, serial and with Ray.

</div>

```bash
pip install "croissant-laminate[validate] @ git+https://github.com/datagems-eosc/eosc-croissant-laminate"
laminate bake ./my-dataset -o croissant.jsonld --license CC-BY-4.0
```

laminate is the open, standalone part of the DataGEMS dataset profiler. The profiler's LLM-based
enrichments (semantic types, summaries, keywords, data-quality checks) are not part of it; see
[Relation to the DataGEMS profiler](profile/dataset-profiler.md).
