"""PDF and plain-text documents.

A PDF contributes its document metadata (title, author, dates, page count) as
recorded in the file. The text layer is not read and no OCR is run. A text
file contributes counts, average sentence length, a Flesch-Kincaid grade and
its detected language.
"""

import logging
import re
from collections import Counter
from pathlib import Path

import chardet
import pikepdf
from langdetect import DetectorFactory, detect_langs

from croissant_laminate import ids
from croissant_laminate.handlers import HandlerResult

logger = logging.getLogger(__name__)

# langdetect is randomised; a fixed seed makes the language reproducible.
DetectorFactory.seed = 0

_WORD = re.compile(r"\b\w+\b")


def _non_empty(values: dict) -> dict:
    return {k: v for k, v in values.items() if v not in ("", None)}


def profile_pdf(path: Path, rel: str, file_id: str, file_sha256: str = "") -> HandlerResult:
    with pikepdf.open(path) as pdf:
        info = dict(pdf.docinfo)
        pages = len(pdf.pages)

    def meta(key: str) -> str:
        return str(info.get(key, ""))

    record_set = {
        "@type": ["cr:RecordSet", "dg:PdfRecordSet"],
        "@id": ids.recordset_id(file_id),
        "name": Path(rel).name,
        "source": {"@type": "cr:FileObject", "@id": file_id},
        **_non_empty({
            "dg:title": meta("/Title"),
            "dg:author": meta("/Author"),
            "dg:subject": meta("/Subject"),
            "dg:creator": meta("/Creator"),
            "dg:producer": meta("/Producer"),
            "creationDate": meta("/CreationDate"),
            "modificationDate": meta("/ModDate"),
        }),
        "pagesCount": pages,
    }
    return HandlerResult(record_sets=[record_set])


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    encoding = chardet.detect(raw)["encoding"] or "utf-8"
    return raw.decode(encoding, errors="replace")


def _detect_language(text: str) -> str:
    try:
        return detect_langs(text)[0].lang
    except Exception:  # noqa: BLE001 - no detectable language
        return "n/a"


def _syllables(word: str) -> int:
    return sum(1 for char in word.lower() if char in "aeiouy")


def text_statistics(text: str) -> dict:
    words = _WORD.findall(text.lower())
    word_counts = Counter(words)
    num_words = len(words)
    sentence_lengths = [len(_WORD.findall(s)) for s in re.split(r"[.!?]", text) if s.strip()]
    num_sentences = len(sentence_lengths)
    if num_words > 0 and num_sentences > 0:
        syllables = sum(_syllables(w) * c for w, c in word_counts.items())
        fk_grade = 0.39 * (num_words / num_sentences) + 11.8 * (syllables / num_words) - 15.59
    else:
        fk_grade = 0
    return {
        "language": _detect_language(text),
        "numLines": len(text.splitlines()),
        "numWords": num_words,
        "numCharacters": len(text),
        "avgSentenceLength": sum(sentence_lengths) / num_sentences if num_sentences else 0,
        "numParagraphs": len(text.split("\n\n")),
        "fleschKincaidGrade": fk_grade,
    }


def profile_text(path: Path, rel: str, file_id: str, file_sha256: str = "") -> HandlerResult:
    stats = text_statistics(_read_text(path))
    record_set = {
        "@type": ["cr:RecordSet", "dg:TextFileRecordSet"],
        "@id": ids.recordset_id(file_id),
        "name": Path(rel).stem,
        "source": {"@type": "cr:FileObject", "@id": file_id},
        # dg:language would read as schema.org's (absent) "language" unprefixed.
        "dg:language": stats.pop("language"),
        **stats,
    }
    return HandlerResult(record_sets=[record_set])
