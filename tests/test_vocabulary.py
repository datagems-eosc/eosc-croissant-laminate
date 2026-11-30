"""Every dg: term laminate emits is declared, and not deprecated, in the vocabulary (notes/12a V3).

Checked against the vendored draft of vocabulary 1.0.0 (tests/data). When the
release is published, replace the file with it. Set LAMINATE_CHECK_LIVE_VOCABULARY=1
to also check the copy published at https://datagems.eu/ns/ (needs the network).
"""

import json
import os
from pathlib import Path

import pytest

rdflib = pytest.importorskip("rdflib")
from rdflib.namespace import OWL, RDF, RDFS  # noqa: E402

from croissant_laminate import bake  # noqa: E402
from croissant_laminate.context import DG_NAMESPACE  # noqa: E402

VOCABULARY = Path(__file__).parent / "data" / "datagems-vocabulary.ttl"
DECLARATIONS = {RDF.Property, OWL.DatatypeProperty, OWL.ObjectProperty, OWL.Class, RDFS.Class}


def emitted_terms(profile: dict) -> set:
    graph = rdflib.Graph()
    graph.parse(data=json.dumps(profile), format="json-ld")
    terms = set()
    for _subject, predicate, obj in graph:
        if str(predicate).startswith(DG_NAMESPACE):
            terms.add(str(predicate))
        if predicate == RDF.type and str(obj).startswith(DG_NAMESPACE):
            terms.add(str(obj))
    return terms


def check(vocabulary: "rdflib.Graph", terms: set):
    undeclared = sorted(t for t in terms
                        if not any((rdflib.URIRef(t), RDF.type, kind) in vocabulary for kind in DECLARATIONS))
    deprecated = sorted(t for t in terms if (rdflib.URIRef(t), OWL.deprecated, rdflib.Literal(True)) in vocabulary)
    assert not undeclared, f"emitted but not declared: {undeclared}"
    assert not deprecated, f"emitted but deprecated: {deprecated}"


@pytest.fixture(scope="module")
def all_terms(sample_dir):
    terms = emitted_terms(bake(sample_dir).profile)
    pg_uri = os.environ.get("LAMINATE_TEST_PG_URI")
    if pg_uri:
        from croissant_laminate.handlers.postgres import DatabaseSource

        terms |= emitted_terms(bake(databases=[DatabaseSource(pg_uri)]).profile)
    return terms


def test_terms_are_declared_and_current(all_terms):
    vocabulary = rdflib.Graph()
    vocabulary.parse(VOCABULARY)
    # Sanity: the sample exercises statistics, JSON, PDF and text terms.
    for term in ("ColumnStatistics", "median", "jsonShape", "schemaConsistencyPercentage", "author", "language",
                 "pagesCount", "fleschKincaidGrade", "JsonRecordSet", "PdfRecordSet", "TextFileRecordSet"):
        assert DG_NAMESPACE + term in all_terms, term
    check(vocabulary, all_terms)


@pytest.mark.skipif(not os.environ.get("LAMINATE_CHECK_LIVE_VOCABULARY"), reason="live check is opt-in")
def test_live_vocabulary(all_terms):
    vocabulary = rdflib.Graph()
    vocabulary.parse("https://datagems.eu/ns/datagems.ttl", format="turtle")
    check(vocabulary, all_terms)
