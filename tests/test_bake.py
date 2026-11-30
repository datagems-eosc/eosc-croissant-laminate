import hashlib
import itertools
import json
import shutil

import pytest

from conftest import nodes_by_id
from croissant_laminate import DatasetMetadata, bake
from croissant_laminate.context import CONFORMS_TO
from croissant_laminate.validate import is_available, validate_profile


def test_top_level(sample_profile):
    profile = sample_profile.profile
    assert profile["@type"] == "sc:Dataset"
    assert profile["conformsTo"] == CONFORMS_TO
    assert profile["name"] == "sample"
    assert profile["version"] == "1.0.0"
    assert profile["license"] == "CC-BY-4.0"


def test_inventory(sample_profile, sample_dir):
    nodes = nodes_by_id(sample_profile.profile)
    files = {n["contentUrl"]: n for n in sample_profile.profile["distribution"] if n["@type"] == "cr:FileObject"
             and "contentUrl" in n}
    # Every regular file at any depth is listed with a relative path, hidden files included.
    expected = {
        "stations.csv", "semicolon.csv", "survey.xlsx", "places.json", "blob.bin", "broken.json",
        "nested/readings.jsonl", "nested/deeper/codes.csv", "nested/deeper/notes.txt",
        "docs with space/handbook.pdf",
    }
    assert set(files) == expected
    # The link pointing outside the dataset is not listed, and is reported.
    assert {"item": "outside_link", "kind": "failed",
            "message": "not listed: a link outside the dataset, or not a regular file"} in sample_profile.problems
    # Content checksums, not path checksums.
    for rel, node in files.items():
        assert node["sha256"] == hashlib.sha256((sample_dir / rel).read_bytes()).hexdigest()
        assert node["contentSize"] == f"{(sample_dir / rel).stat().st_size} B"
        assert "containedIn" not in node
    # One FileSet per folder holding files.
    filesets = {n["contentUrl"]: n for n in sample_profile.profile["distribution"] if n["@type"] == "cr:FileSet"}
    assert set(filesets) == {"nested", "nested/deeper", "docs with space"}
    assert filesets["nested/deeper"]["includes"] == "nested/deeper/*"
    assert len(nodes) == len(set(nodes))


def test_ids_unique_and_references_resolve(sample_profile):
    profile = sample_profile.profile
    all_ids = [n["@id"] for n in profile["distribution"] + profile["recordSet"]]
    all_ids += [f["@id"] for r in profile["recordSet"] for f in r.get("field", [])]
    assert len(all_ids) == len(set(all_ids))
    known = set(all_ids)
    for record_set in profile["recordSet"]:
        for f in record_set.get("field", []):
            assert f["source"]["fileObject"]["@id"] in known
    for node in profile["distribution"]:
        if "containedIn" in node:
            assert node["containedIn"]["@id"] in known


def test_csv_record_set(sample_profile):
    nodes = nodes_by_id(sample_profile.profile)
    rs = nodes["recordset/file/stations.csv"]
    types = {f["name"]: f["dataType"] for f in rs["field"]}
    assert types == {"id": "sc:Integer", "name": "sc:Text", "elevation": "sc:Float",
                     "opened": "sc:Date", "active": "sc:Boolean"}
    elevation = next(f for f in rs["field"] if f["name"] == "elevation")
    stats = elevation["statistics"]
    assert stats["rowCount"] == 40
    assert stats["min"] == 10.5 and stats["max"] == 420.0
    assert stats["mean"] == pytest.approx(sum(i * 10.5 for i in range(1, 41)) / 40)
    assert stats["missingCount"] == 0
    assert len(json.loads(stats["histogram"])) == 10
    assert len(elevation["sample"]) == 10
    # Examples are plain JSON (cr:examples is @json): the first 30 rows.
    assert len(rs["examples"]["id"]) == 30
    # No LLM output.
    assert "semanticType" not in elevation


