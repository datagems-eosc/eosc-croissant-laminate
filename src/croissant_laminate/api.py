"""HTTP API: ``laminate serve``.

Clients upload a dataset folder as a multipart request, one part per file
with its path relative to the dataset root as the part's filename. They can
instead name a folder under ``LAMINATE_DATA_ROOT`` on the server, and/or
databases on allow-listed hosts. They then poll the job and download the
Croissant file.

There is no authentication: bind to localhost (the default) or put the API
behind the deployer's own authenticating proxy. Limits and retention are set
with the environment variables in :class:`Settings`.

Each job runs in its own process, so a job that exceeds its timeout can be
stopped. Uploaded files are deleted when the job ends; results are deleted
when they expire. Jobs live in memory: a restart forgets them, and the job
folders they left behind are removed at start-up.

Values copied from the data (example rows, samples, min/max, histograms…) are
left out unless the deployer enables them with ``LAMINATE_EXAMPLES=on`` and
``LAMINATE_SAMPLES=on``. A request can turn them off, never on.
"""

import json
import logging
import multiprocessing
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from croissant_laminate import __version__

logger = logging.getLogger(__name__)

_COPY_CHUNK = 1 << 20
_SECRET_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")
_JOB_DIR = re.compile(r"^[0-9a-f]{32}$")
# Size of a non-file form field (metadata, databases, path, switches).
MAX_FIELD_BYTES = 64 * 1024
# Room for multipart headers and form fields on top of the upload limit.
_BODY_OVERHEAD = 1024 * 1024


def _env_int(name: str, default: int) -> int:
    value = os.environ.get(name)
    return int(value) if value not in (None, "") else default


def _env_switch(name: str, default: bool) -> bool:
    value = (os.environ.get(name) or "").strip().lower()
    if not value:
        return default
    if value in ("on", "true", "1", "yes"):
        return True
    if value in ("off", "false", "0", "no"):
        return False
    raise ValueError(f"{name} must be on or off, not {value!r}")


@dataclass
class Settings:
    scratch_dir: Path = field(default_factory=lambda: Path(
        os.environ.get("LAMINATE_SCRATCH_DIR") or Path(tempfile.gettempdir()) / "laminate-jobs"))
    max_upload_bytes: int = field(default_factory=lambda: _env_int("LAMINATE_MAX_UPLOAD_BYTES", 2 * 1024 ** 3))
    max_files: int = field(default_factory=lambda: _env_int("LAMINATE_MAX_FILES", 10_000))
    max_depth: int = field(default_factory=lambda: _env_int("LAMINATE_MAX_DEPTH", 16))
    job_timeout: int = field(default_factory=lambda: _env_int("LAMINATE_JOB_TIMEOUT", 2 * 3600))
    max_concurrent_jobs: int = field(default_factory=lambda: _env_int("LAMINATE_MAX_CONCURRENT_JOBS", 4))
    result_ttl: int = field(default_factory=lambda: _env_int("LAMINATE_RESULT_TTL", 24 * 3600))
    data_root: Optional[Path] = field(default_factory=lambda: (
        Path(os.environ["LAMINATE_DATA_ROOT"]).resolve() if os.environ.get("LAMINATE_DATA_ROOT") else None))
    db_allowed_hosts: set = field(default_factory=lambda: {
        h.strip() for h in os.environ.get("LAMINATE_DB_ALLOWED_HOSTS", "").split(",") if h.strip()})
    db_secrets_dir: Optional[Path] = field(default_factory=lambda: (
        Path(os.environ["LAMINATE_DB_SECRETS_DIR"]) if os.environ.get("LAMINATE_DB_SECRETS_DIR") else None))
    db_statement_timeout: int = field(default_factory=lambda: _env_int("LAMINATE_DB_STATEMENT_TIMEOUT", 30))
    db_max_tables: int = field(default_factory=lambda: _env_int("LAMINATE_DB_MAX_TABLES", 500))
    # Ray when a cluster address is given; otherwise in the job's own process.
    ray_address: Optional[str] = field(default_factory=lambda: os.environ.get("LAMINATE_RAY_ADDRESS") or None)
    executor: str = field(default_factory=lambda: os.environ.get("LAMINATE_EXECUTOR") or "")
    # Values copied from the data: off unless the deployer turns them on.
    examples: bool = field(default_factory=lambda: _env_switch("LAMINATE_EXAMPLES", False))
    samples: bool = field(default_factory=lambda: _env_switch("LAMINATE_SAMPLES", False))

    def __post_init__(self):
        if not self.executor:
            self.executor = "ray" if self.ray_address else "serial"


