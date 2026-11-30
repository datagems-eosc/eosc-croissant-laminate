"""Type inference, determinism, labels and problem reporting (notes/12, R4–R6, R13, R15)."""

import gzip
import json

import pytest

from conftest import nodes_by_id
from croissant_laminate import bake
from croissant_laminate.statistics import TypeClassifier


def classify(values):
    c = TypeClassifier()
    for v in values:
        c.add(v)
    return c.kind


@pytest.mark.parametrize("values,kind", [
    (["01234", "00012"], None),            # leading zeros: text
    (["1.0", "2.0", "4.0"], "float"),
    (["1", "2", "4"], "int"),
    (["0", "1", "1"], "int"),              # 0/1 flags are integers, not booleans
    (["true", "FALSE"], "bool"),
    (["1", "2.5"], "float"),
    ([".5", "1e5", "-3"], "float"),
    (["007.5"], None),
    (["2026-01-01", "2026-12-31"], "date"),
    (["2026-01-01T10:00:00Z", "2026-01-01 10:00"], "datetime"),
    (["2026-01-01", "2026-01-01T10:00"], None),
    (["1"] * 395 + ["word"] * 5, None),
])
def test_type_classes(values, kind):
    assert classify(values) == kind


def _csv_field(profile, name, column):
    rs = nodes_by_id(profile)[f"recordset/file/{name}"]
    return next(f for f in rs["field"] if f["name"] == column), rs


def test_csv_types_samples_and_examples(tmp_path):
    rows = ["zip,n,x,flag,when,mixed"]
    for i in range(40):
        rows.append(f"0{1000 + i},{i if i % 7 else ''},{i}.0,{'true' if i % 2 else 'FALSE'},2026-01-{1 + i % 28:02d},"
                    f"{'word' if i == 39 else i}")
    (tmp_path / "t.csv").write_text("\n".join(rows) + "\n")
    profile = bake(tmp_path).profile
    types = {f["name"]: f["dataType"] for f in nodes_by_id(profile)["recordset/file/t.csv"]["field"]}
    assert types == {"zip": "sc:Text", "n": "sc:Integer", "x": "sc:Float", "flag": "sc:Boolean",
                     "when": "sc:Date", "mixed": "sc:Text"}
    zip_field, rs = _csv_field(profile, "t.csv", "zip")
    # Leading zeros survive in samples and examples; text columns get text statistics.
    assert all(isinstance(v, str) and v.startswith("0") for v in zip_field["sample"])
    assert rs["examples"]["zip"][0] == "01000"
    assert "mean" not in zip_field["statistics"] and zip_field["statistics"]["uniqueCount"] == 40
    assert rs["examples"]["n"][:2] == [None, 1] and rs["examples"]["flag"][:2] == [False, True]
    flag, _ = _csv_field(profile, "t.csv", "flag")
    assert flag["statistics"]["mean"] == 0.5 and flag["statistics"]["median"] == 0.0


def test_output_is_byte_identical(tmp_path, sample_dir, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "0")
    first = json.dumps(bake(sample_dir).profile, sort_keys=True)
    second = json.dumps(bake(sample_dir).profile, sort_keys=True)
    assert first == second
    assert '"generatedAt": "1970-01-01T00:00:00+00:00"' in first


def test_malformed_rows_are_counted(tmp_path):
    (tmp_path / "r.csv").write_text('a,b\n1,x\n2,y\n1,2,3,4\n9\n\n3,"z\nz"\n4,w\n5,v,extra\n')
    result = bake(tmp_path)
    numbers = nodes_by_id(result.profile)["recordset/file/r.csv"]["field"][0]["statistics"]
    assert numbers["rowCount"] == 5   # 1, 2, 9 (padded), 3, 4
    problems = {p["kind"]: p["message"] for p in result.problems if p["item"] == "r.csv"}
    assert problems["skipped"].startswith("2 malformed rows") and "lines 4, 10" in problems["skipped"]
    assert problems["info"].startswith("1 row with fewer fields") and "line 5" in problems["info"]


