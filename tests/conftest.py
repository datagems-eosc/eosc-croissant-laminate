import json
import os
from pathlib import Path

import pandas as pd
import pikepdf
import pytest


def build_sample(root: Path) -> Path:
    """A small dataset with every supported type, nesting and edge cases."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "stations.csv").write_text(
        "id,name,elevation,opened,active\n"
        + "\n".join(f"{i},Station {i},{i * 10.5},2020-01-{1 + i % 28:02d},{'true' if i % 2 else 'false'}"
                    for i in range(1, 41))
        + "\n"
    )
    (root / "semicolon.csv").write_text("a;b\n1;x\n2;y\n3;z\n")
    with pd.ExcelWriter(root / "survey.xlsx") as writer:
        pd.DataFrame({"q": [1, 2, 3], "answer": ["yes", "no", "yes"]}).to_excel(writer, sheet_name="Responses", index=False)
        pd.DataFrame().to_excel(writer, sheet_name="Empty", index=False)
        pd.DataFrame({"x": [1.5, 2.5, None]}).to_excel(writer, sheet_name="Numbers", index=False)
    json.dump([{"name": f"p{i}", "pop": i * 100, "loc": {"lat": 37.9, "lon": 23.7 + i / 100}} for i in range(6)],
              open(root / "places.json", "w"))
    nested = root / "nested" / "deeper"
    nested.mkdir(parents=True)
    (root / "nested" / "readings.jsonl").write_text(
        "\n".join(json.dumps({"station": i % 5, "temp": 10 + i * 0.5, "tags": ["a", "b"][: i % 3]}) for i in range(30))
    )
    (nested / "codes.csv").write_text("code,count\nA,1\nB,2\nC,3\n")
    (nested / "notes.txt").write_text("This is a short note. It has two sentences.\n\nA second paragraph!")
    docs = root / "docs with space"
    docs.mkdir()
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.add_blank_page()
    pdf.docinfo["/Title"] = "Station handbook"
    pdf.docinfo["/Author"] = "Jane Doe"
    pdf.save(docs / "handbook.pdf")
    (root / "blob.bin").write_bytes(bytes(range(256)))
    (root / "broken.json").write_text('{"a": [1, 2,')
    os.symlink("/etc/hostname", root / "outside_link")
    return root


@pytest.fixture(scope="session")
def sample_dir(tmp_path_factory) -> Path:
    return build_sample(tmp_path_factory.mktemp("data") / "sample")


@pytest.fixture(scope="session")
def sample_profile(sample_dir):
    from croissant_laminate import DatasetMetadata, bake

    return bake(sample_dir, metadata=DatasetMetadata(description="Sample", license="CC-BY-4.0"))


def nodes_by_id(profile: dict) -> dict:
    nodes = {}
    for node in profile["distribution"] + profile["recordSet"]:
        nodes[node["@id"]] = node
        for f in node.get("field", []):
            nodes[f["@id"]] = f
    return nodes
