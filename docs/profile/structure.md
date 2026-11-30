# Profile structure

A laminate profile is one JSON-LD document: a schema.org `Dataset` with Croissant's two lists, the
**distribution** (what the dataset is made of) and the **record sets** (what is inside it).

```text
sc:Dataset                      name, licence, citation, … (from your metadata)
├── distribution
│   ├── cr:FileSet              one per folder that directly holds files
│   ├── cr:FileObject           one per file, every file, at any depth
│   ├── cr:FileObject           one per Excel sheet, containedIn its workbook
│   ├── cr:FileObject + dg:DatabaseConnection   one per database
│   └── cr:FileObject           one per table, containedIn its database
└── recordSet
    ├── cr:RecordSet            CSV file, Excel sheet, database table: fields + statistics
    ├── cr:RecordSet + dg:JsonRecordSet      JSON / JSON Lines file
    ├── cr:RecordSet + dg:PdfRecordSet       PDF document
    └── cr:RecordSet + dg:TextFileRecordSet  text file
```

Which properties each of these carries is in [Attributes by file type](file-types.md).

## The dataset node

```json
--8<-- "examples/snippets/dataset.json"
```

| Property | From | |
|---|---|---|
| `@type` | always | `sc:Dataset` |
| `conformsTo` | always | `["http://mlcommons.org/croissant/1.1", "https://datagems.eu/ns/"]`: Croissant 1.1 and the DataGEMS extension |
| `name` | `--name` | Default: the folder's name, else the first database's |
| `version` | `--dataset-version` | Default `1.0.0` (Croissant requires `MAJOR.MINOR.PATCH`) |
| `description`, `license`, `url`, `citeAs`, `datePublished`, `headline`, `keywords`, `inLanguage` | metadata | schema.org / Croissant properties |
| `dg:fieldOfScience`, `dg:country`, `dg:doi` | metadata | DataGEMS extension properties (written without prefix; the context maps them) |

Properties you don't give are left out, not written empty. Croissant recommends `license`, `citeAs` and
`datePublished`; without them validation passes with warnings.

## Identifiers

Every node has an `@id` derived from what it describes, so the same input gives the same ids:

| Node | `@id` |
|---|---|
| File | `file/<path>`, e.g. `file/observations/2026-10.jsonl` |
| Folder | `fileset/<path>` |
| Excel sheet | `file/<path>/sheet/<sheet>` |
| Database, table | `database/<name>`, `database/<name>/table/<table>` |
| Record set | `recordset/<id of its file, sheet or table>` |
| Field | `<record set id>/field/<name>` |
| Statistics | `<field id>/statistics` |

Characters outside `A–Z a–z 0–9 / . _ - ~` are percent-encoded. The ids are relative IRIs and the profile sets
no `@base`, so they resolve against wherever the profile is published.

## Reproducibility

The same input gives a **byte-identical** profile, for the same laminate version and the same locked dependencies
(an upgrade of pandas or numpy can move the last digits of a float):

- `@id`s come from paths and names;
- each field's `sample` is drawn with a generator seeded from the file's content hash and the field's name;
- types are decided over every value, not a sample;
- `generatedAt` is one timestamp per run, taken from `SOURCE_DATE_EPOCH` when it is set.

The exception is a **database table without a primary key**: PostgreSQL returns its rows in no fixed order, so its
samples and examples can change between runs ([why](../databases.md#samples-and-examples)).

## Paths

`contentUrl` of files and folders is relative to the dataset root (`observations/2026-10.jsonl`), so a profile
stays valid when the dataset moves, and a consumer resolves it against wherever the dataset is published.
Every file carries the `sha256` of its content.

## The context

Every profile embeds its JSON-LD `@context`, so it can be read offline. It is the Croissant 1.1 reference
context plus the `dg:` terms:

??? example "The embedded @context"
    ```json
    --8<-- "examples/snippets/context.json"
    ```

The [DataGEMS extension](extension.md) page lists what each `dg:` term means.