@pytest.mark.parametrize("name,content,kind,record_set", [
    ("bad.json", '{"a": [1, 2,', "failed", False),
    ("nan.json", '[{"a": NaN}, {"a": 1}]', "failed", False),
    ("trailing.json", '[{"a": 1}, {"a": 2}] garbage', "partial", True),
    ("lines.jsonl", '{"a": 1}\nnot json\n{"a": 2}\n', "partial", True),
])
def test_json_problems(tmp_path, name, content, kind, record_set):
    (tmp_path / name).write_text(content)
    result = bake(tmp_path)
    found = [p for p in result.problems if p["item"] == name]
    assert [p["kind"] for p in found] == [kind]
    assert (f"recordset/file/{name}" in nodes_by_id(result.profile)) == record_set
    if name == "nan.json":
        assert "NaN or Infinity" in found[0]["message"]


def test_labels_for_tabs_and_compression(tmp_path):
    (tmp_path / "tabs.csv").write_text("a\tb\n1\t2\n3\t4\n")
    (tmp_path / "real.tsv").write_text("a\tb\n1\t2\n")
    with gzip.open(tmp_path / "comp.csv.gz", "wt") as handle:
        handle.write("a,b\n1,2\n")
    nodes = nodes_by_id(bake(tmp_path).profile)
    assert nodes["file/tabs.csv"]["encodingFormat"] == "text/tab-separated-values"
    assert nodes["file/real.tsv"]["encodingFormat"] == "text/tab-separated-values"
    assert [f["name"] for f in nodes["recordset/file/real.tsv"]["field"]] == ["a", "b"]
    assert nodes["file/comp.csv.gz"]["encodingFormat"] == "application/gzip"
    assert "recordset/file/comp.csv.gz" not in nodes


def test_non_utf8_and_duplicate_headers_are_noted(tmp_path):
    (tmp_path / "latin.csv").write_bytes("name,x,x\ncafé,1,2\nnaïve,3,4\n".encode("latin-1"))
    result = bake(tmp_path)
    messages = [p["message"] for p in result.problems if p["item"] == "latin.csv"]
    assert any("read UTF-8 only" in m for m in messages)
    assert any("duplicate column names 'x'" in m for m in messages)


def test_privacy_switches(tmp_path, sample_dir):
    canary = "lmn8-canary-3f9a1c7e5b"
    (tmp_path / "c.csv").write_text(f"secret,n,tiny\n{canary},1,5\nother,2,\nthird,3,\n")
    (tmp_path / "c.json").write_text(json.dumps([{"who": canary, "v": 1}, {"who": "x", "v": 2}]))
    profile = bake(tmp_path, include_examples=False, include_samples=False).profile
    text = json.dumps(profile)
    assert canary not in text
    for record_set in profile["recordSet"]:
        assert "examples" not in record_set
        for f in record_set["field"]:
            assert "sample" not in f
            stats = f["statistics"]
            for key in ("min", "max", "range", "median", "percentile05", "percentile95", "histogram", "topValues"):
                assert key not in stats
            if stats.get("rowCount", 0) < 5:
                assert "mean" not in stats
    pdf = nodes_by_id(bake(sample_dir, include_samples=False).profile)["recordset/file/docs%20with%20space/handbook.pdf"]
    assert "dg:author" not in pdf and "dg:title" not in pdf and pdf["pagesCount"] == 2


def test_long_text_values_do_not_blow_up_memory(tmp_path):
    # One 2 MB value among 200k short ones: a fixed-width copy of the column
    # (the bug fixed in 0.2.0) would need about 1.6 TB.
    with open(tmp_path / "long.csv", "w") as out:
        out.write("id,text\n0," + "x" * 2_000_000 + "\n")
        out.write("".join(f"{i},short {i}\n" for i in range(1, 200_000)))
    result = bake(tmp_path)
    text = nodes_by_id(result.profile)["recordset/file/long.csv"]["field"][1]
    assert text["statistics"]["uniqueCount"] == 200_000
    assert not [p for p in result.problems if p["kind"] == "failed"]
