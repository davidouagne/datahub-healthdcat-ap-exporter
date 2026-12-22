"""Jeu du modèle pivot dont toutes les propriétés sont renseignées, exporté dans les
trois profils de la Release 8 pour le validateur officiel (#222).

Les exports de référence, tirés du seed du contrôle Docker, n'ont qu'un profil ;
ceux-ci couvrent le reste du mapping. Après un changement voulu du mapping :

    uv run python -m tests.fixtures.full_dataset
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

from rdflib import Graph

from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.mapping.dataset import dataset_to_graph
from dh_healthdcat.model import (
    Agent,
    Column,
    ContactPoint,
    Distribution,
    HealthDataset,
    PeriodOfTime,
    Table,
)

EXPORT_DIR = Path(__file__).parents[1] / "integration" / "conformance" / "exports"
ACCESS_RIGHTS = ("PUBLIC", "RESTRICTED", "NON_PUBLIC")

_LEGISLATION = (
    v.load("ApplicableRegulations").resolve("COMMISSION IMPLEMENTING REGULATION (EU) 2023/138"),
)
_CREATED = datetime(2024, 1, 1, tzinfo=UTC)
_MODIFIED = datetime(2024, 6, 1, tzinfo=UTC)


def _distribution(name: str, *, is_sample: bool) -> Distribution:
    return Distribution(
        node_id=name,
        title=f"{name}.csv",
        is_sample=is_sample,
        description="Fichier CSV",
        access_url=f"https://data.example.org/{name}",
        download_url=f"https://data.example.org/{name}.csv",
        format_uri=v.load("FileType").resolve("CSV"),
        media_type_uri="http://www.iana.org/assignments/media-types/text/csv",
        byte_size=123456,
        rights="https://example.org/licence",
        license="https://example.org/licence",
        status_uri=v.DISTRIBUTION_STATUS.resolve("COMPLETED"),
        issued=_CREATED,
        modified=_MODIFIED,
        applicable_legislation=_LEGISLATION,
        table=Table(
            title=name,
            columns=(
                Column("id", "Identifiant", "string", is_primary_key=True),
                Column("sexe", None, "string"),  # sans description : son nom la remplace
                Column(
                    "[version=2.0].[type=struct].[type=struct].adresse.[type=string].ville",
                    "Ville de résidence",
                    "string",
                    title="adresse.ville",
                ),
            ),
        ),
        source_urn=f"urn:li:dataset:(urn:li:dataPlatform:s3,{name},PROD)",
    )


def full_dataset(access_right: str) -> HealthDataset:
    dataset_id = f"complet-{access_right.lower()}"
    return HealthDataset(
        source_urn=f"urn:li:dataProduct:{dataset_id}",
        dataset_id=dataset_id,
        identifier=f"https://example.org/dataset/{dataset_id}",
        title="Jeu complet",
        description="Toutes les propriétés du modèle pivot sont renseignées.",
        acronym="JC",
        keywords=("exemple",),
        theme=(v.DATA_THEME_HEALTH,),
        dataset_type=v.DATASET_TYPE.resolve("PERSONAL_DATA"),
        dataset_type_label=v.DATASET_TYPE.label("PERSONAL_DATA"),
        access_rights=v.ACCESS_RIGHTS.resolve(access_right),
        applicable_legislation=_LEGISLATION,
        language=(v.load("PublicationsEuropAuthorityLanguage").resolve("FRA"),),
        publisher=Agent(
            name="Établissement exemple",
            homepage="https://example.org",
            mbox="contact@example.org",
            publisher_type=v.load("PublisherType").resolve("Hospital or Healthcare System"),
            publisher_note="Entrepôt de données de santé",
        ),
        creator=Agent("Équipe exemple", "https://equipe.example.org", "equipe@example.org"),
        contact_point=ContactPoint("Contact", "aide@example.org", "https://aide.example.org"),
        hdab=Agent("Organisme exemple", "https://hdab.example.org", "hdab@example.org"),
        provenance="Dossier patient informatisé",
        purpose="Recherche",
        legal_basis=(v.load("LegalBasis").resolve("eu-gdpr:A9-2-j"),),
        personal_data=(v.load("PersonalData").resolve("Age"),),
        health_category=(v.load("HealthCategories").resolve("HRAD"),),
        health_theme=(v.load("HealthTheme").resolve("health_systems"),),
        spatial=(v.COUNTRY.resolve("FRA"),),
        number_of_records=1000,
        number_of_unique_individuals=100,
        min_typical_age=18,
        max_typical_age=99,
        population_coverage="Adultes hospitalisés",
        retention_period=PeriodOfTime(date(2024, 1, 1), date(2034, 1, 1), "Dix ans"),
        coding_system=(v.CODING_SYSTEM.resolve("SNOMED-CT"),),
        code_values=(v.CODING_SYSTEM.code_values["CIP13"],),
        issued=date(2024, 1, 15),
        modified=_MODIFIED,
        temporal=PeriodOfTime(date(2015, 1, 1), date(2023, 12, 31), "Période de collecte"),
        accrual_periodicity=v.load("Frequency").resolve("DAILY"),
        conforms_to=(v.load("ReferenceSpecification").resolve("HL7-FHIR-R4"),),
        license="https://example.org/licence",
        is_referenced_by=("https://doi.org/10.1234/abcd",),
        landing_page="https://example.org/jeu",
        pages=("https://example.org/jeu/documentation",),
        parent_iri="https://example.org/dataset/parent",
        distributions=(_distribution("patients", is_sample=False),),
        samples=(_distribution("patients_echantillon", is_sample=True),),
    )


def export_path(access_right: str) -> Path:
    return EXPORT_DIR / f"complet-{access_right.lower()}.ttl"


def export(access_right: str) -> Graph:
    return dataset_to_graph(full_dataset(access_right))


if __name__ == "__main__":
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    for right in ACCESS_RIGHTS:
        export_path(right).write_text(export(right).serialize(format="turtle"), encoding="utf-8")
