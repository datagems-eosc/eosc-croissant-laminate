"""CSV/TSV files and Excel (.xlsx) workbooks.

A file is read three times, each time streamed, so memory stays bounded
whatever its size:

1. **The string pass** (``csv.reader``) sees every raw value. It decides each
   column's type (the first of bool, int, float, date, datetime that *every*
   non-missing value matches, else text), keeps a seeded sample of the original
   strings and the first rows for the examples, and counts malformed rows.
2. **The typed pass** (pandas, in chunks sized by cells) computes the statistics
   of numeric and boolean columns and the counts of all columns.
3. **The histogram pass** bins numeric and boolean columns once their min and
   max are known.

Each Excel sheet is written to a temporary CSV and profiled the same way.
"""

import csv
import json
import logging
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pandas as pd

from croissant_laminate import ids
from croissant_laminate.encoding import resolve_encoding
from croissant_laminate.handlers import CSV_FORMAT, INFO, SKIPPED, TSV_FORMAT, HandlerResult, name_list, problem
from croissant_laminate.statistics import (
    BOOLEAN, DATA_TYPES, NA_TOKENS, NUMERIC, TEXT, ColumnAccumulator, FileBudget, Reservoir,
    TypeClassifier, convert, sample_seed,
)

logger = logging.getLogger(__name__)

# Cells per streamed chunk of the typed pass: wide files get fewer rows per chunk.
CHUNK_CELLS = 2_000_000
MIN_CHUNK_ROWS = 1_000
# Cells per block of the string pass (raw strings cost ~50 bytes each), and
# characters, so that long-text columns don't make blocks huge.
STRING_BLOCK_CELLS = 500_000
STRING_BLOCK_CHARS = 32_000_000
# Bytes of file per chunk of the typed pass, for the same reason.
CHUNK_BYTES = 64_000_000
# Rows copied into the record set's examples.
EXAMPLE_ROWS = 30
# Line numbers listed per kind of malformed row.
REPORTED_LINES = 10
# Characters read when sniffing the delimiter. Long rows (URIs, non-Latin text)
# need more than a kilobyte for the Sniffer to see several complete rows.
DELIMITER_SAMPLE_CHARS = 64 * 1024
# The only characters accepted as separators. Unrestricted, the Sniffer takes
# any character with a steady count per row, letters included.
CANDIDATE_DELIMITERS = ",;\t|"

XLSX_FORMAT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Fields as long as the file allows; the csv module's default is 128 KiB.
csv.field_size_limit(min(sys.maxsize, 2**31 - 1))


def _kind_family(kind: Optional[str]) -> str:
    if kind in ("int", "float"):
        return NUMERIC
    if kind == "bool":
        return BOOLEAN
    return TEXT


class _CsvReader:
    def __init__(self, path: Path, delimiter: Optional[str] = None):
        self.path = path
        self.encoding = resolve_encoding(path)
        self.delimiter = delimiter or self._detect_delimiter()

    def _detect_delimiter(self) -> str:
        with open(self.path, "r", encoding=self.encoding, newline="") as handle:
            sample = handle.read(DELIMITER_SAMPLE_CHARS)
        # Only a read that stopped at the limit has a cut-off last row.
        if len(sample) == DELIMITER_SAMPLE_CHARS and "\n" in sample:
            sample = sample[: sample.rfind("\n") + 1]
        try:
            return csv.Sniffer().sniff(sample, delimiters=CANDIDATE_DELIMITERS).delimiter
        except csv.Error:
            return ","

    def column_names(self) -> list:
        """The column names as pandas reads them (duplicates become ``x.1``)."""
        try:
            header = pd.read_csv(self.path, encoding=self.encoding, sep=self.delimiter, nrows=0)
        except pd.errors.EmptyDataError:
            return []
        return [str(c) for c in header.columns]

    def chunks(self, rows: int, dtype: dict, usecols=None):
        kwargs = dict(encoding=self.encoding, sep=self.delimiter, chunksize=rows, dtype=dtype, usecols=usecols)
        try:
            yield from pd.read_csv(self.path, on_bad_lines="skip", **kwargs)
        except Exception as e:  # noqa: BLE001 - retried with the Python engine
            logger.warning("C parser failed on %s (%s), retrying with the Python engine", self.path, e)
            yield from pd.read_csv(self.path, engine="python", on_bad_lines="skip", **kwargs)


@dataclass
class _StringPass:
    header: list
    kinds: list
    samples: list
    examples: list = field(default_factory=list)   # the first rows, raw, padded to the header
    rows: int = 0
    skipped: int = 0
    skipped_lines: list = field(default_factory=list)
    padded: int = 0
    padded_lines: list = field(default_factory=list)


