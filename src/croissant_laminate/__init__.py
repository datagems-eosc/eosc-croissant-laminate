"""croissant-laminate: dataset folders and PostgreSQL databases to Croissant 1.1.

The output is Croissant 1.1 JSON-LD layered with the DataGEMS profile extension
(https://datagems.eu/ns/): column statistics, document and JSON profiles, and
relational database distributions.
"""

__version__ = "0.3.0"

from croissant_laminate.bake import bake  # noqa: E402
from croissant_laminate.metadata import DatasetMetadata  # noqa: E402

__all__ = ["bake", "DatasetMetadata", "__version__"]
