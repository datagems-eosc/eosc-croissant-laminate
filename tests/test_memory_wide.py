"""Memory stays bounded on wide files (notes/12a R1): 300 columns, 300 JSON paths.

Slow; run with ``pytest -m slow`` (nightly in CI). LAMINATE_WIDE_ROWS sets the
CSV's rows (default 1,000,000); the JSON Lines file gets half as many records.
"""

import json
import os
import subprocess
import sys
import textwrap

import numpy as np
import pytest

from croissant_laminate import statistics

pytestmark = pytest.mark.slow

ROWS = int(os.environ.get("LAMINATE_WIDE_ROWS", "1000000"))
COLUMNS = 300
# The per-file budgets, plus room for the interpreter, pandas chunks and the profile.
LIMIT_MB = (statistics.EXACT_VALUES_PER_FILE + statistics.UNIQUE_HASHES_PER_FILE) * 8 / 1e6 + 600


def _write_csv(path):
    rng = np.random.default_rng(3)
    with open(path, "w") as out:
        out.write(",".join(f"c{i}" for i in range(COLUMNS)) + "\n")
        for start in range(0, ROWS, 10_000):
            block = rng.normal(size=(min(10_000, ROWS - start), COLUMNS)).round(3)
            out.write("\n".join(",".join(map(str, row)) for row in block) + "\n")


def _write_jsonl(path):
    rng = np.random.default_rng(4)
    with open(path, "w") as out:
        for _ in range(ROWS // 2):
            out.write(json.dumps({f"k{i}": float(v) for i, v in enumerate(rng.normal(size=COLUMNS).round(3))}) + "\n")


def _peak_rss_mb(folder) -> float:
    code = textwrap.dedent(f"""
        from croissant_laminate import bake
        bake({str(folder)!r})
        # VmHWM restarts at exec; ru_maxrss would carry over pytest's own peak.
        print(next(int(l.split()[1]) for l in open("/proc/self/status") if l.startswith("VmHWM:")) / 1024)
    """)
    out = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    return float(out.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("writer,name", [(_write_csv, "wide.csv"), (_write_jsonl, "wide.jsonl")])
def test_wide_file_memory(tmp_path, writer, name):
    writer(tmp_path / name)
    peak = _peak_rss_mb(tmp_path)
    assert peak < LIMIT_MB, f"{name}: peak RSS {peak:.0f} MB over {LIMIT_MB:.0f} MB"
