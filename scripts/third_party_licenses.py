"""Write or check THIRD_PARTY_LICENSES.md: the licences of everything laminate ships.

It walks the runtime dependencies of croissant-laminate with all extras (the
full Docker image) in the current environment, and lists each package's
licence, the native libraries its wheel bundles, and the licence texts the
package ships.

    uv sync --extra api --extra validate --extra ray --group dev
    uv run python scripts/third_party_licenses.py           # write the file
    uv run python scripts/third_party_licenses.py --check   # CI: fail if stale or not allowed

Run it on CPython 3.12, Linux x86_64 (the image's platform): dependencies and
bundled libraries differ by platform and Python version.
"""

import argparse
import importlib.metadata as md
import platform
import re
import sys
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = "croissant-laminate"
EXTRAS = ("api", "ray", "validate")
OUTPUT = Path(__file__).resolve().parent.parent / "THIRD_PARTY_LICENSES.md"
PLATFORM = "CPython 3.12, Linux x86_64"

# Packages whose metadata declares no licence or a vague one. Each was checked
# against the package's own licence file or upstream repository.
OVERRIDES = {
    "mlcroissant": ("Apache-2.0", "No licence in its package metadata. Developed in "
                    "https://github.com/mlcommons/croissant, licensed Apache-2.0 "
                    "(https://github.com/mlcommons/croissant/blob/main/LICENSE.md)."),
    "psycopg2-binary": ("LGPL-3.0-or-later", "With an exception allowing linking with OpenSSL; see its LICENSE."),
    "jsonpath-rw": ("Apache-2.0", "No licence text in the package; https://github.com/kennknowles/python-jsonpath-rw."),
    "ply": ("BSD-3-Clause", "Licence text in the source headers; https://github.com/dabeaz/ply."),
}

# Source links for packages whose metadata has none.
HOMES = {"mlcroissant": "https://github.com/mlcommons/croissant"}

# Classifier or free-text licence names -> SPDX identifiers.
NAMES = {
    "Apache Software License": "Apache-2.0",
    "Apache 2.0": "Apache-2.0",
    "Apache License 2.0": "Apache-2.0",
    "MIT License": "MIT",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "Python Software Foundation License": "PSF-2.0",
    "ISC License (ISCL)": "ISC",
    "3-Clause BSD License": "BSD-3-Clause",
    "BSD License": "BSD-3-Clause",
}

# Native libraries that wheels bundle (in <package>.libs/), by name prefix:
# (upstream licence, upstream source for the text when the wheel lacks it).
BUNDLED = {
    # psycopg2-binary: its wheel ships only psycopg2's own licence text.
    "libcom_err": ("MIT", "https://github.com/tytso/e2fsprogs"),
    "libcrypt": ("LGPL-2.1-or-later", "https://github.com/besser82/libxcrypt"),
    "libcrypto": ("Apache-2.0", "https://github.com/openssl/openssl"),
    "libssl": ("Apache-2.0", "https://github.com/openssl/openssl"),
    "libgssapi_krb5": ("MIT", "https://github.com/krb5/krb5"),
    "libk5crypto": ("MIT", "https://github.com/krb5/krb5"),
    "libkrb5support": ("MIT", "https://github.com/krb5/krb5"),
    "libkrb5": ("MIT", "https://github.com/krb5/krb5"),
    "libkeyutils": ("LGPL-2.1-or-later", "https://git.kernel.org/pub/scm/linux/kernel/git/dhowells/keyutils.git"),
    "liblber": ("OLDAP-2.8", "https://git.openldap.org/openldap/openldap"),
    "libldap": ("OLDAP-2.8", "https://git.openldap.org/openldap/openldap"),
    "libpcre": ("BSD-3-Clause", "https://www.pcre.org/"),
    "libpq": ("PostgreSQL", "https://www.postgresql.org/about/licence/"),
    "libsasl2": ("BSD-Attribution-HPND-disclaimer", "https://github.com/cyrusimap/cyrus-sasl"),
    "libselinux": ("libselinux-1.0", "https://github.com/SELinuxProject/selinux"),
    # pikepdf: its wheel ships only pikepdf's own licence text.
    "libjpeg": ("IJG AND BSD-3-Clause AND Zlib", "https://github.com/libjpeg-turbo/libjpeg-turbo"),
    "libqpdf": ("Apache-2.0", "https://github.com/qpdf/qpdf"),
    # ijson, numpy and scipy: their licence files include these texts.
    "libyajl": ("ISC", ""),
    "libscipy_openblas": ("BSD-3-Clause", ""),
    "libgfortran": ("GPL-3.0-or-later WITH GCC-exception-3.1", ""),
    "libquadmath": ("LGPL-2.1-or-later", ""),
    # pillow: its licence file includes these texts.
    "libXau": ("MIT", ""),
    "libavif": ("BSD-2-Clause", ""),
    "libbrotlicommon": ("MIT", ""),
    "libbrotlidec": ("MIT", ""),
    "libfreetype": ("FTL", ""),
    "libharfbuzz": ("MIT", ""),
    "liblcms2": ("MIT", ""),
    "liblzma": ("0BSD", ""),
    "libopenjp2": ("BSD-2-Clause", ""),
    "libpng16": ("libpng-2.0", ""),
    "libsharpyuv": ("BSD-3-Clause", ""),
    "libtiff": ("libtiff", ""),
    "libwebpdemux": ("BSD-3-Clause", ""),
    "libwebpmux": ("BSD-3-Clause", ""),
    "libwebp": ("BSD-3-Clause", ""),
    "libxcb": ("MIT", ""),
    "libzstd": ("BSD-3-Clause", ""),
}

