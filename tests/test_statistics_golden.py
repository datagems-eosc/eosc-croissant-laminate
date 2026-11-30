"""Golden values for the statistics: the cases that were wrong in 0.1.0 (notes/12, R1)."""

import numpy as np
import pandas as pd
import pytest

from croissant_laminate import statistics
from croissant_laminate.statistics import BOOLEAN, NUMERIC, ColumnAccumulator, FileBudget, Reservoir


def stats_of(values, kind=NUMERIC, chunk=None, budget=None):
    acc = ColumnAccumulator(kind, budget)
    series = pd.Series(values)
    step = chunk or max(len(series), 1)
    for start in range(0, len(series), step):
        acc.update(series.iloc[start:start + step])
    if acc.needs_histogram():
        acc.update_histogram(series)
    return acc, acc.build_statistics()


def test_skewed_median_and_p95_are_exact():
    _, s = stats_of([1.0] * 990 + [1_000_000.0] * 10)
    assert s.median == 1 and s.percentile95 == 1 and s.percentile05 == 1


def test_median_of_two_values():
    _, s = stats_of([1.0, 4.0])
    assert s.median == 2.5


def test_quantiles_match_numpy_across_chunks():
    values = np.random.default_rng(7).lognormal(size=1_000_000)
    _, s = stats_of(values, chunk=123_457)
    p05, median, p95 = np.quantile(values, [0.05, 0.5, 0.95])
    assert s.median == pytest.approx(median, abs=1e-12)
    assert s.percentile05 == pytest.approx(p05, abs=1e-12)
    assert s.percentile95 == pytest.approx(p95, abs=1e-12)


@pytest.mark.parametrize("values", [
    [1e9 + 1, 1e9 + 2, 1e9 + 3],
    list(1e12 + np.arange(2000.0)),
])
def test_variance_with_large_mean(values):
    _, s = stats_of(values, chunk=7)
    assert s.variance == pytest.approx(np.var(values, ddof=1), rel=1e-9)
    assert s.standard_deviation == pytest.approx(np.std(values, ddof=1), rel=1e-9)
    assert s.mean == pytest.approx(np.mean(values), rel=1e-15)


def test_unique_count_exact_across_chunks():
    values = np.concatenate([np.arange(200_000), np.arange(100_000)])
    _, s = stats_of(values, chunk=50_000)
    assert s.unique_count == 200_000


def test_unique_count_left_out_when_over_budget(monkeypatch):
    monkeypatch.setattr(statistics, "UNIQUE_HASHES_PER_FILE", 1000)
    acc, s = stats_of(np.arange(5000), chunk=700)
    assert s.unique_count is None and acc.unique_dropped
    assert "uniqueCount" not in s.to_dict("f")


def test_unique_budget_is_shared_but_small_columns_keep_their_count(monkeypatch):
    monkeypatch.setattr(statistics, "UNIQUE_HASHES_PER_FILE", 1000)
    budget = FileBudget()
    small, _ = stats_of([1, 2, 2, 3], budget=budget)
    big, _ = stats_of(np.arange(5000), budget=budget, chunk=500)
    assert small.unique_count() == 3 and big.unique_count() is None


def _rank_error(values, estimate, q):
    ordered = np.sort(values)
    return abs(np.searchsorted(ordered, estimate) / len(ordered) - q)


def test_sketch_above_the_value_budget(monkeypatch):
    monkeypatch.setattr(statistics, "EXACT_VALUES_PER_FILE", 1000)
    values = np.random.default_rng(11).lognormal(size=200_000)
    acc, s = stats_of(values, chunk=10_000)
    assert acc.approximate
    assert _rank_error(values, s.median, 0.5) < 0.005
    assert _rank_error(values, s.percentile95, 0.95) < 0.005
    _, again = stats_of(values, chunk=10_000)
    assert (again.median, again.percentile05, again.percentile95) == (s.median, s.percentile05, s.percentile95)


def test_budget_switch_applies_to_every_column_of_the_file(monkeypatch):
    monkeypatch.setattr(statistics, "EXACT_VALUES_PER_FILE", 100)
    budget = FileBudget()
    first = ColumnAccumulator(NUMERIC, budget)
    first.update(pd.Series(np.arange(80.0)))
    second = ColumnAccumulator(NUMERIC, budget)
    second.update(pd.Series(np.arange(80.0)))
    assert first.approximate and second.approximate
    assert first.build_statistics().median == pytest.approx(39.5, rel=0.02)


def test_boolean_tie_gives_false_and_no_percentiles():
    _, s = stats_of([True, True, True, False, False, False], kind=BOOLEAN)
    assert s.median == 0.0 and s.mean == 0.5
    assert s.percentile05 is None and s.percentile95 is None


def test_boolean_strings():
    _, s = stats_of(["true", "FALSE", "True", None], kind=BOOLEAN)
    assert s.row_count == 3 and s.missing_count == 1 and s.median == 1.0


def test_reservoir_is_seeded_and_uniform_enough():
    a, b = Reservoir(42), Reservoir(42)
    a.add_many(list(range(100_000)))
    for v in range(100_000):
        b.add(v)
    assert a.items == b.items and len(a.items) == 10
    other = Reservoir(43)
    other.add_many(list(range(100_000)))
    assert other.items != a.items
    # Every position of the stream can be picked: the mean of many samples is near the middle.
    means = []
    for seed in range(200):
        r = Reservoir(seed)
        r.add_many(list(range(1000)))
        means.append(np.mean(r.items))
    assert np.mean(means) == pytest.approx(499.5, rel=0.05)


def test_pending_duplicates_do_not_cost_a_count(monkeypatch):
    """Many columns with few distinct values each: the budget counts distinct hashes, not pending ones."""
    monkeypatch.setattr(statistics, "UNIQUE_HASHES_PER_FILE", 5000)
    budget = FileBudget()
    columns = [ColumnAccumulator(NUMERIC, budget) for _ in range(20)]
    for _ in range(10):
        for acc in columns:
            acc.update(pd.Series(np.arange(200.0)))   # 200 distinct values per column, seen ten times
    assert [acc.unique_count() for acc in columns] == [200] * 20
