"""JSON and JSON Lines files.

A JSON file is profiled as a table whose columns are JSONPaths. laminate first
works out where the records are (the *record path*), then streams every record
once, flattening it into leaf paths such as ``location.lat`` or
``readings[*].temp_c`` and feeding each path's values into the same
accumulators used for CSV columns. A second pass bins numeric paths into
histograms.

A record where a key is absent counts as missing, like one where it is
``null``. For a path under an array the counts are over array elements.
Files are never loaded whole: JSON is parsed incrementally with ``ijson`` and
JSON Lines line by line.

Ported from the DataGEMS dataset profiler, without its LLM enrichments.
"""

import codecs
import io
import json
import logging
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Optional

import ijson
import pandas as pd

from croissant_laminate import ids
from croissant_laminate.encoding import resolve_encoding
from croissant_laminate.handlers import FAILED, INFO, PARTIAL, HandlerResult, name_list, problem
from croissant_laminate.statistics import (
    BOOLEAN, ISO_DATE, ISO_DATETIME, NUMERIC, TEXT, ColumnAccumulator, ColumnStatistics, FileBudget, Reservoir,
    sample_seed,
)

logger = logging.getLogger(__name__)

JSON_LINES_SUFFIXES = {".jsonl", ".ndjson"}

# Layouts a file can have; see dg:jsonShape.
ARRAY_OF_RECORDS = "array_of_records"
JSON_LINES = "json_lines"
WRAPPED_RECORDS = "wrapped_records"
SINGLE_DOCUMENT = "single_document"
INVALID = "invalid"

# Parser events read while looking for the records.
DETECT_EVENT_LIMIT = 1_000_000
# Records read up front to spot objects used as maps.
MAP_DETECT_RECORDS = 1_000
# A nested object with more distinct keys than this, each in only a small
# share of the objects, is a map ({"2019": …, "2020": …}): its keys are data.
MAP_MIN_KEYS = 50
MAP_MAX_MEDIAN_KEY_SHARE = 0.10
# ... or with at least this many distinct keys that nearly all look like
# values rather than names: dates, numbers, UUIDs, hex ids.
MAP_MIN_DATA_KEYS = 10
MAP_MIN_DATA_KEY_SHARE = 0.9
_DATA_KEY = re.compile(
    r"^(\d{4}-\d{2}(-\d{2})?([T ][\d:.]+Z?)?"
    r"|-?\d+(\.\d+)?"
    r"|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    r"|[0-9a-fA-F]{16,})$"
)
# Paths beyond MAX_PATHS are dropped; containers nested deeper than MAX_DEPTH
# become a single opaque field.
MAX_PATHS = 300
MAX_DEPTH = 8
# Values buffered per path before being handed to the accumulators.
FLUSH_EVERY = 10_000
EXAMPLE_RECORDS = 3
EXAMPLE_LIST_ITEMS = 3
EXAMPLE_STRING_CHARS = 200
MAX_METADATA_ENTRIES = 20
MAX_METADATA_VALUE_CHARS = 200
# Most frequent values are reported for fields with at most this many
# distinct values.
TOP_VALUES = 10
TOP_VALUES_MAX_UNIQUE = 50
TOP_VALUES_TRACK_CAP = 1_000
# Text fields averaging at least this many characters are long text, not facets.
LONG_TEXT_MIN_AVG_CHARS = 120

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# Non-standard numbers that Python's json module writes by default.
_NON_STANDARD = re.compile(rb"(?<![\w\"])(NaN|-?Infinity)(?![\w\"])")

# Path components; a relative path is a tuple of them.
ITEM = ("item",)
WILDCARD = ("key", "*")


# -- reading -------------------------------------------------------------------

