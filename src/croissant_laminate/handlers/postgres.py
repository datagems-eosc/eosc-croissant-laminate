"""PostgreSQL and TimescaleDB databases.

Supported: the base tables of the ``public`` schema (a partitioned table is
profiled through its parent), their columns and primitive types, up to three
distinct sample values per column (the smallest among the first 1000 rows) and
the first 30 rows of each table as examples. Rows are read in primary-key order
when the table has one, so its samples and examples are reproducible. Not
supported, and reported as skipped: views, materialized views, foreign tables,
partitions, and the tables of other schemas. Column statistics and primary and
foreign keys are not in the output (keys are read only for the schema checksum).

Every session is read-only and has a statement timeout. A password given in
the connection URI is used to connect but never written to the profile.
"""

import hashlib
import json
import logging
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from croissant_laminate import ids
from croissant_laminate.handlers import INFO, problem

logger = logging.getLogger(__name__)

SCHEMA = "public"
SAMPLE_VALUES = 3
SAMPLE_SCAN_ROWS = 1000
EXAMPLE_ROWS = 30
DEFAULT_STATEMENT_TIMEOUT_MS = 30_000

_SCHEMES = {
    "postgresql": "PostgreSQL",
    "postgres": "PostgreSQL",
    "postgresql+psycopg2": "PostgreSQL",
    "timescaledb": "TimescaleDB",
}

# information_schema.columns.data_type -> Croissant dataType. Anything else
# (character types, uuid, json, arrays, user-defined types, ...) is sc:Text.
_TYPE_MAP = {
    "smallint": "sc:Integer",
    "integer": "sc:Integer",
    "bigint": "sc:Integer",
    "real": "sc:Float",
    "double precision": "sc:Float",
    "numeric": "sc:Float",
    "decimal": "sc:Float",
    "boolean": "sc:Boolean",
    "date": "sc:Date",
    "timestamp without time zone": "sc:DateTime",
    "timestamp with time zone": "sc:DateTime",
    "time without time zone": "sc:Time",
    "time with time zone": "sc:Time",
}


def croissant_data_type(pg_type: str) -> str:
    return _TYPE_MAP.get((pg_type or "").lower(), "sc:Text")


class DatabaseError(ValueError):
    pass


@dataclass
class DatabaseSource:
    """A database to profile, from a URI such as postgresql://user@host:5432/db."""

    uri: str
    password: Optional[str] = None

    def __post_init__(self):
        try:
            url = make_url(self.uri)
        except Exception as e:  # noqa: BLE001 - re-raised with a clear message
            raise DatabaseError(f"Not a valid database URI: {e}") from None
        if url.drivername not in _SCHEMES:
            raise DatabaseError(
                f"Unsupported database {url.drivername!r}: laminate supports PostgreSQL and TimescaleDB "
                "(postgresql://, timescaledb://)"
            )
        if not url.database:
            raise DatabaseError("The database URI names no database")
        self.engine_label = _SCHEMES[url.drivername]
        self._url = url.set(drivername="postgresql+psycopg2")
        if self.password is not None:
            self._url = self._url.set(password=self.password)

    @property
    def name(self) -> str:
        return self._url.database

    @property
    def public_url(self) -> str:
        """Where the data lives, without user or password."""
        host = self._url.host or "localhost"
        port = self._url.port or 5432
        return f"postgresql://{host}:{port}/{self._url.database}"

    @property
    def safe_repr(self) -> str:
        return self._url.render_as_string(hide_password=True)

    def connection_string(self) -> str:
        """The full URI, password included, for the worker that connects."""
        return self._url.render_as_string(hide_password=False)


