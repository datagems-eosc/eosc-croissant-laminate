import json
import time

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from croissant_laminate.api import Settings, create_app  # noqa: E402


@pytest.fixture
def client(tmp_path):
    settings = Settings(scratch_dir=tmp_path / "jobs", max_files=5, max_upload_bytes=10_000,
                        max_depth=3, job_timeout=120, executor="serial", ray_address=None)
    settings.data_root = None
    settings.db_allowed_hosts = set()
    app = create_app(settings)
    return TestClient(app), settings


def _job_dirs(settings):
    """Job folders in the scratch directory (the upload spool "tmp" is not one)."""
    return [d for d in settings.scratch_dir.iterdir() if d.name != "tmp"]


def _wait(client, job_id, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/jobs/{job_id}").json()
        if job["status"] in ("succeeded", "failed"):
            return job
        time.sleep(0.2)
    raise AssertionError("job did not finish")


def test_health(client):
    api, _ = client
    assert api.get("/health").json()["status"] == "ok"


def test_upload_profile_and_cleanup(client):
    api, settings = client
    files = [
        ("files", ("stations.csv", b"id,temp\n1,10.5\n2,11.0\n3,9.5\n", "text/csv")),
        ("files", ("sub/readings.jsonl", b'{"a": 1}\n{"a": 2}\n', "application/octet-stream")),
    ]
    response = api.post("/jobs", files=files, data={"metadata": json.dumps({"name": "Uploaded", "license": "CC0-1.0"})})
    assert response.status_code == 202, response.text
    job = _wait(api, response.json()["id"])
    assert job["status"] == "succeeded", job
    assert job["summary"]["files_profiled"] == 2
    assert job["expires_at"] is not None

    profile = api.get(f"/jobs/{job['id']}/croissant")
    assert profile.headers["content-type"].startswith("application/ld+json")
    body = profile.json()
    assert body["name"] == "Uploaded"
    assert {n["contentUrl"] for n in body["distribution"] if n["@type"] == "cr:FileObject"} == \
        {"stations.csv", "sub/readings.jsonl"}
    # Uploaded files are gone once the job ends; only the result is kept.
    job_dirs = _job_dirs(settings)
    assert len(job_dirs) == 1 and not (job_dirs[0] / "input").exists()

    assert api.delete(f"/jobs/{job['id']}").status_code == 204
    assert api.get(f"/jobs/{job['id']}").status_code == 404
    assert _job_dirs(settings) == []


@pytest.mark.parametrize("name", ["../evil.csv", "/etc/passwd", "a/../../b.csv", "a\\b.csv", "C:/x.csv", ".."])
def test_rejects_escaping_paths(client, name):
    api, settings = client
    response = api.post("/jobs", files=[("files", (name, b"x\n1\n", "text/csv"))])
    assert response.status_code == 400, (name, response.text)
    assert _job_dirs(settings) == []


def test_limits(client):
    api, settings = client
    too_many = [("files", (f"f{i}.csv", b"x\n1\n", "text/csv")) for i in range(6)]
    assert api.post("/jobs", files=too_many).status_code == 413
    too_big = [("files", ("big.csv", b"x" * 20_000, "text/csv"))]
    assert api.post("/jobs", files=too_big).status_code == 413
    too_deep = [("files", ("a/b/c/d/e.csv", b"x\n1\n", "text/csv"))]
    assert api.post("/jobs", files=too_deep).status_code == 400
    duplicate = [("files", ("a.csv", b"x\n1\n", "text/csv")), ("files", ("a.csv", b"x\n2\n", "text/csv"))]
    assert api.post("/jobs", files=duplicate).status_code == 400
    assert _job_dirs(settings) == []


def test_disabled_inputs(client):
    api, _ = client
    assert api.post("/jobs", data={"path": "somewhere"}).status_code == 400
    response = api.post("/jobs", data={"databases": json.dumps([{"uri": "postgresql://u@h/d"}])})
    assert response.status_code == 400 and "disabled" in response.json()["detail"]
    assert api.post("/jobs").status_code == 400


def test_database_rules(client, tmp_path):
    api, settings = client
    settings.db_allowed_hosts = {"db.internal"}
    with_password = [{"uri": "postgresql://u:pw@db.internal/d"}]
    assert "password" in api.post("/jobs", data={"databases": json.dumps(with_password)}).json()["detail"]
    other_host = [{"uri": "postgresql://u@elsewhere/d"}]
    assert "not in" in api.post("/jobs", data={"databases": json.dumps(other_host)}).json()["detail"]
    bad_secret = [{"uri": "postgresql://u@db.internal/d", "password_secret": "../x"}]
    assert api.post("/jobs", data={"databases": json.dumps(bad_secret)}).status_code == 400


def test_server_side_path(client, tmp_path):
    api, settings = client
    root = tmp_path / "shared"
    (root / "ds").mkdir(parents=True)
    (root / "ds" / "a.csv").write_text("x\n1\n2\n3\n")
    settings.data_root = root.resolve()
    assert api.post("/jobs", data={"path": "../"}).status_code == 400
    response = api.post("/jobs", data={"path": "ds"})
    assert response.status_code == 202
    job = _wait(api, response.json()["id"])
    assert job["status"] == "succeeded"
    # Server-side data is never deleted by laminate.
    assert (root / "ds" / "a.csv").exists()


def test_unknown_metadata_field(client):
    api, _ = client
    response = api.post("/jobs", files=[("files", ("a.csv", b"x\n1\n", "text/csv"))],
                        data={"metadata": json.dumps({"nmae": "typo"})})
    assert response.status_code == 400


def _settings(tmp_path, **overrides):
    values = dict(scratch_dir=tmp_path / "jobs", max_files=2000, max_upload_bytes=10_000_000, max_depth=3,
                  job_timeout=120, executor="serial", ray_address=None)
    values.update(overrides)
    settings = Settings(**values)
    settings.data_root = None
    settings.db_allowed_hosts = set()
    return settings


def _upload_csv(api, data=None):
    files = [("files", ("c.csv", b"secret,n\nlmn8-canary-3f9a1c7e5b,1\nb,2\nc,3\nd,4\ne,5\nf,6\n", "text/csv"))]
    response = api.post("/jobs", files=files, data=data or {})
    assert response.status_code == 202, response.text
    job = _wait(api, response.json()["id"])
    assert job["status"] == "succeeded", job
    return job, api.get(f"/jobs/{job['id']}/croissant").json()


def test_values_off_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("LAMINATE_EXAMPLES", raising=False)
    monkeypatch.delenv("LAMINATE_SAMPLES", raising=False)
    api = TestClient(create_app(_settings(tmp_path)))
    # The deployer's off wins over a request's true.
    job, profile = _upload_csv(api, {"examples": "true", "samples": "true"})
    assert job["summary"]["values"] == {"examples": "off (deployer)", "samples": "off (deployer)"}
    assert "lmn8-canary-3f9a1c7e5b" not in json.dumps(profile)
    field = profile["recordSet"][0]["field"][1]
    assert "sample" not in field and "histogram" not in field["statistics"] and "mean" in field["statistics"]


def test_values_when_deployer_enables_them(tmp_path):
    api = TestClient(create_app(_settings(tmp_path, examples=True, samples=True)))
    job, profile = _upload_csv(api)
    assert job["summary"]["values"] == {"examples": "on", "samples": "on"}
    assert "lmn8-canary-3f9a1c7e5b" in json.dumps(profile)
    # A request may still turn them off.
    job, profile = _upload_csv(api, {"examples": "false", "samples": "false"})
    assert job["summary"]["values"] == {"examples": "off (request)", "samples": "off (request)"}
    assert "lmn8-canary-3f9a1c7e5b" not in json.dumps(profile)


def test_body_size_limit_before_reading(tmp_path):
    settings = _settings(tmp_path, max_upload_bytes=1024)
    api = TestClient(create_app(settings))
    response = api.post("/jobs", files=[("files", ("big.csv", b"x" * 5_000_000, "text/csv"))])
    assert response.status_code == 413
    assert _job_dirs(settings) == [] and list((settings.scratch_dir / "tmp").iterdir()) == []


def test_file_count_limits(tmp_path):
    many = [("files", (f"f{i}.bin", b"x", "application/octet-stream")) for i in range(1100)]
    accepted = TestClient(create_app(_settings(tmp_path / "a", max_files=2000))).post("/jobs", files=many)
    assert accepted.status_code == 202, accepted.text
    rejected = TestClient(create_app(_settings(tmp_path / "b", max_files=1000))).post("/jobs", files=many)
    assert rejected.status_code == 413 and "Too many files" in rejected.json()["detail"]


def test_field_size_and_broken_multipart(tmp_path):
    api = TestClient(create_app(_settings(tmp_path)))
    response = api.post("/jobs", files=[("files", ("a.csv", b"x\n1\n", "text/csv"))],
                        data={"metadata": "x" * 200_000})
    assert response.status_code == 413
    broken = api.post("/jobs", content=b"--nope\r\nbroken", headers={"content-type": "multipart/form-data; boundary=zzz"})
    assert broken.status_code == 400


def test_openapi_documents_the_upload(tmp_path):
    schema = TestClient(create_app(_settings(tmp_path))).get("/openapi.json").json()
    body = schema["paths"]["/jobs"]["post"]["requestBody"]["content"]["multipart/form-data"]["schema"]
    assert set(body["properties"]) == {"files", "path", "databases", "metadata", "examples", "samples"}


def test_orphaned_job_folders_are_removed_at_start(tmp_path):
    settings = _settings(tmp_path)
    orphan = settings.scratch_dir / ("a" * 32)
    orphan.mkdir(parents=True)
    keep = settings.scratch_dir / "not-a-job"
    keep.mkdir()
    create_app(settings)
    assert not orphan.exists() and keep.exists()