def test_excel_sheets(sample_profile):
    nodes = nodes_by_id(sample_profile.profile)
    assert "recordset/file/survey.xlsx/sheet/Responses" in nodes
    assert "recordset/file/survey.xlsx/sheet/Numbers" in nodes
    assert "recordset/file/survey.xlsx/sheet/Empty" not in nodes
    sheet = nodes["file/survey.xlsx/sheet/Numbers"]
    assert sheet["containedIn"] == {"@id": "file/survey.xlsx"}


def test_json_record_sets(sample_profile):
    nodes = nodes_by_id(sample_profile.profile)
    places = nodes["recordset/file/places.json"]
    assert places["jsonShape"] == "array_of_records"
    assert places["recordCount"] == 6
    assert {f["name"] for f in places["field"]} == {"name", "pop", "loc.lat", "loc.lon"}
    lines = nodes["recordset/file/nested/readings.jsonl"]
    assert lines["jsonShape"] == "json_lines"
    extracts = {f["name"]: (f["source"]["extract"], f["isArray"]) for f in lines["field"]}
    assert extracts["station"] == ({"column": "station"}, False)
    assert extracts["tags[*]"] == ({"jsonPath": "$.tags[*]"}, True)
    # Unparseable JSON is listed, has no record set, and is reported.
    assert "recordset/file/broken.json" not in nodes and "file/broken.json" in nodes
    assert any(p["item"] == "broken.json" and p["kind"] == "failed" for p in sample_profile.problems)


def test_documents(sample_profile):
    nodes = nodes_by_id(sample_profile.profile)
    pdf = nodes["recordset/file/docs%20with%20space/handbook.pdf"]
    assert pdf["dg:title"] == "Station handbook" and pdf["dg:author"] == "Jane Doe"
    assert pdf["pagesCount"] == 2
    text = nodes["recordset/file/nested/deeper/notes.txt"]
    assert text["dg:language"] == "en"
    assert text["numParagraphs"] == 2 and text["numWords"] == 12
    assert "summary" not in text and "keywords" not in text


def test_unprofiled_files_only_listed(sample_profile):
    nodes = nodes_by_id(sample_profile.profile)
    assert nodes["file/blob.bin"]["encodingFormat"] == "application/octet-stream"
    assert "recordset/file/blob.bin" not in nodes


def test_deterministic_ids(sample_dir):
    first = bake(sample_dir).profile
    second = bake(sample_dir).profile
    assert [n["@id"] for n in first["distribution"]] == [n["@id"] for n in second["distribution"]]
    assert [n["@id"] for n in first["recordSet"]] == [n["@id"] for n in second["recordSet"]]


def test_metadata_defaults_and_overrides(tmp_path):
    (tmp_path / "a.csv").write_text("x\n1\n2\n3\n")
    meta = DatasetMetadata(name="My data", keywords=["k1"], cite_as="Doe 2026", version="2.1.0")
    profile = bake(tmp_path, metadata=meta).profile
    assert profile["name"] == "My data" and profile["keywords"] == ["k1"]
    assert profile["citeAs"] == "Doe 2026" and profile["version"] == "2.1.0"
    assert "description" not in profile


def test_nothing_to_profile():
    with pytest.raises(ValueError):
        bake()


@pytest.mark.skipif(not is_available(), reason="mlcroissant not installed")
def test_valid_croissant(sample_profile):
    report = validate_profile(sample_profile.profile)
    assert report.errors == []


@pytest.mark.skipif(not is_available(), reason="mlcroissant not installed")
def test_records_load_with_mlcroissant(sample_profile, sample_dir, tmp_path):
    """Comma CSVs, nested folders and JSON with scalar paths load through the reference reader."""
    import mlcroissant as mlc

    data = tmp_path / "data"
    shutil.copytree(sample_dir, data, symlinks=True)
    (data / "croissant.jsonld").write_text(json.dumps(sample_profile.profile, default=str))
    dataset = mlc.Dataset(jsonld=str(data / "croissant.jsonld"))
    for record_set in ("recordset/file/stations.csv", "recordset/file/nested/deeper/codes.csv",
                       "recordset/file/places.json"):
        records = list(itertools.islice(dataset.records(record_set=record_set), 3))
        assert len(records) == 3
