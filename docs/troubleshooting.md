# Troubleshooting

### A file is listed but has no record set

laminate only opens the [types it supports](profile/file-types.md); other files are listed and hashed.
If a supported file is missing its record set, standard error has a `not profiled: <file>: <reason>` line,
for example a CSV that can't be parsed. The rest of the dataset is still profiled.

### Validation warns about `citeAs`, `datePublished` or `license`

Croissant recommends these properties. Give them with `--cite-as`, `--date-published` and `--license`, or in
`--meta dataset.yaml`. The profile is valid without them.

### mlcroissant can't load records from my profile

The profile is valid, but Croissant readers can't load every kind of data: see
[Croissant tool compatibility](profile/compatibility.md). Semicolon-separated and non-UTF-8 CSVs, Excel sheets,
JSON files with fields under arrays, and database tables are described but not loadable.

### `The ray executor needs Ray`

`--executor ray` (or `--ray-address`) needs the optional extra: `pip install 'croissant-laminate[ray]'`. The default
executor, `serial`, needs nothing more. In containers, use the full image, not `-slim`.

### A run lists problems

Problems are information, not failures: the profile is still written. `not profiled` files stay listed without a
record set; `rows left out` gives the line numbers to inspect; `note` is for things worth knowing, such as a file
that isn't UTF-8 or quantiles that are t-digest estimates. See [Messages and exit codes](cli.md#messages-and-exit-codes).

### A column I expected to be numeric is text

A column is numeric only if **every** value is a number. One stray word (`missing`, `-`, `n/a ` with a space), a
leading zero (`007`) or a decimal comma (`2,5`) makes it text ([type rules](profile/statistics.md#types)). Missing
values (empty, `NA`, `null`, `NaN`, …) don't count.

### `laminate bake` hangs at start-up, or Ray workers fail with `No module named 'ray'`

Ray started from `uv run` launches its workers with `uv run` as well, which can pick a different environment.
laminate sets `RAY_ENABLE_UV_RUN_RUNTIME_ENV=0` itself; if you start Ray yourself (`ray start`), set it too.
To rule Ray out, run with `--executor serial`.

### `Starting Ray client server failed` when joining a cluster

A Ray head that has just started can refuse the first client session. laminate retries three times; if it
still fails, check that the head's client port (`10001` by default) is reachable and that client and cluster
run the same Ray and Python versions.

### Workers report `FileNotFoundError` on a cluster

Workers read the files themselves, so the dataset must be at the **same path on every node**. Put it on
shared storage and pass that path to `laminate bake`.

### Database: `permission denied` or a table is missing

laminate profiles the tables of the `public` schema that the user can `SELECT`. Grant `USAGE` on the schema
and `SELECT` on its tables ([example](databases.md#safety)). Tables in other schemas are not profiled.

### Database: `canceling statement due to statement timeout`

A query took longer than `--statement-timeout` (30 s). Sample reads are bounded with `LIMIT`, but large
tables without suitable indexes or busy servers can still be slow. Raise the timeout, or profile a replica.

### The API answers `413`, `429` or `400`

`413`: the request is over a limit: `LAMINATE_MAX_UPLOAD_BYTES`, `LAMINATE_MAX_FILES`, or 64 KiB for a form field. `429`: too many jobs are
running. `400`: the message says what was rejected, often a path with `..`, a password in a database URI, or
a feature that is off until configured (`path`, `databases`). See [HTTP API](api.md#responses).

### Two runs give different profiles

They shouldn't, for the same input and the same laminate version: compare with `SOURCE_DATE_EPOCH` set, so that
`generatedAt` is fixed. The exception is a database table without a primary key, whose samples and examples
depend on the row order PostgreSQL returns ([why](databases.md#samples-and-examples)).
