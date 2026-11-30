"""Benchmark laminate on a folder, serially and with Ray (notes/12a R9).

    uv run --extra ray --extra validate python bench/bench.py FOLDER [--executors serial ray:4 ray:8]
                                                               [--per-dataset] [--out results.json]

FOLDER is profiled as one dataset with each executor. With --per-dataset, each
of its subfolders is also profiled on its own, serially, and validated. Every
run is a separate process; "rss" is the peak resident memory of that process
(Linux VmHWM; Ray workers are separate processes and are not included).
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RUN = """
import json, resource, sys, time
from croissant_laminate import bake
from croissant_laminate.runner import make_runner
folder, kind, cpus, out = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]


def peak_mb():
    # VmHWM restarts at exec; ru_maxrss would carry over the parent's peak.
    for line in open("/proc/self/status"):
        if line.startswith("VmHWM:"):
            return round(int(line.split()[1]) / 1024)
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)


runner = make_runner(kind, num_cpus=int(cpus) if cpus != "-" else None)
start = time.time()
try:
    result = bake(folder, runner=runner)
finally:
    runner.close()
elapsed = time.time() - start
text = json.dumps(result.profile)
open(out, "w").write(text)
print(json.dumps({
    "seconds": round(elapsed, 2),
    "rss_mb": peak_mb(),
    "profile_kb": round(len(text) / 1024),
    "files_listed": result.files_listed,
    "files_profiled": result.files_profiled,
    "problems": {k: sum(1 for p in result.problems if p["kind"] == k) for k in ("failed", "partial", "skipped", "info")},
}))
"""


def run(folder: Path, executor: str, validate: bool) -> dict:
    kind, _, cpus = executor.partition(":")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "croissant.jsonld"
        proc = subprocess.run([sys.executable, "-c", RUN, str(folder), kind, cpus or "-", str(out)],
                              capture_output=True, text=True, env={**os.environ, "RAY_USAGE_STATS_ENABLED": "0"})
        if proc.returncode != 0:
            return {"error": proc.stderr.strip().splitlines()[-1] if proc.stderr else f"exit {proc.returncode}"}
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        if validate:
            from croissant_laminate.validate import validate_profile

            start = time.time()
            report = validate_profile(json.loads(out.read_text()))
            result.update(validate_seconds=round(time.time() - start, 2), validation_errors=len(report.errors),
                          validation_warnings=len(report.warnings))
        return result


def size_mb(folder: Path) -> float:
    return round(sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) / 1e6, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--executors", nargs="+", default=["serial", "ray:4", "ray:8"])
    parser.add_argument("--per-dataset", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    results = {"folder": str(args.folder), "size_mb": size_mb(args.folder), "cpu_count": os.cpu_count(),
               "whole": {}, "datasets": {}}
    for executor in args.executors:
        results["whole"][executor] = run(args.folder, executor, validate=(executor == args.executors[0]))
        print(executor, results["whole"][executor], file=sys.stderr)
    if args.per_dataset:
        for sub in sorted(p for p in args.folder.iterdir() if p.is_dir()):
            results["datasets"][sub.name] = {"size_mb": size_mb(sub), **run(sub, "serial", validate=True)}
            print(sub.name, results["datasets"][sub.name], file=sys.stderr)
    text = json.dumps(results, indent=2)
    if args.out:
        args.out.write_text(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    main()
