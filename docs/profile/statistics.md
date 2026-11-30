# Column statistics

Every field of a CSV file, an Excel sheet or a JSON file has a `statistics` node of type
`dg:ColumnStatistics`. Statistics are computed over **every row** of the file, streamed in chunks, not over
a sample.

```json
"statistics": {
  "@type": "dg:ColumnStatistics",
  "@id": "recordset/file/stations.csv/field/station_id/statistics",
  "rowCount": 40,
  "mean": 20.5,
  "median": 20.5,
  ...
}
```

## Properties

| Property | Numeric | Boolean | Text | Definition |
|---|:-:|:-:|:-:|---|
| `dg:rowCount` | ✓ | ✓ | ✓ | Non-missing values |
| `dg:missingCount` | ✓ | ✓ | ✓ | Missing values: empty, a missing-value token (`NA`, `null`, `NaN`, …), or (JSON) `null` or an absent key |
| `dg:missingPercentage` | ✓ | ✓ | ✓ | `missingCount` as a percentage of all rows |
| `dg:uniqueCount` | ✓ | ✓ | ✓ | Distinct non-missing values; **left out** when it can't be counted exactly ([budgets](#memory-budgets)) |
| `dg:mean` | ✓ | ✓ | | Arithmetic mean (for booleans: the share of `true`) |
| `dg:median` | ✓ | ✓ | | Exact ([budgets](#memory-budgets)); for booleans, the majority value, a tie giving 0 |
| `dg:standardDeviation` | ✓ | ✓ | | Sample standard deviation |
| `dg:variance` | ✓ | ✓ | | Sample variance |
| `dg:min`, `dg:max` | ✓ | ✓ | | Smallest and largest value |
| `dg:range` | ✓ | ✓ | | `max − min` |
| `dg:percentile05`, `dg:percentile95` | ✓ | | | 5th and 95th percentiles, by linear interpolation (as pandas and numpy) |
| `dg:histogram` | ✓ | ✓ | | 10 equal-width bins between min and max |
| `dg:generatedAt` | ✓ | ✓ | | When the profile was made (one timestamp per run; UTC, ISO 8601) |
| `dg:jsonTypes` | JSON | JSON | JSON | JSON fields only: count per JSON type of the non-null values (`string`, `integer`, `number`, `boolean`, `object`, `array`) |
| `dg:topValues` | | JSON | JSON | JSON fields only, low-cardinality text and boolean fields: the 10 most frequent values |

The Boolean column is for CSV and Excel columns of `true`/`false`. A **JSON** boolean field gets the counts,
`uniqueCount`, `jsonTypes` and `topValues` (the true/false counts) instead of a mean and histogram.

Mean, variance and standard deviation are merged across chunks with Chan's parallel algorithm, so they stay exact
when the values are large compared with their spread (timestamps, identifiers). A property that doesn't apply, or
can't be computed (the variance of a single value, for example), is left out rather than written as `null`.

## Types

The type of a CSV or Excel column is the first of these that **every** non-missing value matches; otherwise the column
is text:

| Type | Matches | Not |
|---|---|---|
| `sc:Boolean` | `true`, `false` (any case) | `0`, `1`, `yes` |
| `sc:Integer` | `0`, `42`, `-7`, `+3` | `01234` (leading zero), `1.0` |
| `sc:Float` | `2.5`, `.5`, `1e5`, `-3`, `1.0` | `007.5`, `inf`, `1,5` (decimal comma) |
| `sc:Date` | `2026-11-01` | `01/11/2026` |
| `sc:DateTime` | `2026-11-01T10:00:00Z`, `2026-11-01 10:00` | A mix of dates and date-times |

So `01234` (a postcode) stays text, with its leading zero kept in samples and examples; a numeric column with one
stray word (`missing`, `-`) becomes text; and decimal commas give text. Only text, date and date-time columns get
text statistics (counts and `uniqueCount`). JSON fields keep their JSON types, and JSON strings that are all ISO
dates (date-times) are `sc:Date` (`sc:DateTime`).

## Memory budgets

Exact statistics need memory. laminate bounds it per file, whatever the number of columns:

| | Budget per file | Above it |
|---|---|---|
| Median and percentiles | 20 million numeric values, across all columns (160 MB) | Every numeric column of the file switches to a [t-digest](https://github.com/tdunning/t-digest) (`fastdigest`, 1000 centroids), fed in file order, so the estimate is reproducible. The run reports which columns are estimates |
| `uniqueCount` | 10 million 64-bit value hashes, across all columns (80 MB) | The column that doesn't fit gets no `uniqueCount`, never a lower bound; the run reports it |

The chance of two different values sharing a 64-bit hash is negligible at these sizes.

## Encoded values

`dg:histogram`, `dg:jsonTypes` and `dg:topValues` are **strings holding JSON**, so that stores that only keep
flat property values can hold them. Parse them once more:

```python
import json
bins = json.loads(field["statistics"]["histogram"])
# [{"binRange": [0.961, 4.9], "count": 4}, {"binRange": [4.9, 8.8], "count": 4}, ...]
```

| Property | Decoded shape |
|---|---|
| `histogram` | `[{"binRange": [low, high], "count": n}, …]`, 10 bins |
| `jsonTypes` | `{"string": n, "number": n, …}` |
| `topValues` | `[{"value": v, "count": n}, …]`, most frequent first |

`dg:topValues` is given only when the field has at most 50 distinct values and they are not all unique, and not
for long text (120 characters or more on average).

## Samples

Separate from the statistics, each field has a `sample` of 10 values drawn uniformly from the whole column. The
generator is seeded from the file's content hash and the field's name, so the same file always gives the same sample.
CSV samples keep the original text of text columns (`"01234"`). Database columns have 3 distinct values from the first
1000 rows instead, and no statistics.

## With `--no-samples`

[`--no-samples`](../cli.md#values-copied-from-the-data) keeps only aggregates that can't reproduce an individual
value: `rowCount`, `missingCount`, `missingPercentage`, `uniqueCount`, `mean`, `standardDeviation`, `variance`,
`jsonTypes` and `generatedAt`. It removes `min`, `max`, `range`, `median`, the percentiles, `topValues` and the
histogram (equal-width bin edges give the minimum and maximum away). Columns with fewer than 5 values also lose their
mean and spread.
