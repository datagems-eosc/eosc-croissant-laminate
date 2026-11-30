"""Profile a folder and/or databases into one Croissant 1.1 document."""

import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence

from croissant_laminate.context import CONFORMS_TO, CONTEXT
from croissant_laminate.handlers import FAILED, problem
from croissant_laminate.metadata import DatasetMetadata
from croissant_laminate.runner import SerialRunner
from croissant_laminate.scan import folder_distribution, scan_folder
from croissant_laminate.statistics import timestamp
from croissant_laminate.tasks import profile_files_task, profile_table_task

logger = logging.getLogger(__name__)

# Files without a handler are only hashed and listed; they travel in batches
# so that a folder of many small files does not cost one task each.
LISTING_BATCH = 64

# What --no-samples removes: every value that can reproduce an individual
# value of the data. Equal-width histogram edges give min and max away, so the
# histogram goes too.
SAMPLE_STATISTICS = ("topValues", "min", "max", "range", "median", "percentile05", "percentile95", "histogram")
DOCUMENT_VALUES = ("dg:title", "dg:author", "dg:subject", "dg:creator", "dg:producer")
# Under --no-samples, columns with fewer values than this also lose their
# mean and spread (one value's mean is the value).
SMALL_N = 5
SPREAD_STATISTICS = ("mean", "standardDeviation", "variance")


@dataclass
class BakeResult:
    profile: dict
    files_listed: int = 0
    files_profiled: int = 0
    tables_profiled: int = 0
    # Dicts with "item", "kind" (failed, partial, skipped, info) and "message".
    problems: list = field(default_factory=list)

    @property
    def not_profiled(self) -> list:
        return [p for p in self.problems if p["kind"] == FAILED]


def _batches(scan) -> list:
    profiled, listed = [], []
    for f in scan.files:
        item = (f.rel, f.size, f.fileset)
        (profiled if f.profiled else listed).append(item)
    batches = [[item] for item in profiled]
    batches += [listed[i:i + LISTING_BATCH] for i in range(0, len(listed), LISTING_BATCH)]
    return batches


def bake(
    folder: Optional[str | Path] = None,
    databases: Sequence = (),
    metadata: Optional[DatasetMetadata] = None,
    runner=None,
    statement_timeout_ms: int = 30_000,
    max_tables: Optional[int] = None,
    include_examples: bool = True,
    include_samples: bool = True,
) -> BakeResult:
    """Profile ``folder`` and ``databases`` (``DatabaseSource`` objects).

    ``runner`` decides where the work runs; by default, in this process.
    A database with more than ``max_tables`` tables is refused.
    ``include_examples=False`` leaves out every record set's example rows;
    ``include_samples=False`` leaves out sample values, the statistics that can
    reproduce individual values (min, max, range, median, percentiles,
    histogram, most frequent values) and PDF document metadata.
    """
    if folder is None and not databases:
        raise ValueError("Nothing to profile: give a folder, a database, or both")
    runner = runner or SerialRunner()
    metadata = metadata or DatasetMetadata()
    result = BakeResult(profile={})
    distributions: list = []
    record_sets: list = []
    default_name = None

    if folder is not None:
        scan = scan_folder(Path(folder))
        default_name = scan.root.name
        result.problems += [problem(rel, FAILED, "not listed: a link outside the dataset, or not a regular file")
                            for rel in scan.skipped]
        sizes = {f.rel: f.size for f in scan.files}
        batches = _batches(scan)
        logger.info("Profiling %d files in %d tasks with the %s runner", len(scan.files), len(batches), runner.name)
        outcomes = runner.map(profile_files_task, [(str(scan.root), batch) for batch in batches])

        by_rel = {}
        for batch, outcome in zip(batches, outcomes):
            if outcome.ok:
                for item in outcome.value:
                    by_rel[item["rel"]] = item
            else:
                for rel, _, _ in batch:
                    by_rel[rel] = {"rel": rel, "distribution": None, "problems": [problem(rel, FAILED, outcome.error)]}

        listed_folders = {f.rel: f for f in scan.folders}
        file_nodes, extra_nodes = [], []
        for f in scan.files:
            item = by_rel[f.rel]
            result.problems += item.get("problems", [])
            if item.get("distribution") is None:
                folder_entry = listed_folders.get(f.fileset) if f.fileset else None
                if folder_entry and f.rel in folder_entry.files:
                    folder_entry.files.remove(f.rel)
                continue
            result.files_listed += 1
            file_nodes.append(item["distribution"])
            extra_nodes += item.get("distributions", [])
            if item.get("record_sets"):
                result.files_profiled += 1
                record_sets += item["record_sets"]
        distributions += [folder_distribution(f, sizes) for f in scan.folders if f.files]
        distributions += file_nodes + extra_nodes

    if databases:
        from croissant_laminate.handlers.postgres import database_distribution, introspect, skipped_objects

        for source in databases:
            default_name = default_name or source.name
            logger.info("Reading the schema of %s", source.safe_repr)
            schema = introspect(source, statement_timeout_ms)
            if max_tables is not None and len(schema["tables"]) > max_tables:
                raise ValueError(f"{source.name} has {len(schema['tables'])} tables, more than the limit of {max_tables}")
            result.problems += skipped_objects(source, statement_timeout_ms)
            distributions += database_distribution(source, schema)
            outcomes = runner.map(profile_table_task, [
                (source.connection_string(), source.name, table, statement_timeout_ms)
                for table in schema["tables"]
            ])
            for table, outcome in zip(schema["tables"], outcomes):
                if outcome.ok:
                    item = outcome.value
                else:
                    item = {"record_set": None,
                            "problems": [problem(f"{source.name}.{table['name']}", FAILED, outcome.error)]}
                if item["record_set"] is not None:
                    record_sets.append(item["record_set"])
                    result.tables_profiled += 1
                result.problems += item["problems"]

    _stamp(record_sets, timestamp())
    _apply_privacy(record_sets, include_examples, include_samples)
    result.profile = _finite({
        "@context": CONTEXT,
        "@type": "sc:Dataset",
        "conformsTo": CONFORMS_TO,
        **metadata.to_jsonld(default_name or "dataset"),
        "distribution": distributions,
        "recordSet": record_sets,
    })
    return result


def _fields(record_sets: list):
    for record_set in record_sets:
        yield from record_set.get("field", [])


def _stamp(record_sets: list, when: str):
    """One generatedAt for the whole run, whichever task computed the statistics."""
    for f in _fields(record_sets):
        statistics = f.get("statistics")
        if statistics and "generatedAt" in statistics:
            statistics["generatedAt"] = when


def _apply_privacy(record_sets: list, include_examples: bool, include_samples: bool):
    for record_set in record_sets:
        if not include_examples:
            record_set.pop("examples", None)
        if include_samples:
            continue
        for key in DOCUMENT_VALUES:
            record_set.pop(key, None)
        for f in record_set.get("field", []):
            f.pop("sample", None)
            statistics = f.get("statistics")
            if not statistics:
                continue
            for key in SAMPLE_STATISTICS:
                statistics.pop(key, None)
            if statistics.get("rowCount", 0) < SMALL_N:
                for key in SPREAD_STATISTICS:
                    statistics.pop(key, None)


def _finite(value):
    """NaN and infinities (from data values) as null, so the output is valid JSON."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_finite(v) for v in value]
    return value
