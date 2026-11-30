"""Character encoding resolution for text-based files."""

import codecs
from pathlib import Path
from typing import Union

# Bytes read per iteration while checking a file's encoding.
_ENCODING_PROBE_CHUNK = 1 << 20  # 1 MiB

# Plain UTF-8, except that a leading byte-order mark is stripped instead of
# being decoded as junk welded onto the first column name.
PREFERRED_ENCODING = "utf-8-sig"

# Tried in order for files that are not valid UTF-8. cp1252 first: most such
# files are Windows/Excel exports, and it yields the intended punctuation where
# Latin-1 yields control characters. Latin-1 maps every byte, so it never fails.
FALLBACK_ENCODINGS = ("cp1252", "ISO-8859-1")


def resolve_encoding(file_path: Union[str, Path]) -> str:
    """Return the first candidate encoding that decodes the whole file.

    The file is decoded in full, incrementally, rather than sampled: a file
    that is ASCII for its first megabytes and Latin-1 afterwards would
    otherwise be reported as UTF-8 and fail half-way through profiling.
    """
    for encoding in (PREFERRED_ENCODING, *FALLBACK_ENCODINGS):
        decoder = codecs.getincrementaldecoder(encoding)()
        try:
            with open(file_path, "rb") as handle:
                while chunk := handle.read(_ENCODING_PROBE_CHUNK):
                    decoder.decode(chunk)
                decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            continue
        except OSError:
            break
        return encoding
    return FALLBACK_ENCODINGS[-1]
