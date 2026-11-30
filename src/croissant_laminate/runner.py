"""Where tasks run: in this process (the default), or with Ray.

Ray is optional (``pip install 'croissant-laminate[ray]'``). When it runs, even
locally, its processes listen on the machine's network interfaces, so use it on
a trusted network. laminate disables Ray's usage reporting.

``RayRunner()`` starts a local Ray instance using the machine's cores;
``RayRunner(address=...)`` joins an existing cluster (``ray://head:10001`` for
the Ray client, ``auto`` or ``head:6379`` from a cluster node). On a cluster,
the dataset folder must be readable at the same path on every worker, e.g. on
shared storage.
"""

import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

CONNECT_ATTEMPTS = 3


class RayUnavailable(RuntimeError):
    pass


@dataclass
class Outcome:
    ok: bool
    value: Any = None
    error: Optional[str] = None


class SerialRunner:
    """Runs every task in the calling process, one after the other."""

    name = "serial"

    def map(self, fn: Callable, arg_tuples: list) -> list:
        outcomes = []
        for args in arg_tuples:
            try:
                outcomes.append(Outcome(ok=True, value=fn(*args)))
            except Exception as e:  # noqa: BLE001 - reported per task
                outcomes.append(Outcome(ok=False, error=f"{type(e).__name__}: {e}"))
        return outcomes

    def close(self):
        pass


class RayRunner:
    """Runs each task as a Ray task, in parallel."""

    name = "ray"

    def __init__(self, address: Optional[str] = None, num_cpus: Optional[int] = None):
        # Started under `uv run`, Ray would launch its workers with `uv run`
        # as well, which can resolve to a different environment without ray
        # in it. Workers must use this interpreter.
        os.environ.setdefault("RAY_ENABLE_UV_RUN_RUNTIME_ENV", "0")
        # No usage statistics are sent to the Ray project.
        os.environ.setdefault("RAY_USAGE_STATS_ENABLED", "0")
        try:
            import ray
        except ImportError:
            raise RayUnavailable(
                "The ray executor needs Ray: pip install 'croissant-laminate[ray]', or use --executor serial"
            ) from None

        self._ray = ray
        self._started_here = False
        self._remotes: dict = {}
        if not ray.is_initialized():
            kwargs: dict = {"ignore_reinit_error": True, "logging_level": logging.WARNING}
            if address:
                kwargs["address"] = address
            else:
                kwargs.update(num_cpus=num_cpus, include_dashboard=False)
            # The head's Ray client server can time out while starting a
            # session (seen on a cold head); a new attempt then succeeds.
            for attempt in range(1, CONNECT_ATTEMPTS + 1):
                try:
                    ray.init(**kwargs)
                    break
                except ConnectionError as e:
                    if attempt == CONNECT_ATTEMPTS:
                        raise
                    logger.warning("Ray connection attempt %d failed (%s), retrying", attempt, e)
                    time.sleep(2 * attempt)
            self._started_here = True

    def map(self, fn: Callable, arg_tuples: list) -> list:
        remote = self._remotes.get(fn)
        if remote is None:
            remote = self._remotes[fn] = self._ray.remote(fn)
        refs = [remote.remote(*args) for args in arg_tuples]
        outcomes = []
        for ref in refs:
            try:
                outcomes.append(Outcome(ok=True, value=self._ray.get(ref)))
            except Exception as e:  # noqa: BLE001 - a worker crash fails only its task
                outcomes.append(Outcome(ok=False, error=f"{type(e).__name__}: {e}"))
        return outcomes

    def close(self):
        if self._started_here and self._ray.is_initialized():
            self._ray.shutdown()


def make_runner(kind: str = "serial", address: Optional[str] = None, num_cpus: Optional[int] = None):
    if kind == "serial":
        return SerialRunner()
    if kind == "ray":
        return RayRunner(address=address, num_cpus=num_cpus)
    raise ValueError(f"Unknown executor {kind!r}: use 'ray' or 'serial'")
