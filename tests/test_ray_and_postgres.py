"""Slower tests: a local Ray instance, and a real PostgreSQL database.

The PostgreSQL test runs when LAMINATE_TEST_PG_URI points at a disposable
database (password in PGPASSWORD); see tests/README or the CI workflow.
"""

import os

import pytest

from croissant_laminate import bake
from croissant_laminate.validate import is_available, validate_profile


@pytest.mark.ray
def test_ray_matches_serial(sample_dir):
    from croissant_laminate.runner import RayRunner

    runner = RayRunner(num_cpus=2)
    try:
        with_ray = bake(sample_dir, runner=runner)
    finally:
        runner.close()
    serial = bake(sample_dir)
    assert [n["@id"] for n in with_ray.profile["distribution"]] == [n["@id"] for n in serial.profile["distribution"]]
    assert [n["@id"] for n in with_ray.profile["recordSet"]] == [n["@id"] for n in serial.profile["recordSet"]]
    assert with_ray.files_profiled == serial.files_profiled
    # The same numbers, types and samples, whichever executor ran the tasks.
    assert _without_stamps(with_ray) == _without_stamps(serial)
    assert os.environ.get("RAY_USAGE_STATS_ENABLED") == "0"


def _without_stamps(result):
    import json
    import re
    return re.sub(r'"generatedAt": "[^"]*"', "", json.dumps(result.profile["recordSet"], sort_keys=True))


PG_URI = os.environ.get("LAMINATE_TEST_PG_URI")
needs_pg = pytest.mark.skipif(not PG_URI, reason="LAMINATE_TEST_PG_URI not set")


@pytest.mark.postgres
@needs_pg
def test_postgres_profile():
    """Expects the schema created by tests/postgres_fixture.sql."""
    from croissant_laminate.handlers.postgres import DatabaseSource

    result = bake(databases=[DatabaseSource(PG_URI)])
    profile = result.profile
    db = profile["distribution"][0]
    assert db["@type"] == ["cr:FileObject", "dg:DatabaseConnection"]
    assert len(db["sha256"]) == 64
    assert "@" not in db["contentUrl"]
    tables = {n["name"] for n in profile["distribution"][1:]}
    # Base tables of the public schema; partitions through their parent.
    assert tables == {"stations", "Readings", "empty_table", "meas", "no_key"}
    records = {r["name"]: r for r in profile["recordSet"]}
    types = {f["name"]: f["dataType"] for f in records["Readings"]["field"]}
    assert types["Taken At"] == "sc:DateTime" and types['note"quoted'] == "sc:Text" and types["t"] == "sc:Time"
    assert len(records["stations"]["examples"]["id"]) == 30
    assert all(len(f["sample"]) <= 3 for f in records["stations"]["field"])
    # jsonb and array samples are JSON, not Python reprs.
    samples = {f["name"]: f["sample"] for f in records["Readings"]["field"]}
    assert samples["payload"][0].startswith('{"k": ') and samples["tags"] == ['["a", "b"]']
    # A json column (no equality operator) still gets samples, through its text form.
    assert records["no_key"]["field"][0]["sample"][0].startswith('{"k"')
    # Skipped objects are reported, other schemas named, system schemas not.
    notes = " | ".join(p["message"] for p in result.problems if p["kind"] == "info")
    assert "views v_hot" in notes and "materialized views mv" in notes and "meas_2025" in notes
    assert "other (1 table)" in notes and "pg_catalog" not in notes and "information_schema" not in notes
    if is_available():
        assert validate_profile(profile).errors == []
    # Same schema, same checksum; tables with a primary key give the same samples and examples.
    again = bake(databases=[DatabaseSource(PG_URI)]).profile
    assert again["distribution"][0]["sha256"] == db["sha256"]
    first = {r["name"]: r for r in again["recordSet"]}
    assert first["stations"]["examples"] == records["stations"]["examples"]
    assert [f["sample"] for f in first["stations"]["field"]] == [f["sample"] for f in records["stations"]["field"]]


@pytest.mark.postgres
@needs_pg
def test_postgres_session_is_read_only():
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    from croissant_laminate.handlers.postgres import DatabaseSource, _engine

    engine = _engine(DatabaseSource(PG_URI).connection_string(), 5000)
    with engine.connect() as conn, pytest.raises(DBAPIError, match="read-only"):
        conn.execute(text("CREATE TABLE should_fail (x int)"))
    engine.dispose()