def _engine(connection_string: str, statement_timeout_ms: int):
    options = (
        f"-c statement_timeout={int(statement_timeout_ms)}"
        " -c default_transaction_read_only=on"
        f" -c search_path={SCHEMA}"
    )
    return create_engine(connection_string, poolclass=NullPool, connect_args={"options": options})


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def introspect(source: DatabaseSource, statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS) -> dict:
    """Tables, columns, types and keys of the public schema, in a stable order."""
    engine = _engine(source.connection_string(), statement_timeout_ms)
    try:
        with engine.connect() as conn:
            # Ordinary and partitioned tables; partitions are read through their parent.
            base_tables = set(conn.execute(text(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = :schema AND c.relkind IN ('r', 'p') AND NOT c.relispartition"
            ), {"schema": SCHEMA}).scalars().all())
            columns = conn.execute(text(
                "SELECT table_name, column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = :schema ORDER BY table_name, ordinal_position"
            ), {"schema": SCHEMA}).all()
            keys = conn.execute(text(
                "SELECT tc.constraint_type, tc.table_name, kcu.column_name, "
                "ccu.table_name AS foreign_table, ccu.column_name AS foreign_column "
                "FROM information_schema.table_constraints tc "
                "JOIN information_schema.key_column_usage kcu "
                "  ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema "
                "LEFT JOIN information_schema.constraint_column_usage ccu "
                "  ON tc.constraint_type = 'FOREIGN KEY' "
                "  AND ccu.constraint_name = tc.constraint_name AND ccu.table_schema = tc.table_schema "
                "WHERE tc.table_schema = :schema AND tc.constraint_type IN ('PRIMARY KEY', 'FOREIGN KEY') "
                "ORDER BY tc.table_name, kcu.column_name"
            ), {"schema": SCHEMA}).all()
    finally:
        engine.dispose()

    tables: dict = {}
    for table, column, data_type in columns:
        if table not in base_tables:
            continue
        tables.setdefault(table, {"name": table, "columns": [], "primary_key": [], "foreign_keys": []})
        tables[table]["columns"].append({"name": column, "data_type": data_type})
    for kind, table, column, foreign_table, foreign_column in keys:
        if table not in tables:
            continue
        if kind == "PRIMARY KEY":
            tables[table]["primary_key"].append(column)
        else:
            tables[table]["foreign_keys"].append(
                {"column": column, "foreign_table": foreign_table, "foreign_column": foreign_column}
            )
    return {"schema": SCHEMA, "tables": [tables[name] for name in sorted(tables)]}


def schema_checksum(schema: dict) -> str:
    """SHA-256 of the canonical JSON of the introspected schema.

    A database has no file content to hash. The checksum identifies the
    structure that was profiled, so a changed schema yields a changed value.
    """
    canonical = json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def database_distribution(source: DatabaseSource, schema: dict) -> list:
    db_node = ids.database_id(source.name)
    nodes = [{
        "@type": ["cr:FileObject", "dg:DatabaseConnection"],
        "@id": db_node,
        "name": source.name,
        "contentUrl": source.public_url,
        "encodingFormat": "text/sql",
        "sha256": schema_checksum(schema),
    }]
    for table in schema["tables"]:
        nodes.append({
            "@type": "cr:FileObject",
            "@id": ids.table_id(source.name, table["name"]),
            "name": table["name"],
            "containedIn": {"@id": db_node},
            "contentUrl": f"{source.name}.{SCHEMA}.{table['name']}",
            "encodingFormat": "text/sql",
        })
    return nodes


# Schemas that hold the system's or an extension's objects, not user data.
_SYSTEM_SCHEMAS = {"information_schema", "timescaledb_information", "timescaledb_experimental",
                   "topology", "tiger", "tiger_data"}
_SYSTEM_PREFIXES = ("pg_", "_timescaledb")
_KIND_NAMES = {"v": "view", "m": "materialized view", "f": "foreign table"}


