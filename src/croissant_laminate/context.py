"""JSON-LD context and conformance declarations of a laminate profile.

The context is embedded in every profile rather than referenced by URL, so a
profile can be read without network access. It is the source of truth for the
terms laminate emits; https://datagems.eu/ns/context.jsonld is to be kept in
line with it.
"""

CROISSANT_1_1 = "http://mlcommons.org/croissant/1.1"
DG_NAMESPACE = "https://datagems.eu/ns/"

# A profile conforms to Croissant 1.1 and to the DataGEMS extension.
CONFORMS_TO = [CROISSANT_1_1, DG_NAMESPACE]

CONTEXT = {
    "@language": "en",
    "@vocab": "https://schema.org/",
    "sc": "https://schema.org/",
    "cr": "http://mlcommons.org/croissant/",
    "rai": "http://mlcommons.org/croissant/RAI/",
    "dct": "http://purl.org/dc/terms/",
    "dg": DG_NAMESPACE,
    "wd": "https://www.wikidata.org/wiki/",
    # Croissant 1.1 terms, as in the reference context.
    "arrayShape": "cr:arrayShape",
    "citeAs": "cr:citeAs",
    "column": "cr:column",
    "conformsTo": "dct:conformsTo",
    "containedIn": "cr:containedIn",
    "data": {"@id": "cr:data", "@type": "@json"},
    "dataType": {"@id": "cr:dataType", "@type": "@vocab"},
    "description": {"@container": "@language"},
    "equivalentProperty": "cr:equivalentProperty",
    "examples": {"@id": "cr:examples", "@type": "@json"},
    "extract": "cr:extract",
    "field": "cr:field",
    "fileObject": "cr:fileObject",
    "fileProperty": "cr:fileProperty",
    "fileSet": "cr:fileSet",
    "format": "cr:format",
    "includes": "cr:includes",
    "isArray": "cr:isArray",
    "isLiveDataset": "cr:isLiveDataset",
    "jsonPath": "cr:jsonPath",
    "key": "cr:key",
    "md5": "cr:md5",
    "name": {"@container": "@language"},
    "parentField": "cr:parentField",
    "path": "cr:path",
    "recordSet": "cr:recordSet",
    "references": "cr:references",
    "regex": "cr:regex",
    "repeated": "cr:repeated",
    "replace": "cr:replace",
    "samplingRate": "cr:samplingRate",
    "separator": "cr:separator",
    "source": "cr:source",
    "subField": "cr:subField",
    "transform": "cr:transform",
    # DataGEMS extension terms (https://datagems.eu/ns/).
    "doi": "dg:doi",
    "fieldOfScience": "dg:fieldOfScience",
    "country": "dg:country",
    "sample": "dg:sample",
    "statistics": "dg:statistics",
    "rowCount": "dg:rowCount",
    "mean": "dg:mean",
    "median": "dg:median",
    "standardDeviation": "dg:standardDeviation",
    "min": "dg:min",
    "max": "dg:max",
    "missingCount": "dg:missingCount",
    "missingPercentage": "dg:missingPercentage",
    "histogram": "dg:histogram",
    "uniqueCount": "dg:uniqueCount",
    "variance": "dg:variance",
    "range": "dg:range",
    "percentile05": "dg:percentile05",
    "percentile95": "dg:percentile95",
    "generatedAt": "dg:generatedAt",
    "jsonTypes": "dg:jsonTypes",
    "topValues": "dg:topValues",
    "recordPath": "dg:recordPath",
    "jsonShape": "dg:jsonShape",
    "recordCount": "dg:recordCount",
    "maxDepth": "dg:maxDepth",
    "schemaConsistencyPercentage": "dg:schemaConsistencyPercentage",
    "numLines": "dg:numLines",
    "numWords": "dg:numWords",
    "numCharacters": "dg:numCharacters",
    "numParagraphs": "dg:numParagraphs",
    "avgSentenceLength": "dg:avgSentenceLength",
    "fleschKincaidGrade": "dg:fleschKincaidGrade",
    "pagesCount": "dg:pagesCount",
    "creationDate": "dg:creationDate",
    "modificationDate": "dg:modificationDate",
}
# Document properties whose short names would clash with schema.org terms used
# at dataset level (title, author, creator, ...) are emitted as compact IRIs,
# e.g. "dg:author", and so need no entry above.
