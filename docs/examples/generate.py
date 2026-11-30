"""Regenerate the profile excerpts shown in the documentation.

Every JSON excerpt in the docs comes from this script, so the docs show what
laminate really emits. It builds a small example dataset, bakes it, and writes:

- ``weather/``: the example dataset;
- ``weather.jsonld``: its full profile;
- ``snippets/*.json``: one excerpt per node type, with long lists shortened;
- ``../content/openapi.json``: the HTTP API's OpenAPI document.

With ``LAMINATE_DOCS_PG_URI`` set (a disposable database with
``tests/postgres_fixture.sql`` loaded, password in ``PGPASSWORD``), it also
writes the database excerpts.

    uv run python docs/examples/generate.py
"""

import copy
import json
import os
import shutil
from pathlib import Path

import pandas as pd
import pikepdf

from croissant_laminate import DatasetMetadata, bake
from croissant_laminate.handlers.postgres import DatabaseSource

HERE = Path(__file__).resolve().parent
DATASET = HERE / "weather"
SNIPPETS = HERE / "snippets"

# Lists in excerpts are cut to this many items.
KEEP = 3


def build_dataset(root: Path) -> None:
    if root.exists():
        shutil.rmtree(root)
    (root / "observations").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "stations.csv").write_text(
        "station_id,name,elevation_m,opened,active\n"
        + "\n".join(
            f"{i},Station {i},{120 + i * 37.5},2019-{1 + i % 12:02d}-01,{'true' if i % 3 else 'false'}"
            for i in range(1, 41)
        )
        + "\n"
    )
    (root / "observations" / "2026-10.jsonl").write_text(
        "\n".join(
            json.dumps({
                "station_id": 1 + i % 40,
                "time": f"2026-10-{1 + i % 28:02d}T{i % 24:02d}:00:00Z",
                "temperature": round(12 + (i % 17) * 0.6, 1),
                "flags": ["estimated"] if i % 9 == 0 else [],
                "quality": ["good", "good", "suspect"][i % 3],
            })
            for i in range(200)
        )
        + "\n"
    )
    json.dump(
        {"regions": [{"code": f"R{i}", "name": f"Region {i}",
                      "centre": {"lat": 37.5 + i / 10, "lon": 22.0 + i / 10}} for i in range(8)]},
        open(root / "regions.json", "w"),
        indent=1,
    )
    with pd.ExcelWriter(root / "maintenance.xlsx") as writer:
        pd.DataFrame({
            "station_id": [3, 7, 7, 12],
            "date": ["2026-03-02", "2026-04-11", "2026-09-30", "2026-10-05"],
            "cost_eur": [120.0, 85.5, 240.0, None],
        }).to_excel(writer, sheet_name="Visits", index=False)
    pdf = pikepdf.new()
    for _ in range(3):
        pdf.add_blank_page()
    pdf.docinfo["/Title"] = "Station network handbook"
    pdf.docinfo["/Author"] = "Example Weather Service"
    pdf.docinfo["/Producer"] = "pikepdf"
    pdf.docinfo["/CreationDate"] = "D:20260115093000Z"
    pdf.save(root / "docs" / "handbook.pdf")
    (root / "docs" / "README.txt").write_text(
        "Hourly observations from 40 stations. Each station reports temperature and a quality flag.\n\n"
        "Stations are listed in stations.csv. Maintenance visits are in maintenance.xlsx."
    )
    (root / "docs" / "map.png").write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(64))


def shorten(node):
    """A copy with every list cut to KEEP items and every examples table to KEEP rows."""
    node = copy.deepcopy(node)

    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "examples" and isinstance(item, dict):
                    value[key] = {col: rows[:KEEP] for col, rows in item.items()}
                elif key == "examples" and isinstance(item, list):
                    value[key] = item[:KEEP]
                else:
                    walk(item)
        elif isinstance(value, list):
            del value[KEEP:]
            for item in value:
                walk(item)

    walk(node)
    return node


def write(name: str, node) -> None:
    (SNIPPETS / f"{name}.json").write_text(json.dumps(node, indent=2, ensure_ascii=False) + "\n")


def by_id(profile: dict, node_id: str) -> dict:
    for node in profile["distribution"] + profile["recordSet"]:
        if node["@id"] == node_id:
            return node
    raise KeyError(node_id)


def first_fields(record_set: dict, count: int) -> dict:
    record_set = copy.deepcopy(record_set)
    record_set["field"] = record_set["field"][:count]
    return record_set


def main() -> None:
    build_dataset(DATASET)
    SNIPPETS.mkdir(exist_ok=True)
    metadata = DatasetMetadata(
        name="Example weather stations",
        description="Hourly observations from 40 weather stations, with station metadata and documentation.",
        license="CC-BY-4.0",
        url="https://example.org/weather",
        cite_as="Example Weather Service (2026). Example weather stations.",
        version="1.2.0",
        date_published="2026-11-01",
        keywords=["weather", "stations"],
        in_language=["en"],
    )
    result = bake(DATASET, metadata=metadata)
    profile = result.profile
    # contentUrl values are relative to the dataset root, so the profile is
    # the same wherever the dataset was baked.
    (HERE / "weather.jsonld").write_text(json.dumps(profile, indent=2, ensure_ascii=False) + "\n")

    top = {k: v for k, v in profile.items() if k not in ("@context", "distribution", "recordSet")}
    top["distribution"] = ["…"]
    top["recordSet"] = ["…"]
    write("dataset", top)
    write("context", profile["@context"])
    write("fileset", by_id(profile, "fileset/observations"))
    write("fileobject", by_id(profile, "file/stations.csv"))
    write("fileobject-listed", by_id(profile, "file/docs/map.png"))
    write("csv", shorten(first_fields(by_id(profile, "recordset/file/stations.csv"), 2)))
    csv_fields = by_id(profile, "recordset/file/stations.csv")["field"]
    write("csv-field-boolean", shorten(next(f for f in csv_fields if f["name"] == "active")))
    write("xlsx-sheet", by_id(profile, "file/maintenance.xlsx/sheet/Visits"))
    write("xlsx", shorten(first_fields(by_id(profile, "recordset/file/maintenance.xlsx/sheet/Visits"), 1)))
    jsonl = by_id(profile, "recordset/file/observations/2026-10.jsonl")
    write("jsonl", shorten({**jsonl, "field": [f for f in jsonl["field"] if f["name"] in ("quality", "flags[*]")]}))
    json_rs = by_id(profile, "recordset/file/regions.json")
    write("json", shorten({**json_rs, "field": [f for f in json_rs["field"] if f["name"] in ("code", "centre.lat")]}))
    write("pdf", by_id(profile, "recordset/file/docs/handbook.pdf"))
    write("text", by_id(profile, "recordset/file/docs/README.txt"))

    from croissant_laminate.api import create_app

    (HERE.parent / "content").mkdir(exist_ok=True)
    (HERE.parent / "content" / "openapi.json").write_text(json.dumps(create_app().openapi(), indent=2) + "\n")

    uri = os.environ.get("LAMINATE_DOCS_PG_URI")
    if uri:
        db = bake(databases=[DatabaseSource(uri)]).profile
        name = DatabaseSource(uri).name
        write("database", by_id(db, f"database/{name}"))
        write("database-table", by_id(db, f"database/{name}/table/stations"))
        write("database-recordset",
              shorten(first_fields(by_id(db, f"recordset/database/{name}/table/stations"), 3)))
    print(f"Wrote {len(list(SNIPPETS.glob('*.json')))} snippets; problems: {result.problems or 'none'}")


if __name__ == "__main__":
    main()
