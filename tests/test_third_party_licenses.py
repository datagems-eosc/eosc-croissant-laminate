"""The licence gate of scripts/third_party_licenses.py."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "third_party_licenses.py"


@pytest.fixture(scope="module")
def tpl():
    spec = importlib.util.spec_from_file_location("third_party_licenses", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("expression", [
    "MIT", "BSD-3-Clause AND ISC", "Apache-2.0 OR BSD-2-Clause", "MPL-2.0", "LGPL-3.0-or-later",
    "GPL-3.0-or-later WITH GCC-exception-3.1", "BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0",
])
def test_allowed(tpl, expression):
    assert tpl.allowed(expression)


@pytest.mark.parametrize("expression", ["", "GPL-3.0-only", "AGPL-3.0-or-later", "MIT AND GPL-2.0-only",
                                        "SSPL-1.0", "Proprietary"])
def test_not_allowed(tpl, expression):
    assert not tpl.allowed(expression)


def test_bundled_library_names(tpl):
    assert tpl.bundled_licence("libkrb5support")[0] == "MIT"
    assert tpl.bundled_licence("libwebpdemux")[0] == "BSD-3-Clause"
    assert tpl.bundled_licence("libunknown") == ("", "")


def test_every_dependency_is_covered(tpl):
    """Every installed runtime dependency resolves to an allowed licence."""
    try:
        rows, problems = tpl.collect()
    except SystemExit as missing:   # an extra isn't installed (e.g. the CI job without Ray)
        pytest.skip(str(missing))
    assert rows and not problems