@dataclass
class Job:
    id: str
    dir: Path
    status: str = "queued"            # queued, running, succeeded, failed
    created_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    error: Optional[str] = None
    summary: dict = field(default_factory=dict)

    def expires_at(self, ttl: int) -> Optional[float]:
        return None if self.finished_at is None else self.finished_at + ttl

    def view(self, ttl: int) -> dict:
        def iso(ts):
            return None if ts is None else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))
        return {
            "id": self.id,
            "status": self.status,
            "created_at": iso(self.created_at),
            "finished_at": iso(self.finished_at),
            "expires_at": iso(self.expires_at(ttl)),
            "error": self.error,
            "summary": self.summary,
        }


# -- the job process ------------------------------------------------------------

def _run_job(job_dir: str, spec: dict) -> None:
    """Runs in a child process. Writes croissant.jsonld and summary.json, or error.txt."""
    from croissant_laminate import validate as validation
    from croissant_laminate.bake import bake
    from croissant_laminate.handlers.postgres import DatabaseSource
    from croissant_laminate.metadata import DatasetMetadata
    from croissant_laminate.runner import make_runner

    out = Path(job_dir)
    runner = None
    try:
        databases = [DatabaseSource(db["uri"], password=db.get("password")) for db in spec["databases"]]
        runner = make_runner(spec["executor"], address=spec["ray_address"])
        result = bake(spec["folder"], databases, DatasetMetadata.from_dict(spec["metadata"]), runner=runner,
                      statement_timeout_ms=spec["statement_timeout_ms"], max_tables=spec["max_tables"],
                      include_examples=spec["examples"], include_samples=spec["samples"])
        summary = {
            "files_listed": result.files_listed,
            "files_profiled": result.files_profiled,
            "tables_profiled": result.tables_profiled,
            "problems": result.problems,
            "values": spec["values"],
        }
        if validation.is_available():
            report = validation.validate_profile(result.profile)
            summary["validation"] = {"errors": report.errors, "warnings": report.warnings}
        (out / "croissant.jsonld").write_text(
            json.dumps(result.profile, ensure_ascii=False, default=str), encoding="utf-8")
        (out / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - reported to the client
        (out / "error.txt").write_text(f"{type(e).__name__}: {e}", encoding="utf-8")
    finally:
        if runner is not None:
            runner.close()


# -- input checks ------------------------------------------------------------------

def safe_relative_path(name: Optional[str], max_depth: int) -> PurePosixPath:
    """The upload's relative path, or HTTP 400 if it could escape the job folder."""
    if not name or "\x00" in name or "\\" in name:
        raise HTTPException(400, f"Invalid file path: {name!r}")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts) or ":" in path.parts[0]:
        raise HTTPException(400, f"File paths must be relative and stay inside the dataset: {name!r}")
    if len(path.parts) > max_depth + 1:
        raise HTTPException(400, f"{name!r} is nested deeper than {max_depth} folders")
    return path


def _resolve_server_path(settings: Settings, path: str) -> Path:
    if settings.data_root is None:
        raise HTTPException(400, "Server-side paths are disabled (LAMINATE_DATA_ROOT is not set)")
    resolved = (settings.data_root / path).resolve()
    try:
        resolved.relative_to(settings.data_root)
    except ValueError:
        raise HTTPException(400, "The path must stay inside LAMINATE_DATA_ROOT") from None
    if not resolved.is_dir():
        raise HTTPException(400, f"Not a folder under LAMINATE_DATA_ROOT: {path!r}")
    return resolved


