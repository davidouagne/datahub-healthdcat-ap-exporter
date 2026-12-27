"""Contrat de `SpReader` (#257) : une lecture qui contredit la définition canonique est
une erreur de programmation, levée même si la SP n'est pas remplie."""

from __future__ import annotations

from datetime import date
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


@pytest.mark.parametrize("blank", ["", "   ", "\n\t"])
def test_blank_values_count_as_absent_without_any_issue(blank):
    sps = _reader(
        acronym=[blank],
        spatialCoverage=[blank, "FRA"],
        accessRights=[blank],
        healthTheme=[blank],
        license=[blank],
        minTypicalAge=[blank],
        issued=[blank],
    )

    assert sps.text("acronym") is None
    assert sps.texts("spatialCoverage") == ("FRA",)
    assert sps.uri("accessRights") is None
    assert sps.uris("healthTheme") == ()
    assert sps.iri("license") is None
    assert sps.integer("minTypicalAge") is None
    assert sps.date("issued") is None
    assert sps.report.issues == []


def test_filled_text_is_kept_as_entered():
    assert _reader(provenance=[" ORBIS "]).text("provenance") == " ORBIS "


@pytest.mark.parametrize("value", [-5.0, "-5", 18.9, "18.9", -0.5])
def test_negative_or_fractional_number_is_ignored_with_a_warning(value):
    sps = _reader(minTypicalAge=[value])

    assert sps.integer("minTypicalAge") is None
    [warning] = sps.report.issues
    assert warning.severity is Severity.WARNING
    assert warning.message == f"entier positif ou nul attendu, valeur ignorée ({value!r})"


@pytest.mark.parametrize(
    ("value", "expected"), [(18.0, 18), (0.0, 0), (1_000_000_000.0, 10**9), (2**53 + 1, 2**53 + 1)]
)
def test_whole_number_is_accepted(value, expected):
    sps = _reader(minTypicalAge=[value])

    assert sps.integer("minTypicalAge") == expected
    assert sps.report.issues == []


def _read_any(sps: SpReader, name: str):
    readers = {"minTypicalAge": sps.integer, "issued": sps.date, "accessRights": sps.uri}
    return readers.get(name, sps.text)(name)


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize(
    ("name", "values", "cited"),
    [
        ("accessRights", ["PUBLIC", "NON_PUBLIC"], "'NON_PUBLIC', 'PUBLIC'"),
        ("acronym", ["ACR", "acr"], "'ACR', 'acr'"),
        ("minTypicalAge", [5.0, "6"], "'6', 5.0"),
        ("minTypicalAge", ["5", "cinq"], "'5', 'cinq'"),
        ("issued", ["2024-01-15", "2024-01-16"], "'2024-01-15', '2024-01-16'"),
        ("issued", ["2024-01-15", "hier"], "'2024-01-15', 'hier'"),
    ],
)
def test_different_values_of_a_single_property_are_all_ignored(name, values, cited, reverse):
    """ADR-0008, #298 : une valeur valide ne l'emporte pas sur une invalide, et l'ordre
    reçu ne compte pas."""

    sps = _reader(**{name: values[::-1] if reverse else values})

    assert _read_any(sps, name) is None
    [warning] = sps.report.issues
    assert warning.severity is Severity.WARNING
    assert warning.message == (
        f"une seule valeur attendue, valeurs différentes toutes ignorées ({cited})"
    )


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize(
    ("name", "values", "expected", "cited"),
    [
        ("acronym", ["ACR", "ACR"], "ACR", "'ACR', 'ACR'"),
        ("acronym", ["ACR ", " ACR"], "ACR", "' ACR', 'ACR '"),
        ("minTypicalAge", ["5", 5.0], 5, "'5', 5.0"),
        (
            "issued",
            ["2024-01-15", "2024-01-15T10:00:00"],
            date(2024, 1, 15),
            "'2024-01-15', '2024-01-15T10:00:00'",
        ),
    ],
)
def test_repeated_value_of_a_single_property_is_kept_with_a_warning(
    name, values, expected, cited, reverse
):
    sps = _reader(**{name: values[::-1] if reverse else values})

    assert _read_any(sps, name) == expected
    [warning] = sps.report.issues
    assert warning.severity is Severity.WARNING
    assert warning.message == (f"une seule valeur attendue, valeur répétée ({cited})")


@pytest.mark.parametrize("entered", [["PUBLIC "], ["PUBLIC ", "PUBLIC "]])
def test_repeating_a_value_does_not_make_it_valid(entered):
    sps = _reader(accessRights=entered)

    assert sps.uri("accessRights") is None
    assert "absente du vocabulaire" in sps.report.issues[-1].message


def test_blank_value_beside_another_one_is_not_a_repetition():
    sps = _reader(acronym=["ACR", "  "])

    assert sps.text("acronym") == "ACR"
    assert sps.report.issues == []


def test_repeated_code_is_translated_despite_its_spaces():
    sps = _reader(accessRights=["PUBLIC ", "PUBLIC"])

    assert (sps.uri("accessRights") or "").endswith("/PUBLIC")
    assert len(sps.report.issues) == 1


def test_ambiguous_property_read_as_text_then_uri_warns_once():
    sps = _reader(datasetType=["PERSONAL_DATA", "APROF"])

    assert sps.text("datasetType") is None
    assert sps.uri("datasetType") is None
    assert len(sps.report.issues) == 1


@pytest.mark.parametrize(
    "value",
    [
        "2026-12-24",
        " 2026-12-24 ",
        "2026-12-24T23:30:00-05:00",  # le jour saisi, sans conversion de fuseau
        "2026-12-24T00:30:00+02:00",
        "2026-12-24T10:00:00Z",
        "2026-12-24T10:00:00.123456+01:00",
        "2026-12-24T10:00:00",
    ],
)
def test_date_or_timestamp_gives_the_entered_day(value):
    sps = _reader(issued=[value])

    assert sps.date("issued") == date(2026, 12, 24)
    assert sps.report.issues == []


@pytest.mark.parametrize(
    "value",
    [
        "2026-12-24?",
        "2026-12-24n'importe quoi",
        "2026-12-24T",
        "2026-12-24TT10:00",
        "2026-12-24T25:00:00",
        "2026-12-24T10:00:00 environ",
        "2026-12-24 10:00:00",
        "2026-12-24T10:00:00?+01:00",  # `time.fromisoformat` tolère ce caractère
        "2026-12-24T10:00:00?Z",
        "2026-12-24T10:00x+01:00",
        "2026-12-24T23",  # horodatage incomplet
        "2026-12-24T10:00",
        "2026-12-24T10:00:00+25:00",
        "2026-W52",  # deviendrait le lundi, que personne n'a saisi
        "2026-W52-4",
        "20261224",
        "2026-13-01",
        "2026-02-30",
    ],
)
def test_date_is_checked_as_a_whole(value):
    """#299 : le contrôle ne portait que sur les dix premiers caractères."""

    sps = _reader(issued=[value])

    assert sps.date("issued") is None
    [warning] = sps.report.issues
    assert warning.severity is Severity.WARNING
    assert (
        warning.message
        == f"date AAAA-MM-JJ ou horodatage ISO 8601 complet attendu, valeur ignorée ({value!r})"
    )


def test_date_with_trailing_text_is_not_the_same_value_as_the_date():
    sps = _reader(issued=["2026-12-24", "2026-12-24?"])

    assert sps.date("issued") is None
    [warning] = sps.report.issues
    assert "toutes ignorées" in warning.message
