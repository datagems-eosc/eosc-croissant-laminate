# Databases

laminate describes relational databases alongside files, into the same profile: a **database schema description
with sample values**. It does not compute column statistics for databases.

## Support

| | |
|---|---|
| **Engines** | PostgreSQL (`postgresql://`, `postgres://`, `postgresql+psycopg2://`) and TimescaleDB (`timescaledb://`). Hypertables are described as plain tables |
| **Scope** | The base tables of the `public` schema. A partitioned table is described once, through its parent |
| **Per table** | Columns and their types, up to 3 distinct sample values per column, the first 30 rows as `examples` |
| **Reported, not described** | Views, materialized views, foreign tables and partitions in `public`, and the tables of other user schemas (named, with counts). System and extension schemas (`pg_catalog`, `information_schema`, TimescaleDB's and PostGIS's own) are left out of that list |
| **Not supported** | Column statistics; row counts; primary and foreign keys in the output (they are read, but only to compute the schema checksum); choosing another schema; other engines (MySQL, SQLite, …) |

## Samples and examples

- **Examples** are the first 30 rows. **Samples** are up to 3 distinct non-null values among the first 1000 rows,
  the smallest ones (`SELECT DISTINCT … ORDER BY … LIMIT 3`): they show what values look like, they are not a random
  sample.
- Rows are read in **primary-key order** when the table has a primary key, so its samples and examples are the same
  on every run. A table **without a primary key** is read in whatever order PostgreSQL returns, so its samples and
  examples can change between runs. laminate doesn't impose an order there, because ordering by a physical row id
  would make PostgreSQL scan the whole table.
- Samples are strings. `json`, `jsonb` and array values are written as JSON text (`{"k": 1}`, `["a", "b"]`).
  Types that can't be compared (`json`, `xml`, geometric types) are sampled through their text form.

What the profile holds is described in [Attributes by file type](profile/file-types.md#databases).

## Connecting

```bash
laminate bake --db postgresql://reader@db.example.org:5432/weather -o croissant.jsonld
```

Give the password in one of these ways, in order of preference:

1. `~/.pgpass` or `PGPASSWORD` (the standard libpq mechanisms);
2. `--db-password-file FILE`;
3. in the URI (`postgresql://reader:secret@…`), which is discouraged because it ends up in your shell history.

**The password is never written to the profile.** The database's `contentUrl` is
`postgresql://host:port/database`, without user or password.

Several `--db` options profile several databases into one profile. A folder and databases can be combined.

## Safety

laminate only reads:

- every session is **read-only** (`default_transaction_read_only = on`), so even a user with write rights
  cannot change anything through laminate;
- every statement has a **timeout** (`--statement-timeout`, 30 s by default);
- queries are `SELECT`s on the catalog (`information_schema`, `pg_catalog`) and `LIMIT`ed reads of each table;
- identifiers are quoted, so table and column names with spaces, capitals or quotes work.

Still, **use a dedicated read-only account**, with `USAGE` on the schema and `SELECT` on its tables:

```sql
CREATE ROLE reader LOGIN PASSWORD '...';
GRANT USAGE ON SCHEMA public TO reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO reader;
```

## Types

PostgreSQL types are mapped to Croissant data types:

| PostgreSQL | Croissant |
|---|---|
| `smallint`, `integer`, `bigint` | `sc:Integer` |
| `real`, `double precision`, `numeric`, `decimal` | `sc:Float` |
| `boolean` | `sc:Boolean` |
| `date` | `sc:Date` |
| `timestamp`, `timestamp with time zone` | `sc:DateTime` |
| `time`, `time with time zone` | `sc:Time` |
| anything else (text types, `uuid`, `json`/`jsonb`, arrays, user-defined types, …) | `sc:Text` |

## The schema checksum

Croissant requires a checksum on every `FileObject`. A database has no file to hash, so laminate computes the
SHA-256 of the **introspected schema**: the canonical JSON of its tables, columns, types, primary keys and
foreign keys. It changes when the schema changes and stays the same when only rows change.