def skipped_objects(source: DatabaseSource, statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS) -> list:
    """Problems naming what is not profiled: views, partitions, other schemas' tables."""
    engine = _engine(source.connection_string(), statement_timeout_ms)
    try:
        with engine.connect() as conn:
            objects = conn.execute(text(
                "SELECT n.nspname, c.relname, c.relkind, c.relispartition FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') ORDER BY n.nspname, c.relname"
            )).all()
            extension_schemas = set(conn.execute(text(
                "SELECT n.nspname FROM pg_namespace n JOIN pg_depend d "
                "ON d.classid = 'pg_namespace'::regclass AND d.objid = n.oid "
                "AND d.refclassid = 'pg_extension'::regclass AND d.deptype = 'e'"
            )).scalars().all())
    finally:
        engine.dispose()

    in_public: dict = {}
    other_schemas: dict = {}
    for schema, name, kind, is_partition in objects:
        if schema == SCHEMA:
            if kind in _KIND_NAMES:
                in_public.setdefault(_KIND_NAMES[kind] + "s", []).append(name)
            elif is_partition:
                in_public.setdefault("partitions (profiled through their parent)", []).append(name)
            continue
        if schema in _SYSTEM_SCHEMAS or schema.startswith(_SYSTEM_PREFIXES) or schema in extension_schemas:
            continue
        if kind in ("r", "p") and not is_partition:
            other_schemas[schema] = other_schemas.get(schema, 0) + 1

    problems = []
    for what, names in in_public.items():
        problems.append(problem(source.name, INFO, f"not profiled: {what} " + ", ".join(names)))
    if other_schemas:
        listed = ", ".join(f"{schema} ({count} table{'' if count == 1 else 's'})"
                           for schema, count in sorted(other_schemas.items()))
        problems.append(problem(source.name, INFO, f"only the {SCHEMA} schema is profiled; not profiled: {listed}"))
    return problems


def _sample_text(value) -> str:
    """A sample value as text: JSON for json/jsonb values and arrays, else its string form."""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, default=str)
    if isinstance(value, (bytes, memoryview)):
        return "\\x" + bytes(value).hex()
    return str(value)


def _example_value(value):
    if isinstance(value, (bytes, memoryview)):
        return "\\x" + bytes(value).hex()
    return value


def profile_table(connection_string: str, database: str, table: dict,
                  statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS) -> dict:
    """The record set of one table: columns, samples and example rows."""
    table_node = ids.table_id(database, table["name"])
    recordset = ids.recordset_id(table_node)
    qualified = f"{quote_ident(SCHEMA)}.{quote_ident(table['name'])}"
    # Primary-key order makes samples and examples reproducible; without a key,
    # no order is imposed (ordering by ctid would scan the whole table).
    pk = table.get("primary_key") or []
    order = (" ORDER BY " + ", ".join(quote_ident(c) for c in pk)) if pk else ""

    engine = _engine(connection_string, statement_timeout_ms)
    fields = []
    try:
        with engine.connect() as conn:
            for column in table["columns"]:
                col = quote_ident(column["name"])
                query = (f"SELECT DISTINCT t.v FROM (SELECT {{expr}} AS v FROM {qualified}{order} "
                         f"LIMIT {SAMPLE_SCAN_ROWS}) t WHERE t.v IS NOT NULL ORDER BY t.v LIMIT {SAMPLE_VALUES}")
                try:
                    values = conn.execute(text(query.format(expr=col))).scalars().all()
                except DBAPIError:
                    # Types without equality or ordering (json, xml, geometric):
                    # compare their text form instead.
                    conn.rollback()
                    values = conn.execute(text(query.format(expr=f"{col}::text"))).scalars().all()
                fid = ids.field_id(recordset, column["name"])
                fields.append({
                    "@type": "cr:Field",
                    "@id": fid,
                    "name": column["name"],
                    "dataType": croissant_data_type(column["data_type"]),
                    "source": {"fileObject": {"@id": table_node}, "extract": {"column": column["name"]}},
                    "sample": [_sample_text(v) for v in values],
                })
            result = conn.execute(text(f"SELECT * FROM {qualified}{order} LIMIT {EXAMPLE_ROWS}"))
            names = list(result.keys())
            rows = result.all()
    finally:
        engine.dispose()

    examples = {name: [_example_value(row[i]) for row in rows] for i, name in enumerate(names)}
    return {
        "@type": "cr:RecordSet",
        "@id": recordset,
        "name": table["name"],
        "field": fields,
        # cr:examples is an @json literal.
        "examples": json.loads(json.dumps(examples, default=str)),
    }
