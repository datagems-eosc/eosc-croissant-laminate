# syntax=docker/dockerfile:1
# One image for every role: the CLI, the API, and Ray head and worker nodes.
# All nodes of a Ray cluster must run the same Ray and Python versions, so they
# share this image.
#
#   docker build -t laminate:0.3.0 .                                           # full: API, validation, Ray
#   docker build -t laminate:0.3.0-slim --build-arg EXTRAS="--extra api --extra validate" .   # no Ray

ARG PYTHON_IMAGE=python:3.12-slim

FROM ${PYTHON_IMAGE} AS build
COPY --from=ghcr.io/astral-sh/uv:0.6.8 /uv /usr/local/bin/uv
ARG EXTRAS="--extra api --extra validate --extra ray"
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project ${EXTRAS}
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable ${EXTRAS}

FROM ${PYTHON_IMAGE} AS runtime
# Only the virtual environment: no uv, no cache, no sources.
COPY --from=build /opt/venv /opt/venv
COPY LICENSE NOTICE THIRD_PARTY_LICENSES.md /usr/share/doc/laminate/
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    RAY_USAGE_STATS_ENABLED=0 \
    LAMINATE_SCRATCH_DIR=/data/jobs \
    TMPDIR=/data/jobs/tmp

RUN useradd --create-home --uid 1000 laminate \
    && mkdir -p /data/jobs/tmp /data/shared \
    && chown -R laminate:laminate /data
USER laminate
WORKDIR /home/laminate

LABEL org.opencontainers.image.title="laminate" \
      org.opencontainers.image.description="Dataset folders and PostgreSQL databases to Croissant 1.1 with the DataGEMS profile extension" \
      org.opencontainers.image.source="https://github.com/datagems-eosc/eosc-croissant-laminate" \
      org.opencontainers.image.licenses="MIT"

ENTRYPOINT ["laminate"]
CMD ["--help"]
