"""Les anomalies du mapping suivent la Release 8 (#247) : une ERROR quand les règles
embarquées relèvent une violation, un WARNING quand elles recommandent le champ.

Chaque champ d'un export complet est retiré tour à tour, dans les trois profils ; puis
chaque agent et l'échantillon sont rendus incomplets."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import fields, replace
from functools import cache

import pytest
from rdflib import SH, Graph, URIRef

from dh_healthdcat.mapping.dataset import dataset_to_graph
from dh_healthdcat.mapping.namespaces import ADMS, CSVW, DCAT, DCT, HEALTHDCATAP
from dh_healthdcat.model import Agent, HealthDataset, Severity, ValidationIssue
from dh_healthdcat.validate.shacl import validate_graph
from tests.fixtures.full_dataset import ACCESS_RIGHTS, full_dataset

Change = Callable[[HealthDataset], HealthDataset]

# Construits par le reader ou tirés d'un vocabulaire : jamais absents.
NOT_FILLED_IN = {"source_urn", "dataset_id", "identifier", "issues", "dataset_type_label"}
# Recommandés par la Release 8, mais leur absence n'est pas encore signalée (#224).
NOT_REPORTED = {
    "legal_basis",
    "personal_data",
    "number_of_records",
    "number_of_unique_individuals",
    "min_typical_age",
    "max_typical_age",
    "population_coverage",
    "retention_period",
    "coding_system",
    "code_values",
    "samples.format_uri",
}
# De même, recommandés pour un jeu NON_PUBLIC seulement.
NOT_REPORTED_IF_NON_PUBLIC = {
    "language",
    "temporal",
    "accrual_periodicity",
    "landing_page",
    "conforms_to",
    "is_referenced_by",
    "pages",
    "parent_iri",
}


def _without(name: str) -> Change:
    def change(dataset: HealthDataset) -> HealthDataset:
        value = getattr(dataset, name)
        empty = () if isinstance(value, tuple) else "" if name in ("title", "description") else None
        return replace(dataset, **{name: empty})

    return change


def _agent(role: str, **values: str) -> Change:
    return lambda d: replace(d, **{role: replace(getattr(d, role), **values)})


def _contact(**values: str | None) -> Change:
    def change(dataset: HealthDataset) -> HealthDataset:
        assert dataset.contact_point is not None
        return replace(dataset, contact_point=replace(dataset.contact_point, **values))

    return change


def _assets(kind: str, **values: object) -> Change:
    return lambda d: replace(d, **{kind: tuple(replace(a, **values) for a in getattr(d, kind))})


ABSENT: dict[str, Change] = {
    **{f.name: _without(f.name) for f in fields(HealthDataset) if f.name not in NOT_FILLED_IN},
    "contact_point.email": _contact(email=None),
    "contact_point.url": _contact(url=None),
    **{
        f"{kind}.{name}": _assets(kind, **{name: None})
        for kind in ("distributions", "samples")
        for name in ("byte_size", "format_uri", "license", "rights", "table")
    },
    "distributions.access_url": _assets("distributions", access_url=None),
}
INCOMPLETE: dict[str, Change] = {
    **{f"{role} sans nom": _agent(role, name="") for role in ("publisher", "creator", "hdab")},
    **{
        f"{role} sans email ni page": _agent(role, mbox="", homepage="")
        for role in ("publisher", "creator", "hdab")
    },
    "contact sans email ni URL": _contact(email=None, url=None),
    "échantillon sans accessURL": _assets("samples", access_url=None),
}


def _export(access_right: str, change: Change = lambda d: d) -> tuple[HealthDataset, Graph]:
    dataset = replace(change(full_dataset(access_right)), issues=[])
    return dataset, dataset_to_graph(dataset)


def _of(dataset: HealthDataset, severity: Severity) -> list[ValidationIssue]:
    return [i for i in dataset.issues if i.severity is severity]


def _recommended(graph: Graph, report: Graph) -> set[str]:
    """Propriétés signalées comme recommandées, sous leur nom court."""

    return {
        graph.namespace_manager.normalizeUri(str(path)).strip("<>")
        for result in report.subjects(SH.resultSeverity, SH.Warning)
        if isinstance(path := report.value(result, SH.resultPath), URIRef)
    }


@cache
def _baseline(access_right: str) -> tuple[frozenset[str], frozenset[str]]:
    """Avertissements du jeu complet : ceux du mapping, puis ceux de la Release 8."""

    dataset, graph = _export(access_right)
    assert not dataset.has_errors
    warned = frozenset(i.rdf_property for i in _of(dataset, Severity.WARNING))
    return warned, frozenset(_recommended(graph, validate_graph(graph).report))


@pytest.mark.parametrize("access_right", ACCESS_RIGHTS)
@pytest.mark.parametrize("case", ABSENT)
def test_absent_field_is_reported_as_release_8_does(case, access_right):
    dataset, graph = _export(access_right, ABSENT[case])
    result = validate_graph(graph)

    assert dataset.has_errors is not result.conforms, (dataset.issues, result.report_text)
    if result.conforms:
        known, known_to_release_8 = _baseline(access_right)
        warned = {i.rdf_property for i in _of(dataset, Severity.WARNING)} - known
        recommended = _recommended(graph, result.report) - known_to_release_8
        exempt = case in NOT_REPORTED or (
            access_right == "NON_PUBLIC" and case in NOT_REPORTED_IF_NON_PUBLIC
        )
        if exempt:  # l'exemption n'a plus lieu d'être si la Release 8 ne dit rien
            assert recommended
            assert warned == set()
        else:
            assert warned == recommended


@pytest.mark.parametrize("access_right", ACCESS_RIGHTS)
@pytest.mark.parametrize("case", INCOMPLETE)
def test_incomplete_element_is_an_error_only_if_release_8_requires_it(case, access_right):
    dataset, graph = _export(access_right, INCOMPLETE[case])
    result = validate_graph(graph)

    assert dataset.has_errors is not result.conforms, (dataset.issues, result.report_text)
    required = case in {"hdab sans nom", "hdab sans email ni page"}
    required |= case.startswith("contact") and access_right == "NON_PUBLIC"
    assert dataset.has_errors is required


@pytest.mark.parametrize(
    ("case", "predicate", "rdf_property", "to_fill"),
    [
        ("publisher sans nom", DCT.publisher, "dct:publisher", "publisherName"),
        ("publisher sans email ni page", DCT.publisher, "dct:publisher", "publisherHomepage"),
        ("creator sans nom", DCT.creator, "dct:creator", "creatorName"),
        ("contact sans email ni URL", DCAT.contactPoint, "dcat:contactPoint", "contactPointUrl"),
        ("échantillon sans accessURL", ADMS.sample, "adms:sample", "accessUrl"),
    ],
)
def test_incomplete_optional_element_is_omitted_with_one_warning(
    case, predicate, rdf_property, to_fill
):
    dataset, graph = _export("PUBLIC", INCOMPLETE[case])

    assert list(graph.objects(None, predicate)) == []
    [warning] = [i for i in _of(dataset, Severity.WARNING) if i.rdf_property == rdf_property]
    assert "omis" in warning.message
    assert f"healthdcatap.{to_fill}" in warning.datahub_field


def test_dataset_whose_only_table_is_in_an_omitted_sample_has_no_structured_data():
    def change(dataset: HealthDataset) -> HealthDataset:
        without_table = _assets("distributions", table=None)(dataset)
        return _assets("samples", access_url=None)(without_table)

    dataset, graph = _export("NON_PUBLIC", change)

    assert not dataset.has_errors
    [structured] = graph.objects(None, HEALTHDCATAP.hasStructuredData)
    assert structured.toPython() is False
    assert (None, HEALTHDCATAP.hasVariables, None) not in graph
    assert (None, None, CSVW.Table) not in graph
    assert validate_graph(graph).conforms


NON_PUBLIC_ONLY = {"dcat:keyword", "dct:type", "dcat:contactPoint", "dct:provenance"}


def _without_the_fourteen_fields(dataset: HealthDataset) -> HealthDataset:
    for name in (
        "keywords",
        "dataset_type",
        "contact_point",
        "provenance",
        "publisher",
        "purpose",
        "health_theme",
        "spatial",
        "samples",
    ):
        dataset = _without(name)(dataset)
    return _assets("distributions", byte_size=None, format_uri=None, rights=None)(dataset)


@pytest.mark.parametrize("access_right", ACCESS_RIGHTS)
def test_only_non_public_datasets_need_some_of_the_fourteen_fields(access_right):
    dataset, graph = _export(access_right, _without_the_fourteen_fields)

    expected = NON_PUBLIC_ONLY if access_right == "NON_PUBLIC" else set()
    assert {i.rdf_property for i in _of(dataset, Severity.ERROR)} == expected
    assert validate_graph(graph).conforms is not bool(expected)


def test_without_access_rights_the_non_public_fields_are_not_errors():
    def change(dataset: HealthDataset) -> HealthDataset:
        return _without("access_rights")(_without_the_fourteen_fields(dataset))

    dataset, _ = _export("NON_PUBLIC", change)

    assert [i.rdf_property for i in _of(dataset, Severity.ERROR)] == ["dct:accessRights"]


def test_incomplete_hdab_is_still_written():
    """Exigé, il est écrit tel quel : `--no-strict` peut forcer l'export du jeu."""

    dataset, graph = _export("PUBLIC", INCOMPLETE["hdab sans nom"])

    assert isinstance(dataset.hdab, Agent)
    assert len(list(graph.objects(None, HEALTHDCATAP.hdab))) == 1