class _Utf8Reader(io.RawIOBase):
    """A text file re-encoded as UTF-8 bytes on the fly, for ijson."""

    def __init__(self, path: str, encoding: str):
        self._text = open(path, "r", encoding=encoding, newline="")
        self._pending = b""

    def readable(self):
        return True

    def readinto(self, buffer):
        while not self._pending:
            chunk = self._text.read(64 * 1024)
            if not chunk:
                return 0
            self._pending = chunk.encode("utf-8")
        n = min(len(buffer), len(self._pending))
        buffer[:n] = self._pending[:n]
        self._pending = self._pending[n:]
        return n

    def close(self):
        self._text.close()
        super().close()


def _open_utf8(path: str, encoding: str):
    """Binary UTF-8 stream of the file, any byte-order mark skipped."""
    if encoding in ("utf-8-sig", "utf-8"):
        handle = open(path, "rb")
        if handle.read(len(codecs.BOM_UTF8)) != codecs.BOM_UTF8:
            handle.seek(0)
        return handle
    return io.BufferedReader(_Utf8Reader(path, encoding))


# -- structure detection ----------------------------------------------------------

@dataclass
class _Structure:
    shape: str
    record_path: str = "$"
    ijson_prefix: Optional[str] = None   # None for JSON Lines
    dialect: Optional[str] = None
    document_metadata: dict = field(default_factory=dict)
    parse_errors: int = 0
    error: Optional[str] = None


def _render_path(base: str, components) -> str:
    out = base
    for comp in components:
        if comp == ITEM:
            out += "[*]"
        elif comp == WILDCARD:
            out += ".*"
        else:
            key = comp[1]
            if _IDENTIFIER.match(key):
                out += "." + key
            else:
                out += "['" + key.replace("\\", "\\\\").replace("'", "\\'") + "']"
    return out


def _display_name(components) -> str:
    out = ""
    for comp in components:
        if comp == ITEM:
            out += "[*]"
        else:
            out += ("." if out else "") + comp[1]
    return out or "value"


