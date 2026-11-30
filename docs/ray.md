# Scaling with Ray

By default laminate runs in one process. With the optional [Ray](https://www.ray.io/) extra it splits a job into
independent tasks:

- **one task per profiled file** (CSV, Excel, JSON, PDF, text);
- **one task per database table**;
- files that are only listed (images, archives, …) are hashed in batches of 64.

This helps a folder of **many medium or large files**: they are profiled in parallel. It does not speed up **one large
file**, which is always one task, and for small folders Ray's start-up time outweighs the gain. See the measurements
in [Performance](performance.md). The output does not depend on the executor: serial and Ray give the same profile.

```bash
pip install "croissant-laminate[ray] @ git+https://github.com/datagems-eosc/eosc-croissant-laminate"
```

!!! warning "Ray listens on the network"
    When Ray runs, even locally, its processes listen on the machine's network interfaces: the GCS, raylet and worker
    ports, and an agent on the machine's LAN address. Use Ray only on a trusted network or behind a host firewall, and
    keep a cluster's ports inside the deployment network. laminate disables Ray's usage reporting
    (`RAY_USAGE_STATS_ENABLED=0`); the serial default opens no ports at all.

## On one machine

```bash
laminate bake ./my-dataset -o croissant.jsonld --executor ray               # local Ray, all cores
laminate bake ./my-dataset -o croissant.jsonld --executor ray --num-cpus 4  # local Ray, 4 cores
```

laminate starts a local Ray instance (without its dashboard) and shuts it down at the end.

## On a cluster

```bash
laminate bake /shared/my-dataset --ray-address ray://ray-head:10001 -o croissant.jsonld
```

- `ray://host:10001` connects through the Ray client from outside the cluster; `auto` or `host:6379` work from
  a cluster node.
- **The dataset must be readable at the same path on every node**, for example on a shared volume. Workers
  read the files themselves; laminate doesn't ship file contents through Ray.
- Every node needs the same laminate version. The full [container image](deployment.md) serves as head, worker and
  client.
- A cold head's Ray client server sometimes refuses the first connection; laminate retries three times.

A task that fails (a corrupt file, a worker that dies) fails only its own file or table, which is then
reported as `not profiled`.

## With Docker Compose

[`docker/compose.yaml`](https://github.com/datagems-eosc/eosc-croissant-laminate/blob/main/docker/compose.yaml) starts a Ray
head, any number of workers and the HTTP API, sharing a `jobs` volume and a read-only data folder. Ray's usage
reporting is disabled on every node:

```bash
LAMINATE_DATA_DIR=/path/to/datasets docker compose -f docker/compose.yaml up --build --scale ray-worker=2
```

See [Deployment](deployment.md).

## Running laminate under `uv run`

When Ray is started from a `uv run` process it would, by default, start its workers with `uv run` too, which
can resolve to an environment without Ray. laminate sets `RAY_ENABLE_UV_RUN_RUNTIME_ENV=0` so that workers
use the same interpreter. If you start Ray yourself, do the same.
