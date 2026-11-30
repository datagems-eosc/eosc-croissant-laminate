# FAQ

### How is laminate different from other Croissant generators?

Most generators describe structure: files, columns, types. laminate adds a **standard extension** for what
comes next: per-column statistics and histograms, JSON layout, document properties and databases, with a
published vocabulary ([`https://datagems.eu/ns/`](https://datagems.eu/ns/)). It also handles whole folders at
any depth, databases, and Ray clusters.

### Does laminate need an internet connection or an API key?

No. It makes no network calls while it runs, except to the databases you name and to your own Ray cluster.

### Does it use AI?

No. Every value in a profile is computed from the data. The LLM-based enrichments of the DataGEMS platform
(semantic types, summaries, keywords, data-quality detection) are not part of laminate.

### Are profiles safe to publish?

Only if the data is. Profiles copy example rows, sample values and document metadata from the data. See
[Data handling and privacy](data-handling.md).

### How big a dataset can it handle?

CSV and JSON files are streamed, and the memory kept for exact statistics is bounded per file, so file size is
bounded by time, not memory: a 300-column, 183 MB CSV peaks at about 350 MB. Excel workbooks are read into memory
whole. With the `ray` extra, many files are spread over workers, one task per file. Measured numbers are in
[Performance](performance.md).

### Why are some statistics strings?

`histogram`, `jsonTypes` and `topValues` hold JSON inside a string, so that stores that keep only flat values
can hold them. See [Column statistics](profile/statistics.md#encoded-values).

### Can I profile only some files in a folder?

Point laminate at a folder that holds only those files: a profile always describes one whole folder.

### Can it profile MySQL, SQLite, Parquet, …?

Not at present. The supported inputs are listed in [Attributes by file type](profile/file-types.md); other
files are listed and hashed.

### Where does the name come from?

A croissant is laminated dough: thin layers, folded. A laminate profile is Croissant with a layer of DataGEMS
on top.