def _string_pass(reader: _CsvReader, file_sha256: str, seed_prefix: str, names: list) -> _StringPass:
    """Types, samples, example rows and malformed-row counts, from the raw strings."""
    with open(reader.path, "r", encoding=reader.encoding, newline="") as handle:
        rows = csv.reader(handle, delimiter=reader.delimiter)
        header = next((row for row in rows if row), [])
        width = len(header)
        classifiers = [TypeClassifier() for _ in range(width)]
        reservoirs = [Reservoir(sample_seed(file_sha256, seed_prefix + name)) for name in names[:width]]
        reservoirs += [Reservoir(sample_seed(file_sha256, f"{seed_prefix}#{i}")) for i in range(len(reservoirs), width)]
        result = _StringPass(header=header, kinds=[], samples=[])
        na = NA_TOKENS
        block_rows = max(MIN_CHUNK_ROWS, STRING_BLOCK_CELLS // max(width, 1))
        block: list = []
        block_chars = 0

        def flush():
            # Columns of the block, transposed at C speed; values in file order.
            for column, classifier, reservoir in zip(zip(*block), classifiers, reservoirs):
                values = [v for v in column if v not in na]
                classifier.add_many(values)
                reservoir.add_many(values)
            block.clear()

        for row in rows:
            n = len(row)
            if n == 0:
                continue   # a blank line; pandas ignores it too
            if n > width:
                # pandas skips rows with more fields than the header.
                result.skipped += 1
                if len(result.skipped_lines) < REPORTED_LINES:
                    result.skipped_lines.append(rows.line_num)
                continue
            if n < width:
                # pandas keeps short rows and fills the rest with missing values.
                result.padded += 1
                if len(result.padded_lines) < REPORTED_LINES:
                    result.padded_lines.append(rows.line_num)
                row = row + [""] * (width - n)
            result.rows += 1
            if len(result.examples) < EXAMPLE_ROWS:
                result.examples.append(row)
            block.append(row)
            block_chars += sum(map(len, row))
            if len(block) >= block_rows or block_chars >= STRING_BLOCK_CHARS:
                flush()
                block_chars = 0
        if block:
            flush()
    result.kinds = [c.kind for c in classifiers]
    result.samples = [r.items for r in reservoirs]
    return result


def _lines(numbers: list, total: int) -> str:
    listed = ", ".join(str(n) for n in numbers)
    return f"line {listed}" if total == 1 else f"lines {listed}" + (", …" if total > len(numbers) else "")


def _profile_csv_file(reader: _CsvReader, name: str, source_id: str, recordset_id: str, file_sha256: str,
                      item: str, seed_prefix: str = "") -> tuple:
    """One CSV record set and its problems. ``source_id`` is the FileObject the fields extract from."""
    problems = []
    names = reader.column_names()
    strings = _string_pass(reader, file_sha256, seed_prefix, names)
    width = len(strings.header)
    if len(names) != width:
        problems.append(problem(item, INFO, f"pandas reads {len(names)} columns but the header has {width}; "
                                            "profiling the columns both agree on"))
    columns = names[: min(len(names), width)]
    kinds = strings.kinds[: len(columns)]
    families = [_kind_family(k) for k in kinds]

    duplicates = sorted({h for h in strings.header if strings.header.count(h) > 1})
    if duplicates:
        problems.append(problem(item, INFO, "duplicate column names " + ", ".join(repr(d) for d in duplicates)
                                + "; later copies are named with a suffix (.1, .2, …)"))
    if strings.skipped:
        rows = "1 malformed row" if strings.skipped == 1 else f"{strings.skipped} malformed rows"
        verb = "was" if strings.skipped == 1 else "were"
        problems.append(problem(item, SKIPPED, f"{rows} with more fields than the header {verb} left out "
                                               f"({_lines(strings.skipped_lines, strings.skipped)})"))
    if strings.padded:
        rows = "1 row" if strings.padded == 1 else f"{strings.padded} rows"
        verb = "was" if strings.padded == 1 else "were"
        problems.append(problem(item, INFO, f"{rows} with fewer fields than the header {verb} padded with missing "
                                            f"values ({_lines(strings.padded_lines, strings.padded)})"))

    # Typed pass: numbers stay typed; every other column is read as text, so
    # values such as 01234 keep their leading zeros.
    dtype = {col: str for col, fam in zip(columns, families) if fam != NUMERIC}
    budget = FileBudget()
    accumulators = [ColumnAccumulator(fam, budget) for fam in families]
    # Rows per chunk: bounded by cells (wide files) and by bytes (long text).
    bytes_per_row = reader.path.stat().st_size / max(strings.rows, 1)
    rows_per_chunk = max(100, min(CHUNK_CELLS // max(len(columns), 1), int(CHUNK_BYTES / max(bytes_per_row, 1))))
    if columns:
        for chunk in reader.chunks(rows_per_chunk, dtype):
            for i in range(len(columns)):
                if i < chunk.shape[1]:
                    accumulators[i].update(chunk.iloc[:, i])

        # Histogram bins need each numeric column's global min/max.
        binned = [i for i, acc in enumerate(accumulators) if acc.needs_histogram()]
        if binned:
            usecols = [columns[i] for i in binned]
            for chunk in reader.chunks(rows_per_chunk, {c: t for c, t in dtype.items() if c in usecols}, usecols):
                for i in binned:
                    accumulators[i].update_histogram(chunk[columns[i]])

    approximate = [columns[i] for i, acc in enumerate(accumulators) if acc.approximate]
    if approximate:
        problems.append(problem(item, INFO, "quantiles of " + name_list(approximate) + " are t-digest estimates: "
                                            "the file holds more numeric values than are kept for exact quantiles"))
    uncounted = [columns[i] for i, acc in enumerate(accumulators) if acc.unique_dropped]
    if uncounted:
        problems.append(problem(item, INFO, "uniqueCount left out for " + name_list(uncounted)
                                            + ": too many distinct values to count exactly"))

    fields = []
    for i, col in enumerate(columns):
        fid = ids.field_id(recordset_id, col)
        fields.append({
            "@type": "cr:Field",
            "@id": fid,
            "name": col,
            "dataType": DATA_TYPES[kinds[i]],
            "source": {"fileObject": {"@id": source_id}, "extract": {"column": col}},
            "sample": [convert(v, kinds[i]) for v in strings.samples[i]],
            "statistics": accumulators[i].build_statistics().to_dict(fid),
        })

    examples = {col: [convert(row[i], kinds[i]) for row in strings.examples] for i, col in enumerate(columns)}
    record_set = {
        "@type": "cr:RecordSet",
        "@id": recordset_id,
        "name": name,
        "field": fields,
        # cr:examples is an @json literal.
        "examples": json.loads(json.dumps(examples, default=str)),
    }
    return record_set, problems


def _encoding_problem(reader: _CsvReader, item: str) -> list:
    if reader.encoding.lower().replace("_", "-") in ("utf-8", "utf-8-sig", "ascii"):
        return []
    return [problem(item, INFO, f"encoded as {reader.encoding}: profiled, but Croissant readers such as "
                                "mlcroissant read UTF-8 only")]


def profile_csv(path: Path, rel: str, file_id: str, file_sha256: str = "") -> HandlerResult:
    tsv = Path(rel).suffix.lower() == ".tsv"
    reader = _CsvReader(path, delimiter="\t" if tsv else None)
    record_set, problems = _profile_csv_file(reader, Path(rel).stem, file_id, ids.recordset_id(file_id),
                                             file_sha256, rel)
    # A tab-separated file is labelled as such whatever its extension:
    # Croissant readers load TSV, and would misread it as comma-separated.
    fmt = TSV_FORMAT if reader.delimiter == "\t" else CSV_FORMAT
    return HandlerResult(record_sets=[record_set], problems=problems + _encoding_problem(reader, rel),
                         encoding_format=fmt)


def profile_excel(path: Path, rel: str, file_id: str, file_sha256: str = "") -> HandlerResult:
    """One record set per non-empty sheet, plus a FileObject for each sheet."""
    result = HandlerResult()
    with tempfile.TemporaryDirectory() as tmp:
        workbook = pd.ExcelFile(path)
        for index, sheet in enumerate(workbook.sheet_names):
            item = f"{rel}#{sheet}"
            frame = pd.read_excel(workbook, sheet_name=sheet)
            if frame.empty:
                result.problems.append(problem(item, INFO, "empty sheet, not profiled"))
                continue
            sheet_csv = Path(tmp) / f"sheet_{index}.csv"
            frame.to_csv(sheet_csv, index=False, sep=",")
            sheet_node = ids.sheet_id(rel, str(sheet))
            try:
                # Fields extract from the workbook's FileObject; the sheet node
                # records which sheet the record set came from.
                record_set, problems = _profile_csv_file(
                    _CsvReader(sheet_csv, delimiter=","), str(sheet), file_id, ids.recordset_id(sheet_node),
                    file_sha256, item, seed_prefix=f"{sheet}\0")
            except (pd.errors.ParserError, csv.Error) as e:
                result.problems.append(problem(item, "failed", f"{type(e).__name__}: {e}"))
                continue
            result.record_sets.append(record_set)
            result.problems += problems
            result.distributions.append({
                "@type": "cr:FileObject",
                "@id": sheet_node,
                "name": str(sheet),
                "containedIn": {"@id": file_id},
                "encodingFormat": XLSX_FORMAT,
            })
        workbook.close()
    return result
