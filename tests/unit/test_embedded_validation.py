"""Validation embarquée par les règles officielles de la Release 8 (#221).

L'égalité avec le validateur officiel, violation par violation, est vérifiée par
scripts/validate-official.sh ; ici, ce qui se teste sans Docker ni réseau."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest
from rdflib import DCAT, DCTERMS, RDF, SH, XSD, Graph, Literal, URIRef
from rdflib.compare import isomorphic, to_isomorphic

from dh_healthdcat.mapping.namespaces import HEALTHDCATAP
from dh_healthdcat.validate import official
from dh_healthdcat.validate.shacl import validate_graph
from tests.fixtures.full_dataset import ACCESS_RIGHTS, export
from tests.fixtures.non_conforming import CASES, non_conforming, non_conforming_path

INTEGRATION = Path(__file__).parents[1] / "integration"
CONFORMING = [
    *sorted((INTEGRATION / "expected").glob("*.ttl")),
    *sorted((INTEGRATION / "conformance" / "exports").glob("*.ttl")),
]
ACCESS_RIGHT = "http://publications.europa.eu/resource/authority/access-right/"
PLACE = "http://publications.europa.eu/resource/authority/place/"


def _dataset(graph: Graph) -> URIRef:
    [dataset] = graph.subjects(RDF.type, DCAT.Dataset)
    assert isinstance(dataset, URIRef)
    return dataset


def _paths(report: Graph, severity: URIRef = SH.Violation) -> set:
    return {report.value(r, SH.resultPath) for r in report.subjects(SH.resultSeverity, severity)}


@pytest.mark.parametrize("path", CONFORMING, ids=lambda path: path.name)
def test_conforming_exports_are_accepted(path):
    result = validate_graph(Graph().parse(path))

    assert result.conforms, result.report_text
    assert "avertissement(s), non bloquant(s)" in result.report_text


@pytest.mark.parametrize("case", CASES)
def test_non_conforming_exports_are_refused_and_up_to_date(case):
    committed = Graph().parse(non_conforming_path(case))

    assert not validate_graph(committed).conforms
    assert isomorphic(committed, non_conforming(case)), (
        "à régénérer : uv run python -m tests.fixtures.non_conforming"
    )


def test_uris_from_before_release_8_are_refused():
    result = validate_graph(non_conforming("anciennes-uri"))

    assert {
        HEALTHDCATAP.healthCategory,
        HEALTHDCATAP.healthTheme,
        HEALTHDCATAP.hasCodingSystem,
        DCTERMS.conformsTo,
        DCTERMS.publisher,  # porte le type du publisher
    } <= _paths(result.report)


def test_structured_data_without_variables_is_refused():
    """La règle officielle que pyshacl ne sait pas lire telle quelle."""

    result = validate_graph(non_conforming("sans-variables"))

    assert "1 violation(s)" in result.report_text
    assert "must include at least one healthdcatap:hasVariables" in result.report_text


def test_validated_graph_is_left_unchanged():
    graph = export("PUBLIC")
    before = to_isomorphic(graph)

    validate_graph(graph)

    assert to_isomorphic(graph) == before


def _with_number_of_records(value: float) -> Graph:
    """Export complet, avec ce nombre construit comme le mapping le ferait."""

    graph = export("NON_PUBLIC")
    literal = Literal(value, datatype=XSD.nonNegativeInteger)
    graph.set((_dataset(graph), HEALTHDCATAP.numberOfRecords, literal))
    return graph


@pytest.mark.parametrize("value", [-5, 1.5])
def test_ill_typed_literal_is_refused_in_memory_as_in_the_written_file(value):
    """#281 : rdflib ne contrôle pas un littéral construit depuis une valeur Python."""

    graph = _with_number_of_records(value)
    before = to_isomorphic(graph)

    in_memory = validate_graph(graph)
    written = validate_graph(Graph().parse(data=graph.serialize(format="turtle")))

    assert not in_memory.conforms
    assert _paths(in_memory.report) == {HEALTHDCATAP.numberOfRecords}
    assert in_memory.report_text == written.report_text
    assert to_isomorphic(graph) == before


def test_well_typed_literal_built_from_a_python_value_is_accepted():
    assert validate_graph(_with_number_of_records(5)).conforms


def test_validation_does_not_use_the_network(monkeypatch):
    def _refuse(*args, **kwargs):
        raise AssertionError("accès réseau pendant la validation")

    monkeypatch.setattr(socket.socket, "connect", _refuse)
    official.load_rules.cache_clear()
    official.load_vocabularies.cache_clear()

    assert validate_graph(export("PUBLIC")).conforms


@pytest.mark.parametrize(
    ("rights", "message"),
    [
        ((), "dct:accessRights absent"),
        ((ACCESS_RIGHT + "CONFIDENTIAL",), "dct:accessRights inconnu"),
        ((ACCESS_RIGHT + "PUBLIC", ACCESS_RIGHT + "RESTRICTED"), "une seule valeur"),
    ],
)
def test_access_right_without_a_profile_is_a_clear_violation(rights, message):
    graph = export("PUBLIC")
    dataset = _dataset(graph)
    graph.remove((dataset, DCTERMS.accessRights, None))
    for right in rights:
        graph.add((dataset, DCTERMS.accessRights, URIRef(right)))

    result = validate_graph(graph)

    assert not result.conforms
    assert f"{dataset} : " in result.report_text
    assert message in result.report_text


