# The DataGEMS extension

The `dg:` terms in a laminate profile come from the **DataGEMS Croissant extension**, an RDFS/OWL vocabulary
published at [`https://datagems.eu/ns/`](https://datagems.eu/ns/) (Turtle and HTML). A profile declares it in
`conformsTo`, next to Croissant 1.1.

The extension only **adds** to Croissant: it introduces new classes and properties and changes the meaning of
no Croissant or schema.org term. A Croissant reader that doesn't know it simply skips the `dg:` properties.

## Vocabulary versions

| Version | Status |
|---|---|
| 0.5.0 | Published at `https://datagems.eu/ns/`. It does not yet declare `dg:schemaConsistencyPercentage`, and it marks the six document terms below (`dg:title` … `dg:language`) as deprecated in favour of schema.org terms that don't fit (`sc:subject` doesn't exist; `sc:creator` and `sc:producer` name people, not PDF software) |
| 1.0.0 | In preparation: declares `dg:schemaConsistencyPercentage`, un-deprecates the document terms, CC-BY-4.0, Croissant 1.1. laminate's tests check every emitted term against its draft |

Once 1.0.0 is released, profiles will name it in `conformsTo` (`https://datagems.eu/ns/1.0.0`), so a consumer knows
which release a profile follows. The namespace IRIs stay `https://datagems.eu/ns/…`.

## Terms laminate emits

Every term below is declared, and not deprecated, in vocabulary 1.0.0. laminate's test suite fails if it emits a
term that isn't.

### Classes

| Class | On | |
|---|---|---|
| `dg:ColumnStatistics` | the `statistics` node of a field | [Column statistics](statistics.md) |
| `dg:JsonRecordSet` | record sets of JSON / JSON Lines files | together with `cr:RecordSet` |
| `dg:PdfRecordSet` | record sets of PDF documents | together with `cr:RecordSet` |
| `dg:TextFileRecordSet` | record sets of text files | together with `cr:RecordSet` |
| `dg:DatabaseConnection` | database distributions | together with `cr:FileObject` |

### Properties

| Group | Properties |
|---|---|
| Dataset | `dg:doi`, `dg:fieldOfScience`, `dg:country` |
| Field | `dg:sample`, `dg:statistics` |
| Statistics | `dg:rowCount`, `dg:missingCount`, `dg:missingPercentage`, `dg:uniqueCount`, `dg:mean`, `dg:median`, `dg:standardDeviation`, `dg:variance`, `dg:min`, `dg:max`, `dg:range`, `dg:percentile05`, `dg:percentile95`, `dg:histogram`, `dg:generatedAt`, `dg:jsonTypes`, `dg:topValues` |
| JSON record set | `dg:recordPath`, `dg:jsonShape`, `dg:recordCount`, `dg:maxDepth`, `dg:schemaConsistencyPercentage` |
| PDF record set | `dg:title`, `dg:author`, `dg:subject`, `dg:creator`, `dg:producer`, `dg:creationDate`, `dg:modificationDate`, `dg:pagesCount` |
| Text record set | `dg:language`, `dg:numLines`, `dg:numWords`, `dg:numCharacters`, `dg:numParagraphs`, `dg:avgSentenceLength`, `dg:fleschKincaidGrade` |

Most are written without prefix (`"rowCount"`) and mapped to `dg:` by the embedded context. The document
properties `dg:title`, `dg:author`, `dg:subject`, `dg:creator`, `dg:producer` and `dg:language` are written
**with** the prefix, because their short names are schema.org terms with a different meaning (`author` of the
dataset, for example).

## Terms laminate does not emit

The vocabulary also declares terms used by the DataGEMS platform that laminate has no data for:
`dg:semanticType`, `dg:summary`, `dg:keywords` (LLM enrichments), `dg:DataQuality`, `dg:DataQualityError` and
their properties (LLM-based error detection), and `dg:access`, `dg:status`, `dg:uploadedBy` (platform
bookkeeping). See [Relation to the DataGEMS profiler](dataset-profiler.md).

## Reading the extension

In plain JSON, read the properties by their short names. With a JSON-LD processor, expand the profile and the
terms become full IRIs such as `https://datagems.eu/ns/rowCount`:

```python
from pyld import jsonld   # pip install PyLD
expanded = jsonld.expand(profile)
```
