"""The ``laminate`` command."""

import argparse
import json
import logging
import sys
from pathlib import Path

from croissant_laminate import __version__

logger = logging.getLogger("croissant_laminate")


def _add_metadata_flags(parser: argparse.ArgumentParser):
    group = parser.add_argument_group("dataset metadata (overrides --meta)")
    group.add_argument("--name")
    group.add_argument("--description")
    group.add_argument("--license", help="e.g. an SPDX id or licence URL")
    group.add_argument("--url", help="landing page of the dataset")
    group.add_argument("--cite-as", dest="cite_as")
    group.add_argument("--dataset-version", dest="version", help="MAJOR.MINOR.PATCH (default 1.0.0)")
    group.add_argument("--date-published", dest="date_published")
    group.add_argument("--headline")
    group.add_argument("--keyword", dest="keywords", action="append", default=[])
    group.add_argument("--language", dest="in_language", action="append", default=[],
                       help="language of the data, e.g. en (repeatable)")
    group.add_argument("--field-of-science", dest="field_of_science", action="append", default=[])
    group.add_argument("--country")
    group.add_argument("--doi")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="laminate",
        description="Profile dataset folders and PostgreSQL databases into Croissant 1.1 metadata "
                    "with the DataGEMS profile extension.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    bake = sub.add_parser("bake", help="profile a folder and/or databases")
    bake.add_argument("folder", nargs="?", help="dataset folder (any depth)")
    bake.add_argument("--db", dest="databases", action="append", default=[], metavar="URI",
                      help="postgresql://user@host:5432/name or timescaledb://... (repeatable). "
                           "Give the password with PGPASSWORD, ~/.pgpass or --db-password-file")
    bake.add_argument("--db-password-file", type=Path, help="file holding the database password")
    bake.add_argument("--statement-timeout", type=float, default=30.0, metavar="SECONDS",
                      help="per-query timeout on the database (default 30)")
    bake.add_argument("-o", "--output", type=Path, help="output file (default: standard output)")
    bake.add_argument("--meta", type=Path, help="YAML file with dataset metadata")
    privacy = bake.add_argument_group("values copied from the data")
    privacy.add_argument("--no-examples", dest="examples", action="store_false",
                         help="leave out the example rows of every table and JSON file")
    privacy.add_argument("--no-samples", dest="samples", action="store_false",
                         help="leave out sample values, min/max/range, median, percentiles, histograms, most "
                              "frequent values and PDF author/title metadata; small columns also lose their mean")
    _add_metadata_flags(bake)
    run = bake.add_argument_group("execution")
    run.add_argument("--executor", choices=["serial", "ray"], default="serial",
                     help="serial (default): in this process; ray: parallel Ray tasks (needs the 'ray' extra)")
    run.add_argument("--ray-address", help="join a Ray cluster instead of starting a local one "
                                           "(e.g. ray://head:10001 or auto)")
    run.add_argument("--num-cpus", type=int, help="CPUs for a local Ray instance (default: all)")
    bake.add_argument("--validate", choices=["auto", "always", "never"], default="auto",
                      help="check the output with mlcroissant (auto: when installed)")
    bake.add_argument("--indent", type=int, default=2)
    bake.add_argument("-v", "--verbose", action="store_true")

    validate = sub.add_parser("validate", help="validate a Croissant file with mlcroissant")
    validate.add_argument("file", type=Path)

    serve = sub.add_parser("serve", help="run the HTTP API (needs the 'api' extra)")
    serve.add_argument("--host", default="127.0.0.1",
                       help="interface to bind (default 127.0.0.1; the API has no authentication)")
    serve.add_argument("--port", type=int, default=8000)
    return parser


def _metadata(args):
    from croissant_laminate.metadata import DatasetMetadata

    base = DatasetMetadata.from_yaml(args.meta) if args.meta else DatasetMetadata()
    flags = {name: getattr(args, name) for name in DatasetMetadata.field_names()}
    return base.merged(DatasetMetadata.from_dict(flags))