def test_graph_without_any_dataset_is_refused():
    result = validate_graph(Graph())

    assert not result.conforms
    assert "at least one dcat:Dataset" in result.report_text


def test_catalogue_with_different_access_rights_uses_one_profile_per_dataset():
    catalogue = Graph()
    for right in ACCESS_RIGHTS:
        catalogue += export(right)
    assert validate_graph(catalogue).conforms

    # `dct:provenance` n'est obligatoire que pour un jeu NON_PUBLIC.
    catalogue.remove((None, DCTERMS.provenance, None))
    result = validate_graph(catalogue)

    focus = set(result.report.objects(None, SH.focusNode))
    violations = list(result.report.subjects(SH.resultSeverity, SH.Violation))
    assert [result.report.value(v, SH.focusNode) for v in violations] == [
        URIRef("dataset:complet-non_public")
    ]
    assert URIRef("dataset:complet-public") in focus  # ses avertissements


def _with_catalogue_node(graph: Graph, right: str | None) -> Graph:
    """`graph` et un nœud dcat:Catalog, qui est aussi un dcat:Dataset pour les règles
    officielles : il reprend donc la description du jeu PUBLIC, sauf ses liens."""

    catalogue, public = URIRef("https://example.org/catalogue"), URIRef("dataset:complet-public")
    for predicate, value in list(graph.predicate_objects(public)):
        graph.add((catalogue, predicate, value))
    graph.remove((catalogue, RDF.type, None))
    graph.add((catalogue, RDF.type, DCAT.Catalog))
    for dataset in list(graph.subjects(RDF.type, DCAT.Dataset)):
        graph.add((catalogue, DCAT.dataset, dataset))
    graph.remove((catalogue, DCTERMS.accessRights, None))
    if right:
        graph.add((catalogue, DCTERMS.accessRights, URIRef(ACCESS_RIGHT + right)))
    return graph


@pytest.mark.parametrize("right", ["PUBLIC", "RESTRICTED"])
def test_catalogue_node_is_validated_once_with_its_own_access_right(right):
    datasets = Graph()
    for access_right in ACCESS_RIGHTS:
        datasets += export(access_right)

    result = validate_graph(_with_catalogue_node(datasets, right))

    refused = [
        result.report.value(violation, SH.resultPath)
        for violation in result.report.subjects(SH.resultSeverity, SH.Violation)
    ]
    assert DCTERMS.accessRights not in refused, result.report_text
    assert len(refused) == len(set(refused))


def test_catalogue_node_without_access_right_is_reported_once():
    datasets = export("PUBLIC") + export("NON_PUBLIC")

    result = validate_graph(_with_catalogue_node(datasets, None))

    refused = [
        (
            result.report.value(violation, SH.resultPath),
            result.report.value(violation, SH.sourceConstraintComponent),
        )
        for violation in result.report.subjects(SH.resultSeverity, SH.Violation)
    ]
    assert DCTERMS.accessRights in {path for path, _ in refused}
    assert len(refused) == len(set(refused))  # un seul profil, pas un par jeu


@pytest.mark.parametrize(
    "scheme",
    [
        "https://hdeu-dcat.data.health.europa.eu/resource/authority/health-activity",
        "http://publications.europa.eu/resource/authority/language/0003",
        "http://purl.org/adms/licencetype/1.0",
    ],
)
def test_official_vocabulary_is_known_even_when_none_of_its_codes_is_cited(scheme):
    graph = export("PUBLIC")
    catalogue = URIRef("https://example.org/catalogue")
    graph.add((catalogue, RDF.type, DCAT.Catalog))
    graph.add((catalogue, DCAT.themeTaxonomy, URIRef(scheme)))

    result = validate_graph(graph)

    assert DCAT.themeTaxonomy not in _paths(result.report)


def test_dataset_without_access_right_does_not_hide_the_others():
    catalogue = export("PUBLIC") + non_conforming("anciennes-uri")
    catalogue.remove((URIRef("dataset:complet-public"), DCTERMS.accessRights, None))

    result = validate_graph(catalogue)

    assert "dataset:complet-public : dct:accessRights absent" in result.report_text
    assert HEALTHDCATAP.healthCategory in _paths(result.report)


@pytest.mark.parametrize(("code", "known"), [("FRA_PAR", True), ("INCONNU", False)])
def test_place_of_the_official_list_raises_no_warning(code, known):
    graph = export("PUBLIC")
    graph.set((_dataset(graph), DCTERMS.spatial, URIRef(PLACE + code)))
    graph.add((URIRef(PLACE + code), RDF.type, DCTERMS.Location))

    result = validate_graph(graph)

    assert result.conforms  # un lieu inconnu n'est qu'un avertissement
    assert (DCTERMS.spatial in _paths(result.report, SH.Warning)) is not known
