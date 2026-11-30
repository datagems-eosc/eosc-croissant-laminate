# Performance

Measured on 2026-11-22 with laminate 0.2.0, on a laptop: AMD Ryzen 7 5800H (8 cores, 16 threads), 14 GB RAM, SSD;
Python 3.12, pandas 3.1, numpy 2.5. The script is [`bench/bench.py`](https://github.com/datagems-eosc/eosc-croissant-laminate/blob/main/bench/bench.py);
the raw results are in `bench/results/`. "Peak memory" is the peak resident memory of the laminate process (for
Ray, the driver; workers are separate processes).

## Three cases

| Case | Executor | Time | Peak memory | Profile |
|---|---|---|---|---|
| **A real corpus**: 66 datasets, 442 files, 1.68 GB (CSV, TSV, Excel, JSON/JSONL, PDF, text) | serial | 204 s | 979 MB | 34 MB |
| | Ray, 4 CPUs | 75 s | 393 MB | |
| | Ray, 8 CPUs | 63 s | 393 MB | |
| **One large file**: 3,000,000 rows × 6 columns, 100 MB CSV | serial | 17.6 s | 444 MB | 11 KB |
| | Ray, 4 CPUs | 20.5 s | 152 MB | |
| | Ray, 8 CPUs | 19.9 s | 152 MB | |
| **Many small files**: 3,000 two-row CSVs | serial | 7.6 s | 123 MB | 7.8 MB |
| | Ray, 4 CPUs | 5.3 s | 231 MB | |
| | Ray, 8 CPUs | 4.4 s | 231 MB | |

What this shows:

- **Ray pays off for folders of many medium or large files**: the corpus profiles 2.7× faster on 4 CPUs and 3.2× on
  8. The gain stops growing because a few large files take most of the time, and one file is always one task.
- **Ray doesn't help one large file**, and costs its start-up time (a few seconds) on small folders.
- **Memory is bounded per file**, not by the dataset's size: the whole corpus peaks under 1 GB in one process.

## The corpus, dataset by dataset

Each of the 66 datasets of the ARC test corpus, profiled on its own (serial) and validated with mlcroissant 1.1.1:

| | Median | 90th percentile | Largest |
|---|---|---|---|
| Time | 0.5 s | | 94 s (`onet-database`: 45 Excel workbooks, 56 MB) |
| Peak memory | 125 MB | 427 MB | 833 MB (a 74 MB corpus of plain-text files) |
| Validation | 0 errors on every dataset | | 3.5 s |

Every file of the corpus was profiled. The runs reported 7 files with malformed rows left out and 10 notes (non-UTF-8
encodings, empty sheets).

## Wide files

| File | Time | Peak memory |
|---|---|---|
| CSV, 300 numeric columns × 100,000 rows (183 MB; 30 million values, above the exact-quantile budget, so t-digest estimates) | 20 s | 351 MB |
| JSON Lines, 300 numeric keys × 50,000 records (215 MB) | 53 s | 385 MB |

The nightly CI runs these at 1,000,000 rows (`pytest -m slow`) and fails if memory passes the budgets plus 600 MB.

## Known costs

- **Every value is read as text once**, to decide types over all values and keep leading zeros. That pass takes about
  half of a CSV's profiling time.
- **Excel workbooks** are parsed whole by openpyxl, which is slow: about 2 s per MB of `.xlsx`.
- **Text files** (`.txt`) are read whole into memory, to count words and sentences and detect the language: peak memory
  is about 30× the file's size.
- **Validation** of very large profiles is slow: mlcroissant takes about 20 s for the 34 MB profile of the whole
  corpus, or of 3,000 files. Use `--validate never` and validate separately if that matters.
- A profile grows by about 2–4 KB per profiled file (more for wide files: each column carries its statistics).
