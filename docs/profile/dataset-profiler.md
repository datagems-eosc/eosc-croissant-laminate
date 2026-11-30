# Relation to the DataGEMS profiler

laminate is the standalone, open part of the
[DataGEMS dataset profiler](https://github.com/datagems-eosc/dg-dataset-profiler), the service that profiles
datasets on the DataGEMS platform. Its profiling code comes from there. This page lists, per input type, which
of the profiler's attributes laminate keeps, which it changes, and which it leaves out.

laminate leaves out three kinds of attributes:

- **LLM enrichments**: semantic types, summaries, keywords, data-quality detection. They need a language model
  service; laminate calls none.
- **Platform bookkeeping**: properties that only mean something inside DataGEMS (where the platform stores the
  dataset, who uploaded it, its status).
- **Empty placeholders**: properties the profiler always wrote as `""` or with null values.

Compared with the profiler's main (MoMa) profile, as of profiler commit `af2a43b` (2026-11-13). The profiler's
second output, the search-index (CDD) profile, has no laminate counterpart.

!!! note "Fixes travelling back to the platform"
    The statistics, type and sampling fixes below are being applied to the DataGEMS profiler too, with the same rules,
    so both produce the same values. Until they land, and for datasets profiled before (the platform does not
    re-profile existing datasets), platform profiles have the same shape as laminate's but can hold different
    medians, variances, unique counts and types.

## Changes that apply everywhere

| | DataGEMS profiler | laminate |
|---|---|---|
| `@id`s | random UUIDs, new on every run | [derived from paths and names](structure.md#identifiers), the same on every run |
| `conformsTo` | empty (`""`) | `["http://mlcommons.org/croissant/1.1", "https://datagems.eu/ns/"]` |
| `examples` | a string holding JSON | JSON (`@type: @json`), as Croissant 1.1 defines it |
| Missing values | written as `""` or `null` | left out |
| Statistics with nothing to report | node with every property `null` | properties left out |

## Dataset

| Attribute | |
|---|---|
| `name`, `description`, `license`, `url`, `citeAs`, `version`, `headline`, `keywords`, `inLanguage`, `datePublished`, `dg:fieldOfScience`, `dg:country`, `dg:doi` | **kept** (from your metadata) |
| `version` | **changed**: defaults to `1.0.0` instead of empty |
| `archivedAt` | **left out**: the platform's storage path |
| `access`, `status`, `uploadedBy` | **left out**: platform bookkeeping |

## Files and folders

| Attribute | |
|---|---|
| `name`, `contentSize`, `encodingFormat` | **kept** |
| `contentUrl` | **changed**: relative to the dataset root instead of the file's path on the profiling server |
| `sha256` | **fixed**: the hash of the file's content. The profiler hashed the file's path |
| `containedIn` (file → folder) | **left out**: in Croissant it means "extracted from an archive", which made the profiles unloadable |
| `encodingFormat` of `.jsonl`/`.ndjson` | **changed** to `application/jsonlines`, the type Croissant readers recognise |
| `description` | **left out** (always empty) |
| `FileSet`: `includes` | **fixed**: the folder's path relative to the root (`a/b/*`), not only its last name (`b/*`) |
| `FileSet`: `contentUrl` | **changed**: relative path |

## CSV and Excel

| Attribute | |
|---|---|
| Record set `name`, `field`, `examples` (first 30 rows) | **kept** |
| Field `name`, `dataType`, `source`, `sample` (10 values), `statistics` | **kept** |
| All 15 statistics and `generatedAt` | **kept** |
| `median`, `percentile05`, `percentile95` | **fixed**: exact (t-digest above a per-file budget). The profiler interpolates in the 10-bin histogram, which is off by orders of magnitude on skewed data |
| `variance`, `standardDeviation` | **fixed**: Chan's parallel algorithm. The profiler's formula gives 0 for values near 1e9 |
| `uniqueCount` | **fixed**: exact, or left out. The profiler caps it silently at 100,000 |
| `dataType` | **fixed**: decided over every value (`01234` is text). The profiler looks at 3 random values, so the type can change between runs; and `true`/`false` columns were `sc:Float` |
| `sample` | **fixed**: seeded, so the same file gives the same sample |
| Malformed rows | **reported**: the profiler skips them silently |
| Excel: one record set per non-empty sheet, one `FileObject` per sheet `containedIn` the workbook | **kept** |
| Excel: sheet names | **fixed**: a skipped empty sheet no longer shifts the names of the sheets after it |
| Field `semanticType` | **left out**: LLM |
| Record set `dataQuality` | **left out**: LLM (it was opt-in in the profiler) |
| Field `description` | **left out** (always empty) |

## JSON and JSON Lines

| Attribute | |
|---|---|
| `recordPath`, `jsonShape`, `recordCount`, `maxDepth`, `schemaConsistencyPercentage`, `field`, `examples` (3 records) | **kept** |
| Field `name`, `dataType`, `sample`, `statistics` with `jsonTypes` and `topValues` | **kept** |
| Field `source` | **changed** for JSON Lines: a top-level key is extracted with `column` (how Croissant readers load JSON Lines); other paths keep `jsonPath` |
| Field `repeated` | **changed** to `isArray`, its Croissant 1.1 replacement |
| Record set `@type` | **changed**: `["cr:RecordSet", "dg:JsonRecordSet"]`, so the class the vocabulary defines is used |
| Record set `description`, `summary`, `keywords` | **left out**: LLM |
| Field `semanticType`, `description` | **left out**: LLM / always empty |
| The per-folder limit on LLM-enriched JSON files | **not needed**: every file is profiled the same way |

## PDF

| Attribute | |
|---|---|
| `name`, `source`, `creationDate`, `modificationDate`, `pagesCount` | **kept** |
| `title`, `author`, `subject`, `creator`, `producer` | **kept**, written as `dg:title`, `dg:author`, … so they don't read as schema.org's `title`, `author`, `creator` |
| Any of these when the PDF doesn't record it | **left out** instead of `""` |
| Record set `@type` | **changed**: `["cr:RecordSet", "dg:PdfRecordSet"]` |
| `summary`, `keywords` | **left out**: LLM. The text layer is therefore not read at all |
| `field: []` | **left out** (always empty) |

## Text

| Attribute | |
|---|---|
| `name`, `source`, `numLines`, `numWords`, `numCharacters`, `numParagraphs`, `avgSentenceLength`, `fleschKincaidGrade` | **kept**, computed the same way |
| `language` | **kept**, written as `dg:language`; detection is now seeded, so the same text always gives the same answer |
| Record set `@type` | **changed**: `["cr:RecordSet", "dg:TextFileRecordSet"]` |
| `summary`, `keywords` | **left out**: LLM |

## Databases

| Attribute | |
|---|---|
| Database `name`, `contentUrl` (`postgresql://host:port/db`), `encodingFormat` | **kept** |
| Database `@type` | **changed**: `["cr:FileObject", "dg:DatabaseConnection"]`, since Croissant only accepts `FileObject`s and `FileSet`s in a distribution |
| Database `sha256` | **added**: Croissant requires a checksum on every `FileObject`; laminate hashes the schema |
| Table `FileObject`s (`containedIn` the database, `contentUrl` `db.public.table`) | **kept** |
| Record set per table: `name`, `field`, `examples` (first 30 rows) | **kept** |
| Field `name`, `dataType`, `source`, `sample` (3 distinct values from the first 1000 rows) | **kept** |
| Field `statistics` | **left out**: the profiler wrote a node whose values were all `null` |
| Field `semanticType` | **left out**: LLM |
| Tables described | **changed**: base tables and partitioned parents only; views, materialized views and partitions are reported instead of described as tables |
| Row order of samples and examples | **changed**: primary-key order when there is one, so they are reproducible |
| `jsonb`/array samples | **fixed**: JSON text instead of Python reprs (`{"k": 1}`, not `{'k': 1}`) |

## Inputs

| | DataGEMS profiler | laminate |
|---|---|---|
| Files | from the platform's dataset storage | any local folder, or uploads to the optional API |
| Databases | registered on the platform | any PostgreSQL / TimescaleDB URI, read-only |
| Folders | the folders the platform names, one level each | walked at any depth; one `FileSet` per folder that holds files |
| Files inside folders | only JSON, PDF and text files were profiled; CSV and Excel were only listed | every supported type is profiled, at any depth |
| Outputs | MoMa profile and CDD (search) profile | one Croissant 1.1 profile |