PERMISSIVE = {
    "MIT", "MIT-CMU", "BSD-2-Clause", "BSD-3-Clause", "0BSD", "ISC", "Apache-2.0", "PSF-2.0", "Zlib",
    "CC0-1.0", "PostgreSQL", "OLDAP-2.8", "IJG", "FTL", "libpng-2.0", "libtiff", "libselinux-1.0",
    "BSD-Attribution-HPND-disclaimer", "Unlicense",
}
WEAK_COPYLEFT = {"MPL-2.0", "LGPL-2.1-or-later", "LGPL-3.0-or-later"}
# GPL with the GCC runtime exception: the runtime library may be shipped with any program.
EXCEPTIONS = {"GPL-3.0-or-later WITH GCC-exception-3.1"}

LICENCE_FILE = re.compile(r"(LICEN[CS]E|COPYING|NOTICE)", re.I)


def closure():
    """The runtime dependencies of ROOT with EXTRAS, as installed here."""
    seen, todo = {}, [(ROOT, set(EXTRAS))]
    while todo:
        name, extras = todo.pop()
        key = canonicalize_name(name)
        if key in seen and extras <= seen[key]:
            continue
        seen[key] = seen.get(key, set()) | extras
        for raw in md.requires(name) or []:
            req = Requirement(raw)
            if req.marker and not any(req.marker.evaluate({"extra": e}) for e in (seen[key] or {""})):
                continue
            try:
                md.distribution(req.name)
            except md.PackageNotFoundError:
                sys.exit(f"{req.name} (needed by {name}) is not installed: "
                         "uv sync --extra api --extra validate --extra ray --group dev")
            todo.append((req.name, set(req.extras)))
    seen.pop(canonicalize_name(ROOT))
    return sorted(seen)


def declared_licence(dist):
    meta = dist.metadata
    if meta.get("License-Expression"):
        return meta["License-Expression"]
    classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    named = [NAMES.get(c, c) for c in classifiers if c != "OSI Approved"]
    if named:
        return " AND ".join(dict.fromkeys(named))
    text = (meta.get("License") or "").strip().splitlines()
    return NAMES.get(text[0], text[0]) if len(text) == 1 else ""


def licence_ids(expression):
    """The licence identifiers of an SPDX expression, keeping GCC-style WITH exceptions whole."""
    if expression in EXCEPTIONS:
        return [expression]
    return [t for t in re.split(r"\s+(?:AND|OR)\s+|[()]", expression) if t.strip()]


def allowed(expression):
    ids = licence_ids(expression)
    return bool(ids) and all(i in PERMISSIVE or i in WEAK_COPYLEFT or i in EXCEPTIONS for i in ids)


def licence_texts(dist):
    texts = []
    for f in dist.files or []:
        path = str(f)
        if ".dist-info/" in path and LICENCE_FILE.search(path.rsplit("/", 1)[-1]):
            text = Path(f.locate()).read_text(encoding="utf-8", errors="replace")
            texts.append((path.split(".dist-info/", 1)[1], text))
    return sorted(texts)


def bundled_libraries(dist):
    libs = set()
    for f in dist.files or []:
        m = re.match(r"[^/]+\.libs/(lib[A-Za-z0-9_+]+?)(?:-[0-9a-f]{8})+\.so", str(f))
        if m:
            libs.add(m.group(1))
    return sorted(libs)


def bundled_licence(lib):
    for prefix in sorted(BUNDLED, key=len, reverse=True):
        if lib.startswith(prefix):
            return BUNDLED[prefix]
    return ("", "")


