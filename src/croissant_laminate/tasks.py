"""Units of work, run locally or as Ray tasks.

Module-level functions with plain arguments and results, so Ray can ship them
to workers. A handler failure is caught here and reported: the file stays
listed in the profile, without a record set.
"""

import logging
from pathlib import Path

from croissant_laminate.handlers import FAILED, handler_for, problem
from croissant_laminate.scan import ScannedFile, file_distribution, sha256_of

logger = logging.getLogger(__name__)


def profile_files_task(root: str, items: list) -> list:
    """Hash, list and (where a handler exists) profile a batch of files.

    ``items`` are ``(rel, size, fileset)`` tuples. Returns one dict per file.
    """
    results = []
    for rel, size, fileset in items:
        scanned = ScannedFile(rel=rel, size=size, fileset=fileset)
        path = Path(root) / rel
        result = {"rel": rel, "distribution": None, "distributions": [], "record_sets": [], "problems": []}
        try:
            digest = sha256_of(path)
        except OSError as e:
            result["problems"].append(problem(rel, FAILED, f"cannot read file: {e}"))
            results.append(result)
            continue
        distribution = file_distribution(scanned, digest)
        result["distribution"] = distribution
        handler = handler_for(rel)
        if handler is not None:
            try:
                out = handler(path, rel, distribution["@id"], digest)
                result["record_sets"] = out.record_sets
                result["distributions"] = out.distributions
                result["problems"] = out.problems
                if out.encoding_format:
                    distribution["encodingFormat"] = out.encoding_format
            except Exception as e:  # noqa: BLE001 - one bad file must not fail the dataset
                logger.warning("Could not profile %s, listing it only: %s", rel, e)
                result["problems"].append(problem(rel, FAILED, f"{type(e).__name__}: {e}"))
        results.append(result)
    return results


def profile_table_task(connection_string: str, database: str, table: dict, statement_timeout_ms: int) -> dict:
    from croissant_laminate.handlers.postgres import profile_table

    item = f"{database}.{table['name']}"
    try:
        return {"record_set": profile_table(connection_string, database, table, statement_timeout_ms),
                "problems": []}
    except Exception as e:  # noqa: BLE001 - one bad table must not fail the dataset
        logger.warning("Could not profile table %s: %s", item, e)
        return {"record_set": None, "problems": [problem(item, FAILED, f"{type(e).__name__}: {e}")]}
