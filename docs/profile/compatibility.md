# Croissant tool compatibility

Every laminate profile **validates** as Croissant 1.1 with [mlcroissant](https://github.com/mlcommons/croissant)
(the reference implementation): 0 errors. Croissant tools can therefore read the metadata of any profile:
the dataset, its files, record sets, fields and types.

**Loading the records** through the Croissant tools (`mlcroissant.Dataset(...).records(...)`) is a further
step, and it depends on the input. Croissant can describe more than its readers can load. mlcroissant loads a
record set as a whole, so **one field it can't read makes the whole record set unloadable**:

| Record set | Loads with mlcroissant | Why not |
|---|---|---|
| Comma-separated CSV, at any depth | yes | |
| Tab-separated file (`.tsv`, or a `.csv` that uses tabs) | yes | laminate labels it `text/tab-separated-values`, which mlcroissant reads as TSV |
| `;`- or `\|`-separated CSV | no | Croissant has no property to declare another delimiter, so readers assume `,` |
| A CSV that isn't UTF-8 (e.g. Windows-1252) | no | Croissant declares no encoding and readers assume UTF-8. laminate profiles the file and reports its encoding |
| Excel sheet | no | Croissant tools have no Excel reader |
| JSON file whose fields all have scalar paths (`$.regions[*].code`, `$.regions[*].centre.lat`) | yes | |
| JSON Lines file whose fields are all top-level keys with scalar values | yes | |
| JSON or JSON Lines file with any field under an array (`isArray: true`, e.g. `flags[*]`) | no | mlcroissant needs every array of a record set to have the same length, and can't combine column and JSONPath reads of one file |
| JSON Lines file with nested objects (`loc.lat`) | no | Top-level keys are read as columns, nested paths as JSONPaths, and mlcroissant can't combine the two in one file |
| Database table | no | mlcroissant doesn't read from databases |
| PDF, text | n/a | These record sets have no fields |

laminate describes the unloadable cases fully and correctly; only the reader can't follow. Nothing in the
profile is invented to make them load.

## Checked with

| Tool | Version | Result |
|---|---|---|
| mlcroissant | 1.1.1 | 0 errors on folders with every supported type, on PostgreSQL databases, on both together, and on every dataset of the 66-dataset ARC test corpus ([Performance](../performance.md)) |

Run the same check on any profile with `laminate validate FILE`.

## Croissant 1.1 choices

These follow the Croissant 1.1 specification and its reference context:

- `conformsTo` lists both `http://mlcommons.org/croissant/1.1` and the DataGEMS namespace.
- `examples` holds real JSON (`@type: @json`), not a JSON-encoded string.
- Fields under arrays use `isArray`, which replaces the deprecated `repeated`.
- JSON Lines files have the MIME type `application/jsonlines`, which Croissant readers recognise.
- Files are not linked to their folder's `FileSet` with `containedIn`: in Croissant that means the file is
  extracted from an archive. Only Excel sheets and database tables are `containedIn` their workbook or database.