def _looks_like_json_lines(path: str, encoding: str) -> bool:
    """A .json file whose first two non-empty lines each parse alone."""
    parsed = 0
    with open(path, "r", encoding=encoding, errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                json.loads(line)
            except ValueError:
                return False
            parsed += 1
            if parsed == 2:
                return True
    return False


def _dialect(root_keys: set, root_type_value) -> Optional[str]:
    if root_type_value in ("FeatureCollection", "Feature"):
        return "geojson"
    if "@context" in root_keys:
        return "json-ld"
    if "$schema" in root_keys:
        return "json-schema"
    if "openapi" in root_keys or "swagger" in root_keys:
        return "openapi"
    return None


def _detect_structure(path: str, encoding: str, is_lines: bool) -> _Structure:
    if is_lines:
        return _Structure(shape=JSON_LINES)

    frames: list = []
    array_counts: Counter = Counter()
    array_prefixes: dict = {}
    root_kind = None
    root_keys: set = set()
    root_type_value = None
    metadata: dict = {}

    def position():
        if not frames:
            return ()
        top = frames[-1]
        if top["kind"] == "map":
            return top["base"] + (("key", top["key"]),)
        return top["base"] + (ITEM,)

    try:
        with _open_utf8(path, encoding) as handle:
            for n, (prefix, event, value) in enumerate(ijson.parse(handle, use_float=True)):
                if n >= DETECT_EVENT_LIMIT:
                    break
                if event == "map_key":
                    frames[-1]["key"] = value
                    if len(frames) == 1:
                        root_keys.add(value)
                    continue
                if event in ("end_map", "end_array"):
                    frames.pop()
                    continue
                pos = position()
                if root_kind is None:
                    root_kind = event
                if event in ("start_map", "start_array"):
                    if event == "start_map" and frames and frames[-1]["kind"] == "array":
                        array_path = frames[-1]["base"]
                        array_counts[array_path] += 1
                        array_prefixes.setdefault(array_path, prefix)
                    frames.append({"kind": "map" if event == "start_map" else "array", "base": pos, "key": None})
                    continue
                if pos == (("key", "type"),):
                    root_type_value = value
                if pos and ITEM not in pos and len(metadata) < MAX_METADATA_ENTRIES:
                    text = value if isinstance(value, str) else json.dumps(value)
                    metadata[_render_path("$", pos)] = text[:MAX_METADATA_VALUE_CHARS]
    except ijson.JSONError as e:
        if _looks_like_json_lines(path, encoding):
            logger.info("%s holds one document per line, reading it as JSON Lines", path)
            return _Structure(shape=JSON_LINES)
        if root_kind is None:
            logger.info("Invalid JSON in %s: %s", path, _error_text(e))
            return _Structure(shape=INVALID, parse_errors=1, error=_error_text(e))
        logger.info("%s is invalid part-way, profiling it up to the error: %s", path, _error_text(e))
        parse_errors = 1
        error = _error_text(e)
    else:
        parse_errors = 0
        error = None

    dialect = _dialect(root_keys, root_type_value)
    if root_kind == "start_array":
        return _Structure(shape=ARRAY_OF_RECORDS, record_path="$[*]", ijson_prefix="item",
                          dialect=dialect, parse_errors=parse_errors, error=error)
    if root_kind == "start_map" and array_counts:
        # The outermost array of objects wins; among several at the same
        # nesting, the one with the most objects.
        chosen = min(array_counts, key=lambda p: (sum(1 for c in p if c == ITEM), -array_counts[p], len(p)))
        return _Structure(shape=WRAPPED_RECORDS, record_path=_render_path("$", chosen) + "[*]",
                          ijson_prefix=array_prefixes[chosen], dialect=dialect,
                          document_metadata=metadata, parse_errors=parse_errors, error=error)
    return _Structure(shape=SINGLE_DOCUMENT, record_path="$", ijson_prefix="",
                      dialect=dialect, parse_errors=parse_errors, error=error)


def _error_text(error: Exception) -> str:
    # ijson's messages continue with a caret diagram that quotes the file:
    # keep the first line only, so no data ends up in problems or logs.
    lines = str(error).strip().splitlines()
    return (lines[0] if lines else type(error).__name__)[:200]


# -- per-path accumulation -------------------------------------------------------

def _is_map(key_counts: Counter, n_objects: int) -> bool:
    distinct = len(key_counts)
    if distinct >= MAP_MIN_DATA_KEYS:
        data_like = sum(1 for k in key_counts if _DATA_KEY.match(k))
        if data_like / distinct >= MAP_MIN_DATA_KEY_SHARE:
            return True
    if distinct > MAP_MIN_KEYS:
        shares = sorted(n / n_objects for n in key_counts.values())
        if shares[len(shares) // 2] < MAP_MAX_MEDIAN_KEY_SHARE:
            return True
    return False


def _json_type(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number" if math.isfinite(value) else "null"
    if isinstance(value, str):
        return "string"
    return "object" if isinstance(value, dict) else "array"


class _PathAccumulator:
    """Everything gathered for one leaf path.

    Values are split by family -- numbers, booleans, text -- each with its own
    accumulator. The field's statistics come from the family holding most of
    its values; minority values show up in ``jsonTypes``.
    """

    def __init__(self, budget: FileBudget, seed_of):
        self.types: Counter = Counter()
        self._buffers = {NUMERIC: [], BOOLEAN: [], TEXT: []}
        self.accumulators: dict = {}
        self.samples: dict = {}
        self._budget = budget
        self._seed_of = seed_of   # family -> sample seed
        self.top: Counter = Counter()
        self.top_capped = False
        self.text_chars = 0
        # Strings that are ISO dates / ISO date-times, for the field's type.
        self.iso_dates = 0
        self.iso_datetimes = 0

    def add(self, value):
        kind = _json_type(value)
        self.types[kind] += 1
        if kind == "null":
            return
        if kind == "boolean":
            family = BOOLEAN
        elif kind in ("integer", "number"):
            family = NUMERIC
        else:
            family = TEXT
            if kind != "string":   # a container cut off at MAX_DEPTH
                value = json.dumps(value, ensure_ascii=False)
            elif ISO_DATE.match(value):
                self.iso_dates += 1
            elif ISO_DATETIME.match(value):
                self.iso_datetimes += 1
            self.text_chars += len(value)
        self._buffers[family].append(value)
        if family != NUMERIC and not self.top_capped:
            self.top[value] += 1
            if len(self.top) > TOP_VALUES_TRACK_CAP:
                self.top_capped = True
                self.top.clear()
        if len(self._buffers[family]) >= FLUSH_EVERY:
            self._flush(family)

    def add_histogram_value(self, value):
        if _json_type(value) in ("integer", "number"):
            self._buffers[NUMERIC].append(value)
            if len(self._buffers[NUMERIC]) >= FLUSH_EVERY:
                self.flush_histogram()

    @staticmethod
    def _series(family: str, values: list) -> pd.Series:
        if family == NUMERIC:
            if all(isinstance(v, int) for v in values):
                try:
                    return pd.Series(values, dtype="int64")
                except OverflowError:
                    pass
            return pd.Series(values, dtype="float64")
        if family == BOOLEAN:
            return pd.Series(values, dtype=bool)
        return pd.Series(values, dtype=object)

    def _flush(self, family: str):
        values = self._buffers[family]
        if not values:
            return
        if family not in self.accumulators:
            self.accumulators[family] = ColumnAccumulator(family, self._budget)
            self.samples[family] = Reservoir(self._seed_of(family))
        self.accumulators[family].update(self._series(family, values))
        self.samples[family].add_many(values)
        self._buffers[family] = []

    def flush(self):
        for family in (NUMERIC, BOOLEAN, TEXT):
            self._flush(family)

    def flush_histogram(self):
        values = self._buffers[NUMERIC]
        if values:
            self.accumulators[NUMERIC].update_histogram(self._series(NUMERIC, values))
            self._buffers[NUMERIC] = []

    def is_long_text(self) -> bool:
        strings = self.types["string"]
        return bool(strings) and self.text_chars / strings >= LONG_TEXT_MIN_AVG_CHARS

    @property
    def non_null(self) -> int:
        return sum(n for kind, n in self.types.items() if kind != "null")

    def family(self) -> Optional[str]:
        counts = {
            NUMERIC: self.types["integer"] + self.types["number"],
            BOOLEAN: self.types["boolean"],
            TEXT: self.types["string"] + self.types["object"] + self.types["array"],
        }
        if not any(counts.values()):
            return None
        # Ties go to numbers, then text: their statistics say more.
        return max((NUMERIC, TEXT, BOOLEAN), key=lambda f: counts[f])

    def needs_histogram(self) -> bool:
        acc = self.accumulators.get(NUMERIC)
        return self.family() == NUMERIC and acc is not None and acc.needs_histogram()


# -- the profile --------------------------------------------------------------------

class _JsonProfile:
    def __init__(self, path: Path, file_sha256: str = ""):
        self.path = str(path)
        self.file_sha256 = file_sha256
        self.budget = FileBudget()
        self.is_lines = path.suffix.lower() in JSON_LINES_SUFFIXES
        self.encoding = resolve_encoding(path)
        self.record_count = 0
        self.max_depth = 0
        self.paths_truncated = False
        self._paths: dict = {}
        self._map_paths: set = set()
        self._repeat_counts: Counter = Counter()
        self._key_sets: Counter = Counter()
        self._key_sets_capped = False
        self.examples: list = []

        self.structure = _detect_structure(self.path, self.encoding, self.is_lines)
        if self.structure.shape == JSON_LINES:
            self.is_lines = True
        self.parse_errors = self.structure.parse_errors
        self.error = self.structure.error
        if self.structure.shape != INVALID:
            self._scan()

    def _iter_records(self, limit: Optional[int] = None, count_errors: bool = False) -> Iterator:
        count = 0
        if self.is_lines:
            decode_as = "utf-8-sig" if self.encoding.startswith("utf-8") else self.encoding
            with open(self.path, "rb") as handle:
                for raw in handle:
                    if limit is not None and count >= limit:
                        return
                    line = raw.decode(decode_as, errors="replace").strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                    except ValueError as e:
                        if count_errors:
                            self.parse_errors += 1
                            self.error = self.error or _error_text(e)
                        continue
                    count += 1
                    yield record
            return
        try:
            with _open_utf8(self.path, self.encoding) as handle:
                for record in ijson.items(handle, self.structure.ijson_prefix, use_float=True):
                    if limit is not None and count >= limit:
                        return
                    count += 1
                    yield record
        except ijson.JSONError as e:
            if count_errors and self.parse_errors == 0:
                self.parse_errors = 1
                self.error = _error_text(e)
                logger.info("%s is invalid part-way, profiled the %d records before the error: %s",
                            self.path, count, _error_text(e))

    def _detect_map_paths(self):
        objects: Counter = Counter()
        keys: dict = defaultdict(Counter)

        def walk(value, rel, depth):
            if depth > MAX_DEPTH:
                return
            if isinstance(value, dict):
                if rel:   # the record itself is never a map
                    objects[rel] += 1
                    if len(keys[rel]) <= 10 * MAP_MIN_KEYS:
                        keys[rel].update(value.keys())
                for k, v in value.items():
                    walk(v, rel + (("key", k),), depth + 1)
            elif isinstance(value, list):
                for v in value:
                    walk(v, rel + (ITEM,), depth + 1)

        for record in self._iter_records(limit=MAP_DETECT_RECORDS):
            walk(record, (), 1)
        for rel, key_counts in keys.items():
            if _is_map(key_counts, objects[rel]):
                self._map_paths.add(rel)

    def _walk(self, value, rel, depth, histogram_only=False):
        if isinstance(value, (dict, list)) and depth <= MAX_DEPTH:
            if not histogram_only:
                self.max_depth = max(self.max_depth, depth)
            if isinstance(value, dict):
                collapse = rel in self._map_paths
                if collapse and not histogram_only:
                    self._repeat_counts[rel + (WILDCARD,)] += len(value)
                for k, v in value.items():
                    self._walk(v, rel + (WILDCARD if collapse else ("key", k),), depth + 1, histogram_only)
            else:
                arr = rel + (ITEM,)
                if not histogram_only:
                    self._repeat_counts[arr] += len(value)
                for v in value:
                    self._walk(v, arr, depth + 1, histogram_only)
            return
        # A leaf: a scalar, or a container cut off at MAX_DEPTH.
        acc = self._paths.get(rel)
        if histogram_only:
            if acc is not None and acc.needs_histogram():
                acc.add_histogram_value(value)
            return
        if acc is None:
            if len(self._paths) >= MAX_PATHS:
                self.paths_truncated = True
                return
            name = _display_name(rel)
            acc = self._paths[rel] = _PathAccumulator(
                self.budget, lambda family, name=name: sample_seed(self.file_sha256, f"{name}\0{family}"))
        acc.add(value)

    def _scan(self):
        self._detect_map_paths()
        for record in self._iter_records(count_errors=True):
            self.record_count += 1
            if isinstance(record, dict) and not self._key_sets_capped:
                self._key_sets[frozenset(record.keys())] += 1
                if len(self._key_sets) > 10_000:
                    self._key_sets_capped = True
            if len(self.examples) < EXAMPLE_RECORDS:
                self.examples.append(_preview(record))
            self._walk(record, (), 1)
        for acc in self._paths.values():
            acc.flush()

        if any(acc.needs_histogram() for acc in self._paths.values()):
            for record in self._iter_records():
                self._walk(record, (), 1, histogram_only=True)
            for acc in self._paths.values():
                if acc.needs_histogram():
                    acc.flush_histogram()

    def _total_for(self, rel) -> int:
        """Rows a path could have had: records, or elements of its innermost array."""
        for i in range(len(rel) - 1, -1, -1):
            if rel[i] in (ITEM, WILDCARD):
                return self._repeat_counts[rel[: i + 1]]
        return self.record_count

    @property
    def schema_consistency_percentage(self) -> Optional[float]:
        if not self._key_sets or self.record_count == 0:
            return None
        return round(100 * max(self._key_sets.values()) / self.record_count, 2)

    def fields(self, recordset_id: str, file_id: str) -> list:
        return [
            _field_dict(rel, acc, self.structure.record_path, self._total_for(rel), recordset_id, file_id,
                        is_lines=self.is_lines)
            for rel, acc in self._paths.items()
        ]


def _preview(value, depth: int = 0):
    """A record shortened for display: lists to a few items, long strings cut."""
    if isinstance(value, dict):
        return {k: _preview(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        items = [_preview(v, depth + 1) for v in value[:EXAMPLE_LIST_ITEMS]]
        if len(value) > EXAMPLE_LIST_ITEMS:
            items.append(f"… {len(value) - EXAMPLE_LIST_ITEMS} more")
        return items
    if isinstance(value, str) and len(value) > EXAMPLE_STRING_CHARS:
        return value[:EXAMPLE_STRING_CHARS] + "…"
    return value


def _text_data_type(acc: "_PathAccumulator") -> str:
    """sc:Date or sc:DateTime when every value is an ISO 8601 date (date-time), else sc:Text."""
    text_values = acc.types["string"] + acc.types["object"] + acc.types["array"]
    if text_values and acc.iso_dates == text_values:
        return "sc:Date"
    if text_values and acc.iso_datetimes == text_values:
        return "sc:DateTime"
    return "sc:Text"


def _top_values(acc: _PathAccumulator, family: Optional[str], non_null: int):
    """Most frequent values of a low-cardinality text or boolean field."""
    if family not in (TEXT, BOOLEAN) or acc.top_capped or not acc.top or acc.is_long_text():
        return None
    if len(acc.top) > TOP_VALUES_MAX_UNIQUE or len(acc.top) >= non_null:
        return None
    return [{"value": value, "count": count} for value, count in acc.top.most_common(TOP_VALUES)]


def _extract(rel, record_path: str, is_lines: bool) -> dict:
    # Croissant readers load JSON Lines as a table of top-level keys, so a
    # top-level key is a column there; everything else is a JSONPath.
    if is_lines and len(rel) == 1 and rel[0] not in (ITEM, WILDCARD):
        return {"column": rel[0][1]}
    return {"jsonPath": _render_path(record_path, rel)}


def _field_dict(rel, acc: _PathAccumulator, record_path: str, total: int, recordset_id: str, file_id: str,
                is_lines: bool = False) -> dict:
    family = acc.family()
    non_null = acc.non_null
    missing = max(total - non_null, 0)
    json_types = dict(sorted(((k, v) for k, v in acc.types.items() if k != "null"), key=lambda kv: -kv[1]))

    if family is None:
        data_type, sample = "sc:Text", []
        statistics = ColumnStatistics(row_count=0, unique_count=0)
    else:
        chosen = acc.accumulators[family]
        sample = list(acc.samples[family].items)
        if family == BOOLEAN:
            # True/false counts in topValues say more than a mean would.
            data_type = "sc:Boolean"
            statistics = ColumnStatistics(unique_count=chosen.unique_count())
        else:
            statistics = chosen.build_statistics()
            data_type = _text_data_type(acc) if family == TEXT else chosen.numeric_data_type()

    # Counts over the whole field: absent keys and nulls are missing.
    statistics.row_count = non_null
    statistics.missing_count = missing
    statistics.missing_percentage = float(missing / total * 100) if total else 0.0
    statistics.json_types = json_types
    statistics.top_values = _top_values(acc, family, non_null)

    name = _display_name(rel)
    fid = ids.field_id(recordset_id, name)
    return {
        "@type": "cr:Field",
        "@id": fid,
        "name": name,
        "dataType": data_type,
        "source": {"fileObject": {"@id": file_id}, "extract": _extract(rel, record_path, is_lines)},
        # Croissant 1.1: a path under an array yields an array per record.
        "isArray": any(c in (ITEM, WILDCARD) for c in rel),
        "sample": sample,
        "statistics": statistics.to_dict(fid),
    }


def _count(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def _non_standard_hint(path: str) -> str:
    with open(path, "rb") as handle:
        head = handle.read(1 << 20)
    if _NON_STANDARD.search(head):
        return " (it contains NaN or Infinity, which are not valid JSON)"
    return ""


def profile_json(path: Path, rel: str, file_id: str, file_sha256: str = "") -> HandlerResult:
    profile = _JsonProfile(path, file_sha256)
    problems = []
    if profile.encoding.lower().replace("_", "-") not in ("utf-8", "utf-8-sig", "ascii"):
        problems.append(problem(rel, INFO, f"encoded as {profile.encoding}: profiled, but Croissant readers such "
                                           "as mlcroissant read UTF-8 only"))
    if profile.structure.shape == INVALID or (profile.parse_errors and profile.record_count == 0):
        problems.append(problem(rel, FAILED, f"not valid JSON{_non_standard_hint(profile.path)}: {profile.error}"))
        return HandlerResult(problems=problems)
    if profile.parse_errors:
        if profile.is_lines:
            message = (f"{_count(profile.parse_errors, 'line is', 'lines are')} not valid JSON and "
                       f"{'was' if profile.parse_errors == 1 else 'were'} left out: {profile.error}")
        else:
            message = (f"invalid JSON after {profile.record_count} records; profiled the records before the "
                       f"error{_non_standard_hint(profile.path)}: {profile.error}")
        problems.append(problem(rel, PARTIAL, message))
    if profile.paths_truncated:
        problems.append(problem(rel, INFO, f"more than {MAX_PATHS} distinct paths; the rest are not profiled"))

    recordset_id = ids.recordset_id(file_id)
    fields = profile.fields(recordset_id, file_id)
    approximate = [f["name"] for f, acc in zip(fields, profile._paths.values())
                   if any(a.approximate for a in acc.accumulators.values())]
    if approximate:
        problems.append(problem(rel, INFO, "quantiles of " + name_list(approximate) + " are t-digest estimates: "
                                           "the file holds more numeric values than are kept for exact quantiles"))
    uncounted = [f["name"] for f, acc in zip(fields, profile._paths.values())
                 if acc.family() and acc.accumulators[acc.family()].unique_dropped]
    if uncounted:
        problems.append(problem(rel, INFO, "uniqueCount left out for " + name_list(uncounted)
                                           + ": too many distinct values to count exactly"))
    record_set = {
        "@type": ["cr:RecordSet", "dg:JsonRecordSet"],
        "@id": recordset_id,
        "name": Path(rel).stem,
        "recordPath": profile.structure.record_path,
        "jsonShape": profile.structure.shape,
        "recordCount": profile.record_count,
        "maxDepth": profile.max_depth,
        "field": fields,
        # cr:examples is an @json literal.
        "examples": json.loads(json.dumps(profile.examples, ensure_ascii=False, default=str)),
    }
    consistency = profile.schema_consistency_percentage
    if consistency is not None:
        record_set["schemaConsistencyPercentage"] = consistency
    return HandlerResult(record_sets=[record_set], problems=problems)