def _databases(settings: Settings, raw: Optional[str]) -> list:
    if not raw:
        return []
    if not settings.db_allowed_hosts:
        raise HTTPException(400, "Database profiling is disabled (LAMINATE_DB_ALLOWED_HOSTS is not set)")
    try:
        entries = json.loads(raw)
        assert isinstance(entries, list)
    except (ValueError, AssertionError):
        raise HTTPException(400, "databases must be a JSON list of {\"uri\": ..., \"password_secret\": ...}") from None

    from sqlalchemy.engine import make_url

    from croissant_laminate.handlers.postgres import DatabaseError, DatabaseSource

    specs = []
    for entry in entries:
        if not isinstance(entry, dict) or "uri" not in entry:
            raise HTTPException(400, "Each database needs a uri")
        try:
            url = make_url(entry["uri"])
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "Not a valid database URI") from None
        if url.password:
            raise HTTPException(400, "Do not send passwords: name a secret with password_secret")
        if url.host not in settings.db_allowed_hosts:
            raise HTTPException(400, f"Database host {url.host!r} is not in LAMINATE_DB_ALLOWED_HOSTS")
        password = None
        secret = entry.get("password_secret")
        if secret:
            if settings.db_secrets_dir is None or not _SECRET_NAME.match(secret):
                raise HTTPException(400, "Unknown password_secret")
            secret_file = settings.db_secrets_dir / secret
            if not secret_file.is_file():
                raise HTTPException(400, "Unknown password_secret")
            password = secret_file.read_text().strip()
        try:
            DatabaseSource(entry["uri"], password=password)
        except DatabaseError as e:
            raise HTTPException(400, str(e)) from None
        specs.append({"uri": entry["uri"], "password": password})
    return specs


def _metadata(raw: Optional[str]) -> dict:
    if not raw:
        return {}
    from croissant_laminate.metadata import DatasetMetadata

    try:
        values = json.loads(raw)
        assert isinstance(values, dict)
        DatasetMetadata.from_dict(values)
    except (ValueError, AssertionError) as e:
        raise HTTPException(400, f"metadata must be a JSON object of dataset fields: {e}") from None
    return values


def _switch(raw: Optional[str], name: str) -> Optional[bool]:
    if raw is None or raw == "":
        return None
    value = raw.strip().lower()
    if value in ("true", "on", "1", "yes"):
        return True
    if value in ("false", "off", "0", "no"):
        return False
    raise HTTPException(400, f"{name} must be true or false")


def _values_setting(deployer: bool, requested: Optional[bool]) -> tuple:
    """Whether to include copied values, and why: the deployer's off always wins."""
    if not deployer:
        return False, "off (deployer)"
    if requested is False:
        return False, "off (request)"
    return True, "on"


# -- request size --------------------------------------------------------------------

class _TooLarge(Exception):
    pass


class BodySizeLimit:
    """Rejects requests whose body exceeds ``limit`` bytes, before or while reading it."""

    def __init__(self, app, limit: int):
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope.get("headers") or []).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.limit:
            await self._reject(send)
            return
        received = 0
        started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.limit:
                    raise _TooLarge()
            return message

        async def tracking_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _TooLarge:
            if not started:
                await self._reject(send)

    async def _reject(self, send):
        body = json.dumps({"detail": f"Request body larger than {self.limit} bytes"}).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


# -- the application ----------------------------------------------------------------

_UPLOAD_SCHEMA = {
    "requestBody": {
        "required": False,
        "content": {"multipart/form-data": {"schema": {
            "type": "object",
            "properties": {
                "files": {"type": "array", "items": {"type": "string", "format": "binary"},
                          "description": "Dataset files; each part's filename is its path relative to the "
                                         "dataset root"},
                "path": {"type": "string", "description": "A folder under LAMINATE_DATA_ROOT, instead of uploading"},
                "databases": {"type": "string", "description": 'JSON list: [{"uri": "postgresql://user@host/db", '
                                                               '"password_secret": "name"}]'},
                "metadata": {"type": "string", "description": "JSON object of dataset metadata fields"},
                "examples": {"type": "boolean", "description": "Include example rows. Ignored when the deployer "
                                                               "has turned examples off (LAMINATE_EXAMPLES)"},
                "samples": {"type": "boolean", "description": "Include sample values and value statistics. "
                                                              "Ignored when the deployer has turned samples off "
                                                              "(LAMINATE_SAMPLES)"},
            },
        }}},
    },
    "responses": {"413": {"description": "Over an upload limit"}, "429": {"description": "Too many jobs running"}},
}


