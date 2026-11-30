import json

import pandas as pd
import pytest

from croissant_laminate.handlers.postgres import DatabaseError, DatabaseSource, croissant_data_type, quote_ident
from croissant_laminate.metadata import DatasetMetadata
from croissant_laminate.runner import SerialRunner
from croissant_laminate.statistics import BOOLEAN, TEXT, ColumnAccumulator


def test_accumulator_matches_pandas():
    values = pd.Series([1.0, 2.5, None, 4.0, 10.0, 3.5])
    acc = ColumnAccumulator()
    acc.update(values[:3])
    acc.update(values[3:])
    acc.update_histogram(values)
    stats = acc.build_statistics()
    clean = values.dropna()
    assert stats.row_count == 5 and stats.missing_count == 1
    assert stats.mean == pytest.approx(clean.mean())
    assert stats.standard_deviation == pytest.approx(clean.std())
    assert stats.variance == pytest.approx(clean.var())
    assert (stats.min_value, stats.max_value) == (1.0, 10.0)
    assert sum(b["count"] for b in stats.histogram) == 5
    assert acc.numeric_data_type() == "sc:Float"


def test_accumulator_text_and_bool():
    text = ColumnAccumulator(TEXT)
    text.update(pd.Series(["a", "b", "a", None]))
    stats = text.build_statistics()
    assert stats.unique_count == 2 and stats.mean is None
    flags = ColumnAccumulator(BOOLEAN)
    flags.update(pd.Series([True, False, True]))
    assert flags.numeric_data_type() == "sc:Boolean"
    assert flags.build_statistics().median == 1.0


def test_statistics_omit_nulls_and_nan():
    acc = ColumnAccumulator()
    acc.update(pd.Series([5]))
    acc.update_histogram(pd.Series([5]))
    out = acc.build_statistics().to_dict("f")
    assert "standardDeviation" not in out   # NaN for a single value
    assert out["@id"] == "f/statistics"
    json.dumps(out, allow_nan=False)


@pytest.mark.parametrize("pg_type,expected", [
    ("integer", "sc:Integer"), ("bigint", "sc:Integer"), ("double precision", "sc:Float"),
    ("numeric", "sc:Float"), ("boolean", "sc:Boolean"), ("date", "sc:Date"),
    ("timestamp with time zone", "sc:DateTime"), ("time without time zone", "sc:Time"),
    ("character varying", "sc:Text"), ("jsonb", "sc:Text"), ("ARRAY", "sc:Text"), (None, "sc:Text"),
])
def test_postgres_types(pg_type, expected):
    assert croissant_data_type(pg_type) == expected


def test_database_source():
    source = DatabaseSource("postgresql://reader:pw@db.example.org:5433/weather")
    assert source.name == "weather"
    assert source.public_url == "postgresql://db.example.org:5433/weather"
    assert "pw" not in source.safe_repr and "pw" in source.connection_string()
    assert DatabaseSource("timescaledb://u@h/d").engine_label == "TimescaleDB"
    assert "secret" in DatabaseSource("postgresql://u@h/d", password="secret").connection_string()
    with pytest.raises(DatabaseError):
        DatabaseSource("mysql://u@h/d")
    with pytest.raises(DatabaseError):
        DatabaseSource("postgresql://u@h")


def test_quote_ident():
    assert quote_ident('note"quoted') == '"note""quoted"'
    assert quote_ident("Readings") == '"Readings"'


def test_metadata_yaml(tmp_path):
    path = tmp_path / "meta.yaml"
    path.write_text("name: Stations\nkeywords: weather\nin_language: [en, el]\nversion: 2.0.0\n")
    meta = DatasetMetadata.from_yaml(path)
    assert meta.keywords == ["weather"] and meta.in_language == ["en", "el"] and meta.version == "2.0.0"
    merged = meta.merged(DatasetMetadata(name="Override"))
    assert merged.name == "Override" and merged.keywords == ["weather"]
    path.write_text("nmae: typo\n")
    with pytest.raises(ValueError, match="Unknown metadata field"):
        DatasetMetadata.from_yaml(path)


def _boom(x):
    raise RuntimeError(f"bad {x}")


def test_serial_runner_reports_failures():
    outcomes = SerialRunner().map(_boom, [(1,)])
    assert not outcomes[0].ok and "bad 1" in outcomes[0].error
