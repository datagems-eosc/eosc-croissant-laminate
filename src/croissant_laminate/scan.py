"""Walking a dataset folder into FileObjects and FileSets.

Every file is listed as a ``cr:FileObject``, whatever its type, at any depth.
Each folder that directly holds files is also described as a ``cr:FileSet``
(``includes: "<folder>/*"``). Paths in the profile are relative to the
dataset root.
Symbolic links are followed only when they resolve inside the root, and
linked folders are never descended into.
"""

import hashlib
import logging
import mimetypes
import os
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Optional

from croissant_laminate import ids
from croissant_laminate.handlers import COMPRESSION_FORMATS, KNOWN_ENCODING_FORMATS, handler_for

logger = logging.getLogger(__name__)

FALLBACK_ENCODING_FORMAT = "application/octet-stream"
_HASH_CHUNK = 1 << 20


def encoding_format(rel: str) -> str:
    suffix = PurePosixPath(rel).suffix.lower()
    if suffix in KNOWN_ENCODING_FORMATS:
        return KNOWN_ENCODING_FORMATS[suffix]
    guessed, compression = mimetypes.guess_type(PurePosixPath(rel).name)
    if compression:
        # data.csv.gz is a gzip stream: a reader must not parse it as CSV.
        return COMPRESSION_FORMATS.get(compression, FALLBACK_ENCODING_FORMAT)
    return guessed or FALLBACK_ENCODING_FORMAT


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass
class ScannedFile:
    rel: str                       # POSIX path relative to the root
    size: int
    fileset: Optional[str] = None  # relative folder, None at the root

    @property
    def profiled(self) -> bool:
        return handler_for(self.rel) is not None


@dataclass
class ScannedFolder:
    rel: str
    files: list = field(default_factory=list)   # relative paths of direct files


@dataclass
class Scan:
    root: Path
    files: list
    folders: list
    skipped: list = field(default_factory=list)


def scan_folder(root: Path) -> Scan:
    root = Path(root).resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Not a folder: {root}")

    files, folders, skipped = [], [], []
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        # Deterministic order; linked folders are not descended into.
        kept = []
        for d in sorted(dirnames):
            if (current_path / d).is_symlink():
                skipped.append(str((current_path / d).relative_to(root)))
            else:
                kept.append(d)
        dirnames[:] = kept

        rel_dir = current_path.relative_to(root).as_posix()
        rel_dir = None if rel_dir == "." else rel_dir
        folder_files = []
        for name in sorted(filenames):
            path = current_path / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                try:
                    path.resolve(strict=True).relative_to(root)
                except (ValueError, OSError):
                    skipped.append(rel)
                    continue
            if not path.is_file():
                skipped.append(rel)
                continue
            files.append(ScannedFile(rel=rel, size=path.stat().st_size, fileset=rel_dir))
            folder_files.append(rel)
        if rel_dir is not None and folder_files:
            folders.append(ScannedFolder(rel=rel_dir, files=folder_files))

    for rel in skipped:
        logger.warning("Not listed (link outside the dataset, or not a regular file): %s", rel)
    return Scan(root=root, files=files, folders=folders, skipped=skipped)


def file_distribution(scanned: ScannedFile, sha256: str) -> dict:
    # No containedIn pointing at the folder's FileSet: in Croissant that means
    # "extracted from an archive", and readers then try to unpack the folder.
    # The relative contentUrl already places the file in its folder.
    return {
        "@type": "cr:FileObject",
        "@id": ids.file_id(scanned.rel),
        "name": PurePosixPath(scanned.rel).name,
        "contentUrl": scanned.rel,
        "contentSize": f"{scanned.size} B",
        "encodingFormat": encoding_format(scanned.rel),
        "sha256": sha256,
    }


def folder_distribution(folder: ScannedFolder, sizes: dict) -> dict:
    """A FileSet; its format is that of its first profiled file, else its first file."""
    sample = next((rel for rel in folder.files if handler_for(rel) is not None), folder.files[0])
    return {
        "@type": "cr:FileSet",
        "@id": ids.fileset_id(folder.rel),
        "name": PurePosixPath(folder.rel).name,
        "contentUrl": folder.rel,
        "contentSize": f"{sum(sizes[rel] for rel in folder.files)} B",
        "encodingFormat": encoding_format(sample),
        "includes": f"{folder.rel}/*",
    }
