"""Chaque structured property arrive dans le bon champ du modèle pivot (#256).

Toutes les SP sont remplies à la fois, avec des valeurs toutes différentes : une SP
lue à la place d'une autre, un mauvais vocabulaire ou un champ oublié se voit. Les URI
attendues sont écrites en toutes lettres, pas recalculées par le code testé."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any, NamedTuple

import pytest

from dh_healthdcat import sp_definitions
from dh_healthdcat.mapping import vocabularies
from dh_healthdcat.model import HealthDataset
from dh_healthdcat.reader.dataproduct import read_data_product
from tests.fixtures.fake_datahub import ASSET_URN, BASE_URI, DATAPRODUCT_URN, build_context

EU = "http://publications.europa.eu/resource/authority"
HDEU = "https://hdeu-dcat.data.health.europa.eu/resource/authority"


class Case(NamedTuple):
    entered: tuple[str | float, ...]  # valeurs saisies dans DataHub
    field: Callable[[HealthDataset], Any]
    expected: Any


def single(
    entered: str | float, field: Callable[[HealthDataset], Any], expected: Any = None
) -> Case:
    """Une seule valeur ; sans `expected`, elle arrive telle quelle."""

    return Case((entered,), field, entered if expected is None else expected)


# (SP, entité où elle est saisie) → valeur saisie, champ du modèle pivot, valeur attendue.
# Une SP MULTIPLE a deux valeurs quand son vocabulaire le permet.
CASES: dict[tuple[str, str], Case] = {
    ("acronym", "dataProduct"): single("ACR", lambda d: d.acronym),
    ("datasetType", "dataProduct"): single(
        "APROF", lambda d: d.dataset_type, f"{EU}/dataset-type/APROF"
    ),
    ("healthCategory", "dataProduct"): Case(
        ("EHRS", "DIOH"),
        lambda d: d.health_category,
        (f"{HDEU}/healthcategories/EHRS", f"{HDEU}/healthcategories/DIOH"),
    ),
    ("healthTheme", "dataProduct"): Case(
        ("climate_health", "blood_infections"),
        lambda d: d.health_theme,
        (f"{HDEU}/health-theme/CLIMATE_HEALTH", f"{HDEU}/health-theme/BLOOD_INFECTIONS"),
    ),
    ("isReferencedBy", "dataProduct"): Case(
        ("https://ref.example.org/1", "https://ref.example.org/2"),
        lambda d: d.is_referenced_by,
        ("https://ref.example.org/1", "https://ref.example.org/2"),
    ),
    ("issued", "dataProduct"): single("2001-01-01", lambda d: d.issued, date(2001, 1, 1)),
    ("language", "dataProduct"): Case(
        ("BUL", "DAN"), lambda d: d.language, (f"{EU}/language/BUL", f"{EU}/language/DAN")
    ),
    ("publishingFrequency", "dataProduct"): single(
        "12HRS", lambda d: d.accrual_periodicity, f"{EU}/frequency/12HRS"
    ),
    ("maxTypicalAge", "dataProduct"): single(99.0, lambda d: d.max_typical_age, 99),
    ("minTypicalAge", "dataProduct"): single(18.0, lambda d: d.min_typical_age, 18),
    ("numberOfRecords", "dataProduct"): single(5000.0, lambda d: d.number_of_records, 5000),
    ("numberOfUniqueIndividuals", "dataProduct"): single(
        400.0, lambda d: d.number_of_unique_individuals, 400
    ),
    ("populationCoverage", "dataProduct"): single("Population", lambda d: d.population_coverage),
    ("spatialCoverage", "dataProduct"): Case(
        ("BEL", "https://lieu.example.org"),
        lambda d: d.spatial,
        (f"{EU}/country/BEL", "https://lieu.example.org"),
    ),
    ("temporalCoverageStart", "dataProduct"): single(
        "2002-02-02", lambda d: d.temporal.start_date, date(2002, 2, 2)
    ),
    ("temporalCoverageEnd", "dataProduct"): single(
        "2003-03-03", lambda d: d.temporal.end_date, date(2003, 3, 3)
    ),
    ("applicableLegislation", "dataProduct"): Case(
        ("COMMISSION IMPLEMENTING REGULATION (EU) 2023/138",),
        lambda d: d.applicable_legislation,
        ("https://eur-lex.europa.eu/eli/reg_impl/2023/138/oj",),
    ),
    ("legalBasis", "dataProduct"): Case(
        ("eu-gdpr:A6-1-a", "eu-gdpr:A6-1-c"),
        lambda d: d.legal_basis,
        (
            "https://w3id.org/dpv/legal/eu/gdpr#A6-1-a",
            "https://w3id.org/dpv/legal/eu/gdpr#A6-1-c",
        ),
    ),
    ("personalData", "dataProduct"): Case(
        ("BirthPlace", "EmailAddress"),
        lambda d: d.personal_data,
        ("https://w3id.org/dpv/dpv-pd#BirthPlace", "https://w3id.org/dpv/dpv-pd#EmailAddress"),
    ),
    ("purpose", "dataProduct"): single("Finalité", lambda d: d.purpose),
    ("retentionPeriodStart", "dataProduct"): single(
        "2004-04-04", lambda d: d.retention_period.start_date, date(2004, 4, 4)
    ),
    ("retentionPeriodEnd", "dataProduct"): single(
        "2005-05-05", lambda d: d.retention_period.end_date, date(2005, 5, 5)
    ),
    ("coding", "dataProduct"): Case(
        ("LOINC", "ICD-10"),
        lambda d: d.coding_system,
        (f"{HDEU}/coding-system/LOINC", f"{HDEU}/coding-system/ICD-10"),
    ),
    ("provenance", "dataProduct"): single("Provenance", lambda d: d.provenance),
    ("referenceSpecification", "dataProduct"): Case(
        ("OMOP-CDM-5.4", "HL7v2"),
        lambda d: d.conforms_to,
        (f"{HDEU}/standard/OMOP-CDM", f"{HDEU}/standard/HL7"),
    ),
    ("accessRights", "dataProduct"): single(
        "RESTRICTED", lambda d: d.access_rights, f"{EU}/access-right/RESTRICTED"
    ),
    ("license", "dataProduct"): single("https://licence.example.org", lambda d: d.license),
    ("contactPointName", "dataProduct"): single("Contact", lambda d: d.contact_point.name),
    ("contactPointEmail", "dataProduct"): single(
        "contact@example.org", lambda d: d.contact_point.email
    ),
    ("contactPointUrl", "dataProduct"): single(
        "https://contact.example.org", lambda d: d.contact_point.url
    ),
    ("creatorName", "dataProduct"): single("Créateur", lambda d: d.creator.name),
    ("creatorEmail", "dataProduct"): single("createur@example.org", lambda d: d.creator.mbox),
    ("creatorHomepage", "dataProduct"): single(
        "https://createur.example.org", lambda d: d.creator.homepage
    ),
    ("publisherName", "dataProduct"): single("Éditeur", lambda d: d.publisher.name),
    ("publisherEmail", "dataProduct"): single("editeur@example.org", lambda d: d.publisher.mbox),
    ("publisherHomepage", "dataProduct"): single(
        "https://editeur.example.org", lambda d: d.publisher.homepage
    ),
    ("publisherNote", "dataProduct"): single("Note", lambda d: d.publisher.publisher_note),
    ("publisherType", "dataProduct"): single(
        "Biobank", lambda d: d.publisher.publisher_type, f"{HDEU}/publisher-type/biobank"
    ),
    ("hdabName", "dataProduct"): single("Organisme", lambda d: d.hdab.name),
    ("hdabEmail", "dataProduct"): single("hdab@example.org", lambda d: d.hdab.mbox),
    ("hdabHomepage", "dataProduct"): single("https://hdab.example.org", lambda d: d.hdab.homepage),
    ("accessUrl", "dataset"): single(
        "https://acces.example.org", lambda d: d.distributions[0].access_url
    ),
    ("downloadUrl", "dataset"): single(
        "https://telechargement.example.org", lambda d: d.distributions[0].download_url
    ),
    ("distributionFormat", "dataset"): single(
        "7Z", lambda d: d.distributions[0].format_uri, f"{EU}/file-type/7Z"
    ),
    ("distributionStatus", "dataset"): single(
        "WITHDRAWN",
        lambda d: d.distributions[0].status_uri,
        f"{EU}/distribution-status/WITHDRAWN",
    ),
}

# Le reader traduit ses codes pays, mais la définition ne nomme pas de vocabulaire, qui
# limiterait la saisie dans DataHub : toute URI y est aussi acceptée.
TRANSLATED_WITHOUT_A_DECLARED_VOCABULARY = {"spatialCoverage"}


@pytest.fixture(scope="module")
def dataset() -> HealthDataset:
    ctx = build_context()
    entities = {
        "dataProduct": ctx.source.data_product(DATAPRODUCT_URN),
        "dataset": ctx.source.asset(ASSET_URN),
    }
    for (name, entity_type), case in CASES.items():
        entities[entity_type].set_sp(name, *case.entered)
    return read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)


def test_every_definition_is_covered_on_each_of_its_entities():
    assert set(CASES) == {
        (definition.name, entity_type)
        for definition in sp_definitions.definitions()
        for entity_type in definition.entity_types
    }


def test_expected_values_are_all_different():
    """Sinon, deux champs échangés passeraient inaperçus."""

    expected = [case.expected for case in CASES.values()]
    assert len(set(expected)) == len(expected)


@pytest.mark.parametrize("key", CASES, ids=" sur ".join)
def test_value_reaches_its_pivot_field(dataset, key):
    case = CASES[key]

    assert case.field(dataset) == case.expected


def _values(case: Case, dataset: HealthDataset) -> tuple:
    read = case.field(dataset)
    return read if isinstance(read, tuple) else (read,)


WITH_VOCABULARY = {d.name: d.vocabulary for d in sp_definitions.definitions() if d.vocabulary}


@pytest.mark.parametrize("key", [k for k in CASES if k[0] in WITH_VOCABULARY], ids=" sur ".join)
def test_reader_and_definition_name_the_same_vocabulary(dataset, key):
    """`SpReader` suit la définition, mais les SP qui ont leur propre règle, comme
    `coding`, nomment leur vocabulaire dans le reader."""

    case = CASES[key]
    vocabulary = vocabularies.load(WITH_VOCABULARY[key[0]])

    assert _values(case, dataset) == tuple(vocabulary.resolve(str(c)) for c in case.entered)


def test_only_known_properties_are_translated_without_a_declared_vocabulary(dataset):
    texts = {
        d.name
        for d in sp_definitions.definitions()
        if d.vocabulary is None and d.type in ("string", "rich_text")
    }
    translated = {
        name
        for (name, _), case in CASES.items()
        if name in texts and _values(case, dataset) != case.entered
    }

    assert translated == TRANSLATED_WITHOUT_A_DECLARED_VOCABULARY
