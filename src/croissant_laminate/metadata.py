"""Dataset-level metadata: what describes the dataset as a whole.

All fields are optional. They come from a YAML file, command-line flags (which
win), or defaults: the name defaults to the folder's (or database's) name and
the version to 1.0.0.
"""

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Optional

import yaml

DEFAULT_VERSION = "1.0.0"

_LIST_FIELDS = {"keywords", "in_language", "field_of_science"}


@dataclass
class DatasetMetadata:
    name: Optional[str] = None
    description: Optional[str] = None
    license: Optional[str] = None
    url: Optional[str] = None
    cite_as: Optional[str] = None
    version: Optional[str] = None
    date_published: Optional[str] = None
    headline: Optional[str] = None
    keywords: list = field(default_factory=list)
    in_language: list = field(default_factory=list)
    field_of_science: list = field(default_factory=list)
    country: Optional[str] = None
    doi: Optional[str] = None

    @classmethod
    def field_names(cls) -> list:
        return [f.name for f in fields(cls)]

    @classmethod
    def from_dict(cls, values: dict) -> "DatasetMetadata":
        unknown = set(values) - set(cls.field_names())
        if unknown:
            raise ValueError(
                f"Unknown metadata field(s): {', '.join(sorted(unknown))}. "
                f"Allowed: {', '.join(cls.field_names())}"
            )
        cleaned = {}
        for key, value in values.items():
            if value is None:
                continue
            if key in _LIST_FIELDS:
                cleaned[key] = [value] if isinstance(value, str) else [str(v) for v in value]
            else:
                cleaned[key] = str(value)
        return cls(**cleaned)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "DatasetMetadata":
        with open(path, "r", encoding="utf-8") as handle:
            values = yaml.safe_load(handle) or {}
        if not isinstance(values, dict):
            raise ValueError(f"{path}: expected a mapping of metadata fields")
        return cls.from_dict(values)

    def merged(self, overrides: "DatasetMetadata") -> "DatasetMetadata":
        """These values, with every value set in ``overrides`` taking precedence."""
        result = {}
        for name in self.field_names():
            value = getattr(overrides, name)
            result[name] = value if value not in (None, []) else getattr(self, name)
        return DatasetMetadata(**result)

    def to_jsonld(self, default_name: str) -> dict:
        values = {
            "name": self.name or default_name,
            "description": self.description,
            "version": self.version or DEFAULT_VERSION,
            "license": self.license,
            "url": self.url,
            "citeAs": self.cite_as,
            "datePublished": self.date_published,
            "headline": self.headline,
            "keywords": self.keywords,
            "inLanguage": self.in_language,
            "fieldOfScience": self.field_of_science,
            "country": self.country,
            "doi": self.doi,
        }
        return {k: v for k, v in values.items() if v not in (None, "", [])}
