"""Contrat de `SpReader` (#257) : une lecture qui contredit la définition canonique est
une erreur de programmation, levée même si la SP n'est pas remplie."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from dh_healthdcat.model import IssueReport, Severity
from dh_healthdcat.reader.props import SpContractError, SpReader
from tests.fixtures.fake_datahub import ASSET_URN, DATAPRODUCT_URN


def _reader(urn: str = DATAPRODUCT_URN, **values: list) -> SpReader:
    """SpReader d'une entité qui ne porte que ces SP (noms locaux)."""

    properties = [
        NS(propertyUrn=f"urn:li:structuredProperty:healthdcatap.{name}", values=entered)
        for name, entered in values.items()
    ]
    entity = {"structuredProperties": NS(properties=properties)} if properties else {}
    return SpReader(entity, IssueReport("Jeu", urn, []))


@pytest.mark.parametrize(
    ("read", "reason"),
    [
        pytest.param(lambda sps: sps.text("inconnue"), "aucune définition", id="SP inexistante"),
        pytest.param(lambda sps: sps.integer("issued"), "type date", id="type"),
        pytest.param(lambda sps: sps.date("minTypicalAge"), "type number", id="type inverse"),
        pytest.param(lambda sps: sps.text("issued"), "type date", id="texte d'une date"),
        pytest.param(lambda sps: sps.uri("healthTheme"), "MULTIPLE", id="cardinalité"),
        pytest.param(lambda sps: sps.uris("accessRights"), "SINGLE", id="cardinalité inverse"),
        pytest.param(lambda sps: sps.text("coding"), "MULTIPLE", id="cardinalité du texte brut"),
        pytest.param(lambda sps: sps.uri("acronym"), "vocabulaire", id="sans vocabulaire"),
        pytest.param(
            lambda sps: sps.uris("spatialCoverage"), "vocabulaire", id="sans vocabulaire, multiple"
        ),
        pytest.param(lambda sps: sps.text("accessUrl"), "dataProduct", id="autre entité"),
        pytest.param(lambda sps: sps.warn("accessUrl", "x"), "dataProduct", id="avertissement"),
    ],
)
def test_read_that_contradicts_the_definition_is_a_programming_error(read, reason):
    with pytest.raises(SpContractError, match=reason) as error:
        read(_reader())

    # `prepare()` prendrait une ValueError pour un jeu illisible.
    assert not isinstance(error.value, ValueError)


def test_dataproduct_property_cannot_be_read_on_an_asset():
    with pytest.raises(SpContractError, match="dataset"):
        _reader(ASSET_URN).iri("license")


def test_entered_text_can_be_read_even_with_a_vocabulary():
    assert _reader(coding=["CCAM", "LOINC"]).texts("coding") == ("CCAM", "LOINC")
    assert _reader(accessRights=["PUBLIC"]).text("accessRights") == "PUBLIC"


def test_unfilled_properties_are_empty_without_any_issue():
    sps = _reader()

    assert sps.text("acronym") is None
    assert sps.texts("spatialCoverage") == ()
    assert sps.uri("accessRights") is None
    assert sps.uris("healthTheme") == ()
    assert sps.iri("license") is None
    assert sps.email("hdabEmail") is None
    assert sps.integer("minTypicalAge") is None
    assert sps.date("issued") is None
    assert sps.report.issues == []


def test_reading_the_code_then_the_uri_warns_once_about_the_conversion():
    sps = _reader(datasetType=[12.5])

    assert sps.text("datasetType") == "12.5"
    assert sps.uri("datasetType") is None

    converted, unknown = sps.report.issues
    assert converted.message == "attendu texte, reçu nombre (12.5) — converti tel quel"
    assert 'valeur "12.5" absente du vocabulaire DatasetType' in unknown.message
    assert {i.severity for i in sps.report.issues} == {Severity.WARNING}


def test_report_about_an_asset_keeps_the_dataset_name_and_the_list():
    report = IssueReport("Jeu", DATAPRODUCT_URN, [])

    report.about(ASSET_URN, "Patient.ndjson").warn("dct:format", "champ", "message")

    [issue] = report.issues
    assert (issue.dataset_name, issue.dataset_urn) == ("Jeu", ASSET_URN)
    assert issue.asset == "Patient.ndjson"