def _sweep_orphans(scratch_dir: Path):
    """Job folders left by an earlier process: their jobs are gone with it."""
    for entry in scratch_dir.iterdir():
        if entry.is_dir() and _JOB_DIR.match(entry.name):
            shutil.rmtree(entry, ignore_errors=True)


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings()
    settings.scratch_dir.mkdir(parents=True, exist_ok=True)
    _sweep_orphans(settings.scratch_dir)
    # Uploads are spooled to temporary files while the request is parsed: keep
    # them on the scratch volume, not the system's temporary directory.
    spool = settings.scratch_dir / "tmp"
    spool.mkdir(exist_ok=True)
    tempfile.tempdir = str(spool)
    jobs: dict = {}
    lock = threading.Lock()
    mp = multiprocessing.get_context("spawn")

    app = FastAPI(
        title="laminate",
        version=__version__,
        description="Dataset folders and PostgreSQL databases to Croissant 1.1 with the DataGEMS extension.",
    )
    app.add_middleware(BodySizeLimit, limit=settings.max_upload_bytes + _BODY_OVERHEAD)
    app.state.settings = settings
    app.state.jobs = jobs

    def finish(job: Job, status: str, error: Optional[str] = None):
        with lock:
            job.status = status
            job.error = error
            job.finished_at = time.time()
        shutil.rmtree(job.dir / "input", ignore_errors=True)

    def supervise(job: Job, spec: dict):
        process = mp.Process(target=_run_job, args=(str(job.dir), spec), daemon=True)
        with lock:
            job.status = "running"
        process.start()
        process.join(settings.job_timeout)
        if process.is_alive():
            process.kill()
            process.join()
            finish(job, "failed", f"Timed out after {settings.job_timeout} s")
            return
        error_file = job.dir / "error.txt"
        if error_file.exists():
            finish(job, "failed", error_file.read_text(encoding="utf-8"))
        elif (job.dir / "croissant.jsonld").exists():
            job.summary = json.loads((job.dir / "summary.json").read_text(encoding="utf-8"))
            finish(job, "succeeded")
        else:
            finish(job, "failed", f"The job process exited with code {process.exitcode}")

    def sweep():
        while True:
            time.sleep(60)
            now = time.time()
            with lock:
                expired = [j for j in jobs.values()
                           if j.expires_at(settings.result_ttl) is not None and j.expires_at(settings.result_ttl) < now]
                for job in expired:
                    jobs.pop(job.id, None)
            for job in expired:
                shutil.rmtree(job.dir, ignore_errors=True)

    threading.Thread(target=sweep, name="laminate-sweep", daemon=True).start()

    def get_job(job_id: str) -> Job:
        with lock:
            job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "No such job (it may have expired)")
        return job

    @app.get("/health")
    def health():
        return {"status": "ok", "version": __version__}

    async def _read_form(request: Request, form) -> dict:
        def text_field(name: str) -> Optional[str]:
            value = form.get(name)
            if value is None or isinstance(value, str):
                return value
            raise HTTPException(400, f"{name} must be a form field, not a file")

        files = [f for f in form.getlist("files") if isinstance(f, UploadFile)]
        if len(files) != len(form.getlist("files")):
            raise HTTPException(400, "files must be file parts")
        return {
            "files": files,
            "path": text_field("path"),
            "databases": text_field("databases"),
            "metadata": text_field("metadata"),
            "examples": _switch(text_field("examples"), "examples"),
            "samples": _switch(text_field("samples"), "samples"),
        }

    @app.post("/jobs", status_code=202, openapi_extra=_UPLOAD_SCHEMA)
    async def create_job(request: Request):
        try:
            async with request.form(max_files=settings.max_files, max_fields=settings.max_files + 10,
                                    max_part_size=MAX_FIELD_BYTES) as form:
                return await _create_job(await _read_form(request, form))
        except StarletteHTTPException as e:
            # Starlette reports its own multipart limits as 400; over a limit is 413 here.
            if e.status_code == 400 and re.search(r"Too many|exceeded maximum size", str(e.detail)):
                raise HTTPException(413, str(e.detail)) from None
            raise

    async def _create_job(fields: dict):
        files, path = fields["files"], fields["path"]
        if files and path:
            raise HTTPException(400, "Upload files or give a path, not both")
        db_specs = _databases(settings, fields["databases"])
        if not files and not path and not db_specs:
            raise HTTPException(400, "Nothing to profile: upload files, give a path, or name a database")
        meta = _metadata(fields["metadata"])
        if len(files) > settings.max_files:
            raise HTTPException(413, f"More than {settings.max_files} files")
        examples, examples_reason = _values_setting(settings.examples, fields["examples"])
        samples, samples_reason = _values_setting(settings.samples, fields["samples"])

        job = Job(id=uuid.uuid4().hex, dir=settings.scratch_dir / uuid.uuid4().hex)
        # The check and the registration happen together, so concurrent
        # requests can't both take the last slot.
        with lock:
            active = sum(1 for j in jobs.values() if j.status in ("queued", "running"))
            if active >= settings.max_concurrent_jobs:
                raise HTTPException(429, "Too many jobs running; retry later")
            jobs[job.id] = job
        folder = None
        try:
            job.dir.mkdir(parents=True)
            if files:
                folder = job.dir / "input"
                folder.mkdir()
                written, seen = 0, set()
                for upload in files:
                    rel = safe_relative_path(upload.filename, settings.max_depth)
                    if rel in seen:
                        raise HTTPException(400, f"Duplicate file path: {rel}")
                    seen.add(rel)
                    target = folder.joinpath(*rel.parts)
                    try:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with open(target, "xb") as out:
                            while chunk := await upload.read(_COPY_CHUNK):
                                written += len(chunk)
                                if written > settings.max_upload_bytes:
                                    raise HTTPException(413, f"Upload larger than {settings.max_upload_bytes} bytes")
                                out.write(chunk)
                    except (FileExistsError, NotADirectoryError):
                        raise HTTPException(400, f"Conflicting file paths at {rel}") from None
                folder = str(folder)
            elif path:
                folder = str(_resolve_server_path(settings, path))
        except BaseException:
            with lock:
                jobs.pop(job.id, None)
            shutil.rmtree(job.dir, ignore_errors=True)
            raise

        spec = {
            "folder": folder,
            "databases": db_specs,
            "metadata": meta,
            "executor": settings.executor,
            "ray_address": settings.ray_address,
            "statement_timeout_ms": settings.db_statement_timeout * 1000,
            "max_tables": settings.db_max_tables,
            "examples": examples,
            "samples": samples,
            "values": {"examples": examples_reason, "samples": samples_reason},
        }
        threading.Thread(target=supervise, args=(job, spec), name=f"laminate-job-{job.id}", daemon=True).start()
        return JSONResponse(job.view(settings.result_ttl), status_code=202)

    @app.get("/jobs/{job_id}")
    def job_status(job_id: str):
        return get_job(job_id).view(settings.result_ttl)

    @app.get("/jobs/{job_id}/croissant")
    def job_result(job_id: str):
        job = get_job(job_id)
        if job.status != "succeeded":
            raise HTTPException(409, f"The job is {job.status}")
        profile = json.loads((job.dir / "croissant.jsonld").read_text(encoding="utf-8"))
        return JSONResponse(profile, media_type="application/ld+json")

    @app.delete("/jobs/{job_id}", status_code=204)
    def delete_job(job_id: str):
        job = get_job(job_id)
        if job.status in ("queued", "running"):
            raise HTTPException(409, "The job is still running")
        with lock:
            jobs.pop(job.id, None)
        shutil.rmtree(job.dir, ignore_errors=True)

    return app
