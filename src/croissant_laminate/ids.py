"""Deterministic, readable node identifiers.

Every node gets an ``@id`` derived from what it describes, so profiling the
same input twice yields the same identifiers. The identifiers are relative
IRIs; a profile defines no base, so they resolve against the profile's own
location.
"""

from urllib.parse import quote


def _part(value: str) -> str:
    return quote(value, safe="/._-~")


def file_id(rel: str) -> str:
    return "file/" + _part(rel)


def fileset_id(rel_dir: str) -> str:
    return "fileset/" + _part(rel_dir)


def sheet_id(rel: str, sheet: str) -> str:
    return f"{file_id(rel)}/sheet/{_part(sheet)}"


def database_id(name: str) -> str:
    return "database/" + _part(name)


def table_id(database: str, table: str) -> str:
    return f"{database_id(database)}/table/{_part(table)}"


def recordset_id(subject_id: str) -> str:
    """Record set of a file, sheet or table, keyed by that subject's id."""
    return "recordset/" + subject_id


def field_id(recordset: str, name: str) -> str:
    return f"{recordset}/field/{_part(name)}"


def statistics_id(field: str) -> str:
    return field + "/statistics"
