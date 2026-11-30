# Python API

```python
from croissant_laminate import DatasetMetadata, bake
from croissant_laminate.handlers.postgres import DatabaseSource
from croissant_laminate.runner import RayRunner

runner = RayRunner()            # needs the 'ray' extra; RayRunner(address="ray://head:10001") for a cluster
try:
    result = bake(
        "my-dataset",
        databases=[DatabaseSource("postgresql://reader@db/weather")],
        metadata=DatasetMetadata(license="CC-BY-4.0", keywords=["weather"]),
        runner=runner,
        include_examples=True,      # False: no example rows
        include_samples=True,       # False: no samples or value statistics
    )
finally:
    runner.close()

result.profile       # the JSON-LD document, a dict
result.problems      # [{"item": ..., "kind": "failed" | "partial" | "skipped" | "info", "message": ...}]
```

Without a `runner`, `bake` runs everything in the calling process.

To check a profile:

```python
from croissant_laminate.validate import validate_profile

report = validate_profile(result.profile)   # needs the 'validate' extra
report.ok, report.errors, report.warnings
```

## Reference

::: croissant_laminate.bake.bake

::: croissant_laminate.bake.BakeResult

::: croissant_laminate.metadata.DatasetMetadata

::: croissant_laminate.handlers.postgres.DatabaseSource

::: croissant_laminate.runner.SerialRunner

::: croissant_laminate.runner.RayRunner

::: croissant_laminate.validate.validate_profile
