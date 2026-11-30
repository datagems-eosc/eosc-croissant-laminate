# HTTP API

`laminate serve` offers the same profiling over HTTP, for deployments where users upload data instead of
running the command line. It is optional: install the `api` extra.

```bash
pip install "croissant-laminate[api,validate] @ git+https://github.com/datagems-eosc/eosc-croissant-laminate"
laminate serve                    # http://127.0.0.1:8000, interactive docs at /docs
```

!!! warning "No authentication"
    The API has no authentication of its own and binds to `127.0.0.1` by default. If anyone other than you can
    reach it, put it behind your own reverse proxy with TLS and authentication. See
    [Data handling and privacy](data-handling.md).

!!! note "Values from the data are off by default"
    Through the API, profiles leave out example rows, sample values and the statistics that can reproduce individual
    values (min, max, range, median, percentiles, histograms, most frequent values), unless the deployer sets
    `LAMINATE_EXAMPLES=on` and `LAMINATE_SAMPLES=on`. So by default API profiles have **no histogram, median or
    percentiles**: set `LAMINATE_SAMPLES=on` to get laminate's full statistics. A request can turn values off,
    never on.

## Jobs

Profiling runs as a job. A client creates it, polls it, downloads the profile, and deletes it (or lets it
expire).

```bash
# 1. Upload a folder: one part per file, named by its path relative to the dataset root
curl -F "files=@data/stations.csv;filename=stations.csv" \
     -F "files=@data/observations/2026-10.jsonl;filename=observations/2026-10.jsonl" \
     -F 'metadata={"name": "Example weather stations", "license": "CC-BY-4.0"}' \
     http://127.0.0.1:8000/jobs
# → 202 {"id": "3f2c…", "status": "queued", ...}

# 2. Poll
curl http://127.0.0.1:8000/jobs/3f2c…
# → {"id": "3f2c…", "status": "succeeded", "expires_at": "…", "error": null,
#    "summary": {"files_listed": 2, "files_profiled": 2, "tables_profiled": 0,
#                "problems": [{"item": "stations.csv", "kind": "skipped", "message": "2 malformed rows …"}],
#                "values": {"examples": "off (deployer)", "samples": "off (deployer)"},
#                "validation": {"errors": [], "warnings": []}}}

# 3. Download the profile (application/ld+json)
curl -o croissant.jsonld http://127.0.0.1:8000/jobs/3f2c…/croissant

# 4. Delete the job and its files
curl -X DELETE http://127.0.0.1:8000/jobs/3f2c…
```

A job's `status` goes `queued` → `running` → `succeeded` or `failed`; a failed job carries its reason in
`error`. `summary.problems` lists what could not be profiled or was profiled only in part, with a `kind` of
`failed`, `partial`, `skipped` or `info` ([meanings](cli.md#messages-and-exit-codes)). `summary.values` says whether
example rows and samples were included, and why not. `summary.validation` is present when mlcroissant is installed
on the server. The full request and
response schemas are in the [OpenAPI reference](openapi.md).

### Inputs

A job takes **uploaded files or a server-side path, not both**, plus optional databases and metadata
(all multipart form fields):

| Field | |
|---|---|
| `files` | The dataset's files. Each part's filename is its path relative to the dataset root (`observations/2026-10.jsonl`). Absolute paths, `..`, empty segments and duplicate paths are rejected |
| `path` | A folder under `LAMINATE_DATA_ROOT`, for data already on the server. Off unless that variable is set |
| `databases` | JSON list: `[{"uri": "postgresql://reader@host:5432/db", "password_secret": "weather"}]`. Off unless `LAMINATE_DB_ALLOWED_HOSTS` is set; only those hosts are accepted. **Passwords are never accepted in requests**: `password_secret` names a file in `LAMINATE_DB_SECRETS_DIR` |
| `metadata` | JSON object with the [dataset metadata fields](getting-started.md#describe-the-dataset) |
| `examples`, `samples` | `true` or `false`. `false` leaves out example rows (sample values and value statistics). `true` is ignored when the deployer has turned them off |

Form fields other than files are limited to 64 KiB each.

### Responses

| Code | When |
|---|---|
| `202` | Job created |
| `400` | Invalid input: bad paths, unknown secret, host not allowed, password in a URI, both files and path, nothing to profile, malformed multipart |
| `404` | No such job (or it expired) |
| `409` | Profile requested before the job succeeded, or delete requested while it is running |
| `413` | Over a limit: request body larger than `LAMINATE_MAX_UPLOAD_BYTES` (rejected before it is read when the size is declared), more files than `LAMINATE_MAX_FILES`, a form field over 64 KiB |
| `429` | `LAMINATE_MAX_CONCURRENT_JOBS` jobs already running |

## Configuration

All settings are environment variables.

| Variable | Default | |
|---|---|---|
| `LAMINATE_SCRATCH_DIR` | system temp dir | Job folders (uploads and results), and `tmp/` where uploads are spooled while a request is read. Use an ephemeral volume |
| `LAMINATE_EXAMPLES` | `off` | `on` includes example rows in profiles |
| `LAMINATE_SAMPLES` | `off` | `on` includes sample values, min/max/range, median, percentiles, histograms, most frequent values and PDF metadata |
| `LAMINATE_MAX_UPLOAD_BYTES` | `2147483648` (2 GiB) | Per job |
| `LAMINATE_MAX_FILES` | `10000` | Per job |
| `LAMINATE_MAX_DEPTH` | `16` | Folder levels in uploaded paths |
| `LAMINATE_JOB_TIMEOUT` | `7200` s | The job's process is stopped after this |
| `LAMINATE_MAX_CONCURRENT_JOBS` | `4` | Further requests get `429` |
| `LAMINATE_RESULT_TTL` | `86400` s | Finished jobs and their profiles are deleted after this |
| `LAMINATE_DATA_ROOT` | unset (off) | Enables `path` for folders under it |
| `LAMINATE_DB_ALLOWED_HOSTS` | unset (off) | Comma-separated hosts; enables `databases` |
| `LAMINATE_DB_SECRETS_DIR` | unset | Folder of password files, named by `password_secret` |
| `LAMINATE_DB_STATEMENT_TIMEOUT` | `30` s | Per query |
| `LAMINATE_DB_MAX_TABLES` | `500` | Per database; larger databases are refused |
| `LAMINATE_RAY_ADDRESS` | unset | Ray cluster for jobs (needs the `ray` extra) |
| `LAMINATE_EXECUTOR` | `ray` if an address is set, else `serial` | |

## How jobs run

Each job runs in its own child process, so a crash or a runaway file can't take the server down, and the
process is killed when `LAMINATE_JOB_TIMEOUT` passes. With `LAMINATE_RAY_ADDRESS` set, that process hands its
tasks to the Ray cluster; the scratch directory must then be on storage every node can read.

Uploaded files are deleted as soon as the job ends, whether it succeeded or failed. The profile and the job's
status are kept until `LAMINATE_RESULT_TTL`, or until the job is deleted. Job state lives in memory: a restart
forgets running and finished jobs, and the job folders they left behind are removed when the API starts. Only one
request can take the last free job slot.