def _print_report(report) -> None:
    for message in report.errors:
        print(f"  error: {message}", file=sys.stderr)
    for message in report.warnings:
        print(f"  warning: {message}", file=sys.stderr)


_KIND_ORDER = {"failed": 0, "partial": 1, "skipped": 2, "info": 3}
_KIND_LABELS = {"failed": "not profiled", "partial": "profiled in part", "skipped": "rows left out", "info": "note"}


def _cmd_bake(args) -> int:
    from croissant_laminate.bake import bake
    from croissant_laminate.handlers.postgres import DatabaseError, DatabaseSource
    from croissant_laminate.runner import RayUnavailable, make_runner
    from croissant_laminate import validate as validation

    if not args.folder and not args.databases:
        print("laminate bake: give a folder, --db URI, or both", file=sys.stderr)
        return 2
    if args.validate == "always" and not validation.is_available():
        print("laminate bake: --validate always needs mlcroissant "
              "(pip install 'croissant-laminate[validate]')", file=sys.stderr)
        return 2
    try:
        metadata = _metadata(args)
        password = args.db_password_file.read_text().strip() if args.db_password_file else None
        databases = [DatabaseSource(uri, password=password) for uri in args.databases]
    except (ValueError, OSError, DatabaseError) as e:
        print(f"laminate bake: {e}", file=sys.stderr)
        return 2

    if args.ray_address and args.executor == "serial":
        args.executor = "ray"
    try:
        runner = make_runner(args.executor, address=args.ray_address, num_cpus=args.num_cpus)
    except RayUnavailable as e:
        print(f"laminate bake: {e}", file=sys.stderr)
        return 2
    try:
        result = bake(args.folder, databases, metadata, runner=runner,
                      statement_timeout_ms=int(args.statement_timeout * 1000),
                      include_examples=args.examples, include_samples=args.samples)
    except (NotADirectoryError, DatabaseError) as e:
        print(f"laminate bake: {e}", file=sys.stderr)
        return 2
    finally:
        runner.close()

    text = json.dumps(result.profile, indent=args.indent or None, ensure_ascii=False, default=str)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    else:
        sys.stdout.write(text + "\n")

    print(f"laminate: {result.files_listed} files listed, {result.files_profiled} profiled, "
          f"{result.tables_profiled} tables profiled", file=sys.stderr)
    for p in sorted(result.problems, key=lambda p: _KIND_ORDER.get(p["kind"], 9)):
        print(f"  {_KIND_LABELS.get(p['kind'], p['kind'])}: {p['item']}: {p['message']}", file=sys.stderr)

    if args.validate == "never" or not validation.is_available():
        return 0
    report = validation.validate_profile(result.profile)
    print(f"laminate: Croissant validation: {len(report.errors)} errors, {len(report.warnings)} warnings",
          file=sys.stderr)
    _print_report(report)
    return 0 if report.ok else 1


def _cmd_validate(args) -> int:
    from croissant_laminate import validate as validation

    try:
        profile = json.loads(args.file.read_text(encoding="utf-8"))
        report = validation.validate_profile(profile)
    except validation.ValidatorUnavailable as e:
        print(f"laminate validate: {e}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as e:
        print(f"laminate validate: {e}", file=sys.stderr)
        return 2
    print(f"{args.file}: {len(report.errors)} errors, {len(report.warnings)} warnings")
    _print_report(report)
    return 0 if report.ok else 1


def _cmd_serve(args) -> int:
    try:
        import uvicorn
        from croissant_laminate.api import create_app
    except ImportError:
        print("laminate serve: needs the 'api' extra (pip install 'croissant-laminate[api]')", file=sys.stderr)
        return 2
    uvicorn.run(create_app(), host=args.host, port=args.port)
    return 0


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if getattr(args, "verbose", False) else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    handlers = {"bake": _cmd_bake, "validate": _cmd_validate, "serve": _cmd_serve}
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
