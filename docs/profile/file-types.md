# Attributes by file type

This page lists every property laminate writes, by input type. All excerpts are real laminate output for the
[example dataset](../examples/weather.jsonld), with long lists shortened to three items.

| Input | Distribution | Record set | Fields |
|---|---|---|---|
| [any file](#every-file) | `cr:FileObject` | — | — |
| [folder](#folders) | `cr:FileSet` | — | — |
| [`.csv`, `.tsv`](#csv-and-tsv) | `cr:FileObject` | `cr:RecordSet` | one per column, with statistics |
| [`.xlsx`](#excel) | `cr:FileObject` + one per sheet | one `cr:RecordSet` per non-empty sheet | one per column, with statistics |
| [`.json` `.geojson` `.jsonl` `.ndjson`](#json-and-json-lines) | `cr:FileObject` | `cr:RecordSet` + `dg:JsonRecordSet` | one per JSONPath, with statistics |
| [`.pdf`](#pdf) | `cr:FileObject` | `cr:RecordSet` + `dg:PdfRecordSet` | none |
| [`.txt`](#text) | `cr:FileObject` | `cr:RecordSet` + `dg:TextFileRecordSet` | none |
| [database](#databases) | `cr:FileObject` + `dg:DatabaseConnection`, one per table | one `cr:RecordSet` per table | one per column |
| anything else | `cr:FileObject` | — | — |

"Anything else" includes `.xls`, `.docx`, `.pptx`, `.html`, `.xml`, `.md`, Parquet, NetCDF, GeoTIFF, HDF5,
notebooks, images, audio, video, archives and compressed files: they are listed and hashed, not opened. Archives are
not extracted, and compressed files (`data.csv.gz`) are labelled as what they are (`application/gzip`), not as what
they contain.

Anything that goes wrong is reported in the run's problems (on standard error, or in the API's `summary.problems`),
never silently: files that can't be parsed, rows left out, files profiled only in part, unusual encodings.

## Every file

```json
--8<-- "examples/snippets/fileobject.json"
```

| Property | |
|---|---|
| `@id` | `file/<path>` ([identifiers](structure.md#identifiers)) |
| `name` | The file name |
| `contentUrl` | Path relative to the dataset root |
| `contentSize` | Size in bytes, as `"<n> B"` |
| `encodingFormat` | MIME type from the extension; `application/jsonlines` for `.jsonl`/`.ndjson`; `text/tab-separated-values` for tab-separated files, whatever their extension; the compression type for `.gz`, `.bz2`, `.xz`; `application/octet-stream` when unknown |
| `sha256` | SHA-256 of the file's content |

Files that laminate doesn't open look the same:

```json
--8<-- "examples/snippets/fileobject-listed.json"
```

Symbolic links are listed only when they point inside the dataset folder; linked folders are not entered.
Skipped links are reported on standard error.

## Folders

```json
--8<-- "examples/snippets/fileset.json"
```

| Property | |
|---|---|
| `@id` | `fileset/<path>` |
| `name` | The folder name |
| `contentUrl` | Path relative to the dataset root |
| `contentSize` | Total size of the files directly in the folder |
| `encodingFormat` | The type of the folder's first profiled file, else its first file |
| `includes` | `<path>/*`: the files directly in the folder |

One `FileSet` per folder that directly holds files, at any depth. The dataset root has none: its files are
listed individually like every other file. Files are not linked to their `FileSet` with `containedIn`, which
in Croissant means "extracted from an archive".

## CSV and TSV

One record set per file, one field per column. `.tsv` files are read with a tab delimiter.

```json
--8<-- "examples/snippets/csv.json"
```

**Record set**

| Property | |
|---|---|
| `@id` | `recordset/file/<path>` |
| `name` | The file name without extension |
| `field` | One per column, in file order |
| `examples` | The **first 30 rows**, as a JSON object of columns (`{"column": [value, …]}`), each value converted to its column's type (`"01234"` stays a string in a text column) |

**Field**

| Property | |
|---|---|
| `@id`, `name` | The column's name |
| `dataType` | The first of `sc:Boolean`, `sc:Integer`, `sc:Float`, `sc:Date`, `sc:DateTime` that **every** non-missing value matches, else `sc:Text` ([rules](statistics.md#types)) |
| `source` | `{"fileObject": {"@id": <file>}, "extract": {"column": <name>}}` |
| `sample` | **10 values drawn uniformly** from the whole column, with a generator seeded from the file's content and the column name, so the same file always gives the same sample |
| `statistics` | A `dg:ColumnStatistics` node: see [Column statistics](statistics.md). Numeric and boolean columns get all of them; text, date and date-time columns get counts and the unique count |

The delimiter is detected among `,` `;` tab and `|`. The encoding is detected (UTF-8, with or without BOM,
then Windows-1252, then ISO-8859-1); a file that isn't UTF-8 is reported, because Croissant readers read UTF-8 only.
Files are streamed in chunks, so their size is not limited by memory. Rows with **more** fields than the header are
left out and reported with their line numbers; rows with **fewer** fields are kept, padded with missing values, and
reported. Duplicate column names are reported (pandas names the copies `x.1`, `x.2`).

??? example "A boolean column"
    ```json
    --8<-- "examples/snippets/csv-field-boolean.json"
    ```

## Excel

`.xlsx` workbooks. Each **non-empty sheet** becomes a record set with exactly the CSV attributes above, and a
`FileObject` of its own that is `containedIn` the workbook:

```json
--8<-- "examples/snippets/xlsx-sheet.json"
```

| | |
|---|---|
| Sheet `@id` | `file/<path>/sheet/<sheet>` |
| Record set `@id` | `recordset/file/<path>/sheet/<sheet>` |
| Record set `name` | The sheet name |
| Fields' `source` | The **workbook's** `FileObject` and the column name |

??? example "A sheet's record set"
    ```json
    --8<-- "examples/snippets/xlsx.json"
    ```

Legacy `.xls` files are listed, not profiled.

## JSON and JSON Lines

`.json`, `.geojson`, `.jsonl` and `.ndjson`. laminate finds where the records are, then treats every leaf path
as a column. Files are streamed, so their size is not limited by memory.

```json
--8<-- "examples/snippets/jsonl.json"
```

**Record set** (`@type: ["cr:RecordSet", "dg:JsonRecordSet"]`)

| Property | |
|---|---|
| `name` | The file name without extension |
| `dg:recordPath` | JSONPath of the records: `$` for JSON Lines, `$[*]` for an array of records, `$.regions[*]` for records wrapped in an object |
| `dg:jsonShape` | `array_of_records`, `json_lines`, `wrapped_records`, `single_document` (one object, profiled as one record) or `invalid` (parsed up to the first error) |
| `dg:recordCount` | Number of records |
| `dg:maxDepth` | Deepest nesting of the records |
| `dg:schemaConsistencyPercentage` | Share of records (in %) whose top-level keys are exactly the most common set of keys. Left out when the records are not objects |
| `field` | One per leaf path (up to 300, and the run says when there are more; containers nested deeper than 8 levels become one field) |
| `examples` | The **first 3 records**, shortened: lists cut to 3 items, strings to 200 characters |

**Field**

| Property | |
|---|---|
| `name` | The path, e.g. `centre.lat`, or `flags[*]` for array elements |
| `dataType` | From the JSON types: `sc:Integer` (all integers), `sc:Float`, `sc:Boolean`; strings are `sc:Date` (`sc:DateTime`) when every one is an ISO 8601 date (date-time), else `sc:Text` |
| `source` | `extract.jsonPath`, e.g. `$.regions[*].centre.lat`; for a top-level key of a JSON Lines file, `extract.column` |
| `isArray` | `true` for paths under an array (`flags[*]`) |
| `sample` | 10 values drawn uniformly, seeded from the file's content and the path |
| `statistics` | As for CSV, plus `dg:jsonTypes` (count per JSON type) and, for low-cardinality text and boolean fields, `dg:topValues` (the 10 most frequent values with their counts) |

A key that is absent from a record counts as missing, like `null`. For paths under arrays the counts are over
array elements. Objects used as maps (`{"2019": …, "2020": …}`) are collapsed into one field instead of one
per key.

A file that can't be parsed at all (including JSON with `NaN` or `Infinity`, which aren't valid JSON) gets **no
record set**: it stays listed, and the run reports it as not profiled. A file that is invalid part-way (truncated,
trailing data, bad lines in a JSON Lines file) is profiled up to the error, and the run says so.

??? example "A JSON file with wrapped records"
    ```json
    --8<-- "examples/snippets/json.json"
    ```

## PDF

```json
--8<-- "examples/snippets/pdf.json"
```

| Property | |
|---|---|
| `name` | The file name |
| `source` | The file's `FileObject` |
| `dg:title`, `dg:author`, `dg:subject`, `dg:creator`, `dg:producer` | From the PDF's document information, when present |
| `dg:creationDate`, `dg:modificationDate` | As recorded in the PDF (`D:YYYYMMDDHHmmSS…`), when present |

`--no-samples` leaves out the title, author, subject, creator and producer.
| `dg:pagesCount` | Number of pages |

The text layer is not read and no OCR is run. A PDF has no fields.

## Text

`.txt` files.

```json
--8<-- "examples/snippets/text.json"
```

| Property | |
|---|---|
| `name` | The file name without extension |
| `source` | The file's `FileObject` |
| `dg:language` | ISO 639-1 code of the detected language, or `n/a` |
| `dg:numLines`, `dg:numWords`, `dg:numCharacters`, `dg:numParagraphs` | Counts. Paragraphs are separated by a blank line |
| `dg:avgSentenceLength` | Words per sentence (sentences end at `.`, `!` or `?`) |
| `dg:fleschKincaidGrade` | Flesch–Kincaid grade level (English formula) |

No text is copied into the profile. A text file has no fields.

## Databases

PostgreSQL and TimescaleDB: a schema description with sample values. See [Databases](../databases.md) for what is
covered, how samples are chosen, and safety.

**The database**

```json
--8<-- "examples/snippets/database.json"
```

| Property | |
|---|---|
| `@type` | `["cr:FileObject", "dg:DatabaseConnection"]` |
| `@id`, `name` | `database/<name>`, the database name |
| `contentUrl` | `postgresql://host:port/database`, **without user or password** |
| `encodingFormat` | `text/sql` |
| `sha256` | SHA-256 of the introspected schema ([why](../databases.md#the-schema-checksum)) |

**Each table**

```json
--8<-- "examples/snippets/database-table.json"
```

`contentUrl` is `<database>.public.<table>`, an identifier of the table rather than a URL to fetch; the table is
`containedIn` its database. Only base tables (and partitioned tables, through their parent) are described; views,
materialized views, foreign tables, partitions and other schemas' tables are listed in the run's problems.

**Each table's record set**

```json
--8<-- "examples/snippets/database-recordset.json"
```

| Property | |
|---|---|
| `name` | The table name |
| `field` | One per column: `name`, `dataType` ([type mapping](../databases.md#types)), `source` (the table's `FileObject` and the column), `sample` |
| `sample` | Up to **3 distinct non-null values**, the smallest among the first 1000 rows, as strings (`json`/`jsonb`/arrays as JSON text) |
| `examples` | The **first 30 rows** (in primary-key order when the table has one), as a JSON object of columns |

Database fields have no statistics.
