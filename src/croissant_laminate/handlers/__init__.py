"""Handlers that look inside files and produce Croissant record sets.

A handler receives the file's absolute path, its path relative to the dataset
root, the ``@id`` of its FileObject and the SHA-256 of its content (which seeds
its samples). It returns the record sets it found, any extra distributions it
needs (one FileObject per Excel sheet, for example), the problems it met, and,
when the content shows the extension's MIME type is wrong, the right one.

Files without a handler are still listed in the profile's distribution; they
just get no record set.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

# Kinds of problem, from worst to mildest.
FAILED = "failed"     # the file or table has no record set
PARTIAL = "partial"   # profiled up to an error
SKIPPED = "skipped"   # some rows were left out
INFO = "info"         # worth knowing; nothing was lost


def problem(item: str, kind: str, message: str) -> dict:
    """A problem met while profiling ``item`` (a file, a column or a table)."""
    return {"item": item, "kind": kind, "message": message}


def name_list(items: list, limit: int = 8) -> str:
    """A list of names for a message, shortened when long."""
    shown = ", ".join(str(i) for i in items[:limit])
    return shown + (f" and {len(items) - limit} more" if len(items) > limit else "")


@dataclass
class HandlerResult:
    record_sets: list = field(default_factory=list)
    distributions: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    encoding_format: Optional[str] = None


Handler = Callable[[Path, str, str, str], HandlerResult]


def handler_for(rel: str) -> Optional[Handler]:
    """The handler for a file, chosen by its extension, or None."""
    # Imported lazily so that listing-only tasks don't load pandas & co.
    suffix = Path(rel).suffix.lower()
    if suffix in (".csv", ".tsv"):
        from croissant_laminate.handlers.tabular import profile_csv
        return profile_csv
    if suffix == ".xlsx":
        from croissant_laminate.handlers.tabular import profile_excel
        return profile_excel
    if suffix in {".json", ".geojson", ".jsonl", ".ndjson"}:
        from croissant_laminate.handlers.json_records import profile_json
        return profile_json
    if suffix == ".pdf":
        from croissant_laminate.handlers.documents import profile_pdf
        return profile_pdf
    if suffix == ".txt":
        from croissant_laminate.handlers.documents import profile_text
        return profile_text
    return None


CSV_FORMAT = "text/csv"
TSV_FORMAT = "text/tab-separated-values"

# Extension -> MIME type for the types laminate knows. Other files fall back
# to the standard library's guess, then to application/octet-stream.
KNOWN_ENCODING_FORMATS = {
    ".csv": CSV_FORMAT,
    ".tsv": TSV_FORMAT,
    ".sql": "text/sql",
    ".db": "text/sql",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".html": "text/html",
    ".htm": "text/html",
    ".xml": "application/xml",
    ".json": "application/json",
    ".geojson": "application/json",
    # The JSON Lines type Croissant readers recognise.
    ".jsonl": "application/jsonlines",
    ".ndjson": "application/jsonlines",
    ".md": "text/markdown",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".ipynb": "application/x-ipynb+json",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}

# Compression, as the standard library names it -> MIME type. A compressed
# file is labelled as what it is (a gzip stream), not as what it contains.
COMPRESSION_FORMATS = {
    "gzip": "application/gzip",
    "bzip2": "application/x-bzip2",
    "xz": "application/x-xz",
    "compress": "application/x-compress",
    "br": "application/x-brotli",
}
