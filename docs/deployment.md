# Deployment

laminate is software you run yourself: on a laptop, a VM, or a cluster. Nobody operates a central instance
for you, and no instance reports back to anyone.

## Container image

Two variants, built from the same Dockerfile and published on GitHub's container registry with every release
(scanned with Trivy, with an SPDX SBOM attached to the release):

| Image | Size | Contains | For |
|---|---|---|---|
| `ghcr.io/datagems-eosc/eosc-croissant-laminate:<version>` (also `:latest`) | ~0.8 GB | the CLI, the HTTP API, mlcroissant validation, Ray | Ray clusters (head, workers and client share it, so their Ray and Python versions match) |
| `ghcr.io/datagems-eosc/eosc-croissant-laminate:<version>-slim` (also `:slim`) | ~0.55 GB | the same without Ray | everything else: the CLI and the API with the serial executor |

```bash
docker pull ghcr.io/datagems-eosc/eosc-croissant-laminate:slim

# or build them yourself
docker build -t laminate:local .
docker build -t laminate:local-slim --build-arg EXTRAS="--extra api --extra validate" .

# Profile a folder (mounted read-only) and write the profile to standard output
docker run --rm -v "$PWD/my-dataset:/data/shared:ro" ghcr.io/datagems-eosc/eosc-croissant-laminate:slim \
  bake /data/shared > croissant.jsonld
```

| | |
|---|---|
| Base | `python:3.12-slim`; a multi-stage build, so the image holds only the virtual environment (no build tools, no package cache) |
| User | `laminate` (uid 1000), not root |
| Entry point | `laminate` (so `docker run … bake …`, `… validate …`, `… serve …`) |
| Includes | the `api` and `validate` extras, and `ray` in the full image |
| Folders | `/data/shared` for datasets (mount read-only), `/data/jobs` for API job folders; `TMPDIR` is `/data/jobs/tmp`, so spooled uploads land on that volume |
| Defaults | `RAY_USAGE_STATS_ENABLED=0` |
| Network | none needed at runtime |

## Ray cluster with the API (Docker Compose)

[`docker/compose.yaml`](https://github.com/datagems-eosc/eosc-croissant-laminate/blob/main/docker/compose.yaml) runs a Ray
head, any number of Ray workers, and the HTTP API connected to the cluster:

```bash
LAMINATE_DATA_DIR=/path/to/datasets \
  docker compose -f docker/compose.yaml up --build --scale ray-worker=2
```

```text
          127.0.0.1:8000
                │
        ┌───────▼───────┐   ray://ray-head:10001   ┌───────────┐
        │      api      ├─────────────────────────►│ ray-head  │◄──┐
        └───────┬───────┘                          └───────────┘   │ 6379
                │                                  ┌───────────┐   │
                │                                  │ray-worker │───┤
                │                                  └───────────┘   │
                │                                  ┌───────────┐   │
                │                                  │ray-worker │───┘
                │                                  └─────┬─────┘
                ▼                                        ▼
        volume "jobs" (/data/jobs)  +  $LAMINATE_DATA_DIR (/data/shared, read-only)
        mounted at the same paths on every container
```

| Variable | Default | |
|---|---|---|
| `LAMINATE_DATA_DIR` | `docker/data` | Host folder of datasets, profiled in place with the API's `path` field |
| `LAMINATE_API_PORT` | `8000` | Host port of the API, bound to `127.0.0.1` |
| `LAMINATE_HEAD_CPUS` | `1` | CPUs the head offers to tasks |
| `LAMINATE_EXAMPLES`, `LAMINATE_SAMPLES` | `off` | `on` lets API profiles include example rows and sample values ([why they are off](data-handling.md#the-http-api)) |

The API's other settings are listed in [HTTP API](api.md#configuration); add them to the `api` service's
`environment`. The Ray dashboard is off, Ray's usage reporting is disabled on every node, and no Ray port is
published on the host.

## On the EOSC EU Node

A TOSCA recipe deploys laminate on a VM from the Tools Hub (or with the EGI Infrastructure Manager): see
[EOSC EU Node](eosc.md).

## On Kubernetes or a cloud VM

The same image works on Kubernetes (for example with [KubeRay](https://docs.ray.io/en/latest/cluster/kubernetes/))
or on a single VM. What matters:

- every Ray node and the API mount **the same volume at the same path** for job folders and datasets;
- the API is reachable only through your own reverse proxy with TLS and authentication;
- the scratch space is ephemeral (`emptyDir`, local disk): laminate deletes what it no longer needs and makes
  no backups.

Ready-made deployment recipes for EOSC nodes are planned.

## Releases

Images are versioned like the package (`MAJOR.MINOR.PATCH`). Run a fixed version, not `latest`, and update
when a release fixes a security issue.
