"""Textes de loi cités par un jeu (#293) : trois règlements européens connus par leur
code, et toute URI absolue pour les autres textes."""

from __future__ import annotations

import pytest
from rdflib import RDF, URIRef

from dh_healthdcat.mapping.namespaces import ADMS, DCAT, DCATAP, ONT
from dh_healthdcat.model import Severity
from dh_healthdcat.pipeline import Prepared, prepare
from dh_healthdcat.reader.dataproduct import read_data_product
from tests.fixtures.fake_datahub import BASE_URI, DATAPRODUCT_URN, build_context

HIGH_VALUE_DATASETS = "COMMISSION IMPLEMENTING REGULATION (EU) 2023/138"
HIGH_VALUE_DATASETS_URI = "https://eur-lex.europa.eu/eli/reg_impl/2023/138/oj"
EHDS = "REGULATION (EU) 2025/327"
EHDS_URI = "http://data.europa.eu/eli/reg/2025/327/oj"
DATA_GOVERNANCE = "REGULATION (EU) 2022/868"
DATA_GOVERNANCE_URI = "http://data.europa.eu/eli/reg/2022/868/oj"


def _context(*values: str):
    ctx = build_context()
    ctx.source.data_product().set_sp("applicableLegislation", *values)
    return ctx


def _read(*values: str):
    dataset = read_data_product(_context(*values), DATAPRODUCT_URN, base_uri=BASE_URI)
    issues = [
        i for i in dataset.reading_issues if i.datahub_field == "healthdcatap.applicableLegislation"
    ]
    return dataset, issues


@pytest.mark.parametrize(
    ("code", "uri"),
    [
        (HIGH_VALUE_DATASETS, HIGH_VALUE_DATASETS_URI),
        (EHDS, EHDS_URI),
        (DATA_GOVERNANCE, DATA_GOVERNANCE_URI),
    ],
)
def test_known_regulations_are_entered_by_their_code(code, uri):
    dataset, issues = _read(code)

    assert dataset.applicable_legislation == (uri,)
    assert not issues


FRENCH_LAW_URI = "https://www.legifrance.gouv.fr/eli/loi/2019/7/24/SSAX1821022L/jo/texte"


def test_any_other_text_is_entered_by_its_uri():
    dataset, issues = _read(EHDS, f" {FRENCH_LAW_URI} ")

    assert dataset.applicable_legislation == (EHDS_URI, FRENCH_LAW_URI)
    assert not issues


def test_spaces_around_a_code_are_ignored():
    """La saisie est libre dans DataHub, comme pour une URI."""

    dataset, issues = _read(f" {EHDS} ")

    assert dataset.applicable_legislation == (EHDS_URI,)
    assert not issues


@pytest.mark.parametrize(
    "value", ["Code de la santé publique", "www.legifrance.gouv.fr/loi", "https://x.fr/loi 1"]
)
def test_other_values_are_skipped_with_a_warning(value):
    dataset, issues = _read(EHDS, value)

    assert dataset.applicable_legislation == (EHDS_URI,)
    [issue] = issues
    assert issue.severity is Severity.WARNING
    assert issue.dataset_urn == DATAPRODUCT_URN
    for expected in (value, HIGH_VALUE_DATASETS, EHDS, DATA_GOVERNANCE, "ou une URI absolue"):
        assert expected in issue.message


def test_a_text_entered_by_its_code_and_by_its_uri_is_kept_once():
    dataset, issues = _read(EHDS, FRENCH_LAW_URI, EHDS_URI)

    assert dataset.applicable_legislation == (EHDS_URI, FRENCH_LAW_URI)
    assert not issues


def _prepare(*values: str, access_right: str = "NON_PUBLIC"):
    ctx = _context(*values)
    ctx.source.data_product().set_sp("accessRights", access_right)
    [outcome] = prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI)
    return outcome


@pytest.mark.parametrize("access_right", ["PUBLIC", "RESTRICTED", "NON_PUBLIC"])
def test_every_text_is_cited_by_the_dataset_its_distributions_and_samples(access_right):
    outcome = _prepare(
        HIGH_VALUE_DATASETS, EHDS, DATA_GOVERNANCE, FRENCH_LAW_URI, access_right=access_right
    )

    assert isinstance(outcome, Prepared), outcome.shacl.report_text
    texts = {
        URIRef(uri)
        for uri in (HIGH_VALUE_DATASETS_URI, EHDS_URI, DATA_GOVERNANCE_URI, FRENCH_LAW_URI)
    }
    graph = outcome.graph
    [dataset] = graph.subjects(RDF.type, DCAT.Dataset)
    [distribution] = graph.objects(dataset, DCAT.distribution)
    [sample] = graph.objects(dataset, ADMS.sample)
    for resource in (dataset, distribution, sample):
        assert set(graph.objects(resource, DCATAP.applicableLegislation)) == texts
    assert set(graph.subjects(RDF.type, ONT.LegalResource)) == texts


def test_a_dataset_without_any_valid_text_is_excluded():
    outcome = _prepare("Code de la santé publique")

    assert not isinstance(outcome, Prepared)
    [error] = [
        i
        for i in outcome.issues
        if i.severity is Severity.ERROR and i.datahub_field == "healthdcatap.applicableLegislation"
    ]
    assert error.dataset_urn == DATAPRODUCT_URN
