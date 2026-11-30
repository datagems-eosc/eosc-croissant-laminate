# Data handling and privacy

## Who is responsible

laminate is software you deploy. **Whoever runs it decides what data it processes and is responsible for that
processing**; under the GDPR, the deployer is normally the controller for any personal data in it. If you run
laminate for other people, your own terms of use, access control and privacy notice apply.

The laminate authors provide the software as-is under the [MIT licence](license.md). They receive no data,
logs or usage information from any deployment.

## What laminate does with data

It does:

- read the files of the folder it is given, and connect **read-only** to the databases it is given;
- write one Croissant profile per run.

It does not:

- send data, profiles, logs or telemetry anywhere: **no network calls at runtime** (except to the databases you
  name, and to your Ray cluster if you use one). laminate sends no telemetry, and it disables Ray's usage reporting,
  as does the provided Compose file;
- call any LLM or external AI service;
- modify the input files or databases;
- extract archives found in a dataset; they are only listed and hashed.

## The profile contains values from your data

A profile is **not anonymous**. Besides structure and statistics, it copies values:

| Source | Copied into the profile |
|---|---|
| Source | Copied into the profile by default | With `--no-examples --no-samples` |
|---|---|---|
| CSV, Excel | The **first 30 rows** of each table (`examples`); **10 values** per column (`sample`); min, max, median, percentiles, histogram | Counts, unique count, mean and spread (not for columns with fewer than 5 values) |
| JSON, JSON Lines | The **first 3 records** (`examples`); **10 values** per field; the **10 most frequent values** of low-cardinality fields (`topValues`); min, max, median, percentiles, histogram | Counts, unique count, JSON types, mean and spread (not for fields with fewer than 5 values) |
| PDF | Document metadata: **title, author, subject, creator, producer**, creation and modification dates | Creation and modification dates, page count |
| Text | Only counts and the language; no text | The same |
| Databases | The **first 30 rows** of each table (`examples`); **3 values** per column (`sample`) | Names and types only |
| Everything | File and folder **names and sizes**; database, table and column **names**; database host and port | The same |

So if the input holds personal or confidential data, **a default profile does too**. Treat it like the data, and
publish it only if the data itself may be published, or use `--no-examples --no-samples`
([what they remove](cli.md#values-copied-from-the-data)). Even then, names remain: file, folder, table and column
names, and JSON paths, which can themselves be data (keys that look like dates or ids are detected and collapsed, but
not always).

## Credentials

- Database passwords are used to connect and are **never written** to the profile, to logs or to job files.
  The database's `contentUrl` has no user or password.
- The HTTP API never accepts a password in a request: it names a secret file on the server.

## The HTTP API

The command line reads local paths and needs no network exposure. The optional API adds an upload service;
it has:

- **no built-in authentication**. It binds to `127.0.0.1`; if anyone else can reach it, put it behind your
  reverse proxy with TLS and authentication;
- **values from the data off by default**: profiles made through the API leave out example rows and samples unless
  the deployer sets `LAMINATE_EXAMPLES=on` and `LAMINATE_SAMPLES=on`; a request can turn them off, never on;
- **limits** on upload size, number of files, folder depth, concurrent jobs and job duration
  ([settings](api.md#configuration));
- **path checks**: uploaded paths can't escape the job folder; server-side paths must be under
  `LAMINATE_DATA_ROOT`; databases must be on hosts in `LAMINATE_DB_ALLOWED_HOSTS`. Server paths and databases
  are off until configured.

### Retention

| Item | Kept | Then |
|---|---|---|
| Uploaded files | while the request is read (spooled in `$LAMINATE_SCRATCH_DIR/tmp`), then until the job ends, whether it succeeds or fails | deleted |
| Profile and job status | `LAMINATE_RESULT_TTL` (24 h by default), or until the job is deleted | deleted |
| Database passwords | in memory, for the job's duration | discarded |

laminate makes no backups. Use ephemeral storage for `LAMINATE_SCRATCH_DIR`. Job folders left behind by a crash or
restart are deleted when the API starts.

## Ray

When the optional Ray executor runs, even on one machine, Ray's processes listen on the machine's network interfaces.
Profiling data passes between them. Use Ray only on a trusted network or behind a host firewall, and keep a cluster's
ports inside the deployment network. The default (serial) executor opens no ports.

## Logs

Logs go to standard error (the container's output). They contain job ids, file and table names, counts,
timings and errors. They don't contain sample values, profile content or credentials. Note that an error
message from a file parser or from the database can quote a short piece of the data near the error.

## Template for a privacy notice

If you offer laminate to others, you can adapt this text:

> This service uses laminate (MIT-licensed open-source software, https://github.com/datagems-eosc/eosc-croissant-laminate) to
> generate dataset metadata. Files you upload are processed only on [deployer]'s infrastructure in
> [location]. They are deleted when processing ends, and the generated profile is deleted after [24 hours].
> The profile includes sample values from your data. No data is sent to third parties, including the
> software's authors. Controller: [deployer, contact]. [Link to the deployer's full privacy notice.]