def collect():
    rows, problems = [], []
    for key in closure():
        dist = md.distribution(key)
        name, version = dist.metadata["Name"], dist.version
        licence, note = OVERRIDES.get(canonicalize_name(name), (declared_licence(dist), ""))
        if not allowed(licence):
            problems.append(f"{name} {version}: licence {licence or 'unknown'!r} is not on the allowed list")
        libs = []
        for lib in bundled_libraries(dist):
            lib_licence, upstream = bundled_licence(lib)
            if not allowed(lib_licence):
                problems.append(f"{name} bundles {lib}: licence {lib_licence or 'unknown'!r} is not on the allowed list")
            libs.append((lib, lib_licence, upstream))
        texts = licence_texts(dist)
        urls = [u.split(",", 1)[1].strip() for u in dist.metadata.get_all("Project-URL") or [] if "," in u]
        preferred = [u.split(",", 1)[1].strip() for u in dist.metadata.get_all("Project-URL") or []
                     if u.lower().startswith(("source", "repository", "homepage", "home", "code", "github"))]
        home = HOMES.get(canonicalize_name(name)) or dist.metadata.get("Home-page") or next(iter(preferred + urls), "")
        rows.append({"name": name, "version": version, "licence": licence, "note": note,
                     "libs": libs, "texts": texts, "home": home})
    return rows, problems


def render(rows):
    out = [
        "# Third-party licences",
        "",
        "laminate itself is MIT-licensed (see `LICENSE`). This file lists the third-party packages it depends on,",
        "with all extras installed (`api`, `ray`, `validate`), which is what the full Docker image contains. A plain",
        "`pip install croissant-laminate`, or the slim image, contains a subset. The Docker image's base (Debian and",
        "CPython, from `python:3.12-slim`) carries its own licences under `/usr/share/doc/` in the image.",
        "",
        f"Generated by `scripts/third_party_licenses.py` for {PLATFORM}. Do not edit by hand.",
        "",
        "No package is under a strong copyleft licence (GPL or AGPL). Weak-copyleft packages (LGPL, MPL-2.0) are",
        "used unmodified, as separate libraries; their source is available from the links below.",
        "",
        "## Packages",
        "",
        "| Package | Version | Licence | Source |",
        "|---|---|---|---|",
    ]
    for r in rows:
        out.append(f"| {r['name']} | {r['version']} | {r['licence']} | {r['home']} |")
    notes = [r for r in rows if r["note"]]
    if notes:
        out += ["", "Notes:", ""] + [f"- **{r['name']}**: {r['note']}" for r in notes]
    out += [
        "",
        "## Native libraries bundled in wheels",
        "",
        "Some wheels include compiled libraries, under the libraries' upstream licences. The licence files of ijson,",
        "numpy, scipy and pillow (below) include the texts for what they bundle. The psycopg2-binary and pikepdf",
        "wheels ship only their own licence: the texts of their bundled libraries are at the upstream links.",
        "`libgfortran` is GPL-3.0 with the GCC Runtime Library Exception, which allows shipping it with any program.",
        "",
        "| Package | Library | Licence | Upstream |",
        "|---|---|---|---|",
    ]
    for r in rows:
        for lib, licence, upstream in r["libs"]:
            out.append(f"| {r['name']} | {lib} | {licence} | {upstream or 'text in the package licence file'} |")
    out += ["", "## Licence texts", "", "As shipped in each package's metadata directory.", ""]
    for r in rows:
        out.append(f"### {r['name']} {r['version']}")
        out.append("")
        if not r["texts"]:
            out += [f"No licence file is shipped in the package. Licence: {r['licence']}. {r['note']}".rstrip(), ""]
        for path, text in r["texts"]:
            fence = "````" if "```" in text else "```"
            out += [f"`{path}`", "", fence + "text", text.rstrip("\n"), fence, ""]
    return "\n".join(out).rstrip("\n") + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if the file is out of date or a licence is not allowed")
    args = parser.parse_args()
    here = f"{platform.python_implementation()} {platform.python_version()}, {platform.system()} {platform.machine()}"
    if not (here.startswith("CPython 3.12.") and here.endswith("Linux x86_64")):
        print(f"warning: running on {here}; the file is meant for {PLATFORM}", file=sys.stderr)
    rows, problems = collect()
    text = render(rows)
    for p in problems:
        print(f"not allowed: {p}", file=sys.stderr)
    if args.check:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current != text:
            print(f"{OUTPUT.name} is out of date: run scripts/third_party_licenses.py", file=sys.stderr)
            sys.exit(1)
        sys.exit(1 if problems else 0)
    OUTPUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUTPUT.name}: {len(rows)} packages, {sum(len(r['libs']) for r in rows)} bundled libraries")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
