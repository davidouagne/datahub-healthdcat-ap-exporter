"""Modèle pivot entre la lecture DataHub (``reader/``) et la traduction RDF (``mapping/``).

Ces dataclasses ne connaissent ni DataHub ni RDF : elles portent uniquement les
valeurs déjà résolues (URIs de vocabulaire contrôlé incluses). C'est ce qui les
rend testables sans instance DataHub et sans réseau (voir tests/fixtures/).

Toute valeur `Optional` correspond à un champ HealthDCAT-AP non exigé ou
non renseigné dans DataHub — c'est au mapping de décider si son absence est
tolérable (docs/mapping.md) et de le
signaler via `ValidationIssue`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import StrEnum
from typing import Self


@dataclass(frozen=True, slots=True)
class PeriodOfTime:
    """dct:PeriodOfTime — dcat:startDate / dcat:endDate."""

    start_date: date | None = None
    end_date: date | None = None
    note: str | None = None  # rdfs:comment, ex. healthdcatap:retentionPeriod


@dataclass(frozen=True, slots=True)
class ContactPoint:
    """dcat:contactPoint — vcard:Kind."""

    name: str | None = None
    email: str | None = None  # sans le préfixe "mailto:"
    url: str | None = None


@dataclass(frozen=True, slots=True)
class Agent:
    """foaf:Agent — sert pour dct:publisher, dct:creator et healthdcatap:hdab.

    Les champs `publisher_type` / `publisher_note` ne s'appliquent qu'au rôle
    `dct:publisher` (:HealthPublisherAgent_Shape). Le mapping les ignore
    silencieusement pour les autres rôles.
    """

    name: str
    homepage: str
    mbox: str  # adresse e-mail, sans le préfixe "mailto:"
    publisher_type: str | None = None  # URI d'autorité
    publisher_note: str | None = None


@dataclass(frozen=True, slots=True)
class Column:
    """csvw:Column."""

    name: str  # `fieldPath` DataHub brut, unique dans la table
    description: str | None
    datatype: str  # ex. "string", "integer" — vocabulaire csvw
    is_primary_key: bool = False
    title: str | None = None  # nom lisible, pas forcément unique ; à défaut `name`


@dataclass(frozen=True, slots=True)
class Table:
    """csvw:Table — schéma d'une distribution."""

    title: str
    columns: tuple[Column, ...] = ()


@dataclass(frozen=True, slots=True)
class Distribution:
    """dcat:Distribution ou adms:sample selon `is_sample`.

    La Release 8 exige dcat:accessURL et dcatap:applicableLegislation des deux. Sans
    dcat:accessURL, une distribution est une erreur ; un échantillon est omis.
    """

    node_id: str  # UUID stable pour <distribution:{id}> / <sample:{id}>
    title: str
    is_sample: bool
    description: str | None = None
    access_url: str | None = None
    download_url: str | None = None
    format_uri: str | None = None
    media_type_uri: str | None = None
    byte_size: int | None = None
    rights: str | None = None
    license: str | None = None
    status_uri: str | None = None
    issued: datetime | None = None
    modified: datetime | None = None
    applicable_legislation: tuple[str, ...] = ()
    table: Table | None = None
    source_urn: str = ""  # URN DataHub du Dataset source, pour les messages d'erreur
    # DataProducts dont l'asset est membre selon l'aspect `dataProducts` (1.8+),
    # pour signaler un partage hors sélection (#189). Vide sur un serveur 1.7.
    data_products: tuple[str, ...] = ()


class Severity(StrEnum):
    ERROR = "error"  # exclut le jeu : champ exigé absent, définition différente…
    WARNING = "warning"  # champ recommandé absent, élément omis, valeur douteuse


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """Un problème détecté pendant la traduction, avant même l'appel à pyshacl.

    C'est ce qui alimente le rapport lisible exigé par G4 / P0-6 :
    « DataProduct "X", asset "Y" : dct:format manquant → champ DataHub :
    <préfixe SP>distributionFormat ».
    """

    severity: Severity
    dataset_name: str
    dataset_urn: str
    rdf_property: str  # ex. "healthdcatap:healthTheme"
    datahub_field: str  # nom qualifié complet, ex. sp.qualified("healthTheme")
    message: str
    # Asset concerné : son titre, ou son URN si ce n'est pas un Dataset DataHub. None :
    # l'anomalie porte sur le DataProduct.
    asset: str | None = None

    def __str__(self) -> str:
        prefix = "ERREUR" if self.severity is Severity.ERROR else "avertissement"
        asset = f', asset "{self.asset}"' if self.asset else ""
        return (
            f'{prefix}: DataProduct "{self.dataset_name}"{asset} : {self.rdf_property} '
            f"{self.message} → champ DataHub : {self.datahub_field}"
        )


@dataclass(frozen=True, slots=True)
class IssueReport:
    """Où le reader et le mapping consignent les anomalies d'une entité, DataProduct ou
    asset d'un jeu. `issues` est commune à toutes les entités du jeu."""

    dataset_name: str
    dataset_urn: str  # l'entité à corriger : le DataProduct, ou un de ses assets
    issues: list[ValidationIssue]
    asset: str | None = None  # comme `ValidationIssue.asset`

    def about(self, urn: str, asset: str) -> Self:
        """Le même compte rendu, pour un asset du jeu, affiché sous le nom `asset`."""

        return replace(self, dataset_urn=urn, asset=asset)

    def warn(self, rdf_property: str, datahub_field: str, message: str) -> None:
        self.add(Severity.WARNING, rdf_property, datahub_field, message)

    def add(self, severity: Severity, rdf_property: str, datahub_field: str, message: str) -> None:
        self.issues.append(
            ValidationIssue(
                severity=severity,
                dataset_name=self.dataset_name,
                dataset_urn=self.dataset_urn,
                rdf_property=rdf_property,
                datahub_field=datahub_field,
                message=message,
                asset=self.asset,
            )
        )


def has_errors(issues: Iterable[ValidationIssue]) -> bool:
    """Au moins une anomalie est une ERROR."""

    return any(issue.severity is Severity.ERROR for issue in issues)


@dataclass(frozen=True, slots=True)
class HealthDataset:
    """dcat:Dataset — la racine du graphe HealthDCAT-AP pour un DataProduct.

    `reading_issues` porte les anomalies de la lecture : valeurs ignorées ou douteuses, et
    ERROR pour un asset supprimé ou une définition différente sur le serveur. Le mapping
    rend les siennes avec le graphe, et `pipeline.py` réunit le tout dans `issues` de
    chaque outcome : c'est là que se lisent les erreurs du jeu. Le pivot reste
    intentionnellement permissif : un champ exigé peut y manquer.
    """

    # Identité
    source_urn: str  # urn:li:dataProduct:...
    dataset_id: str  # DataProductKey.id, sert à construire dct:identifier
    identifier: str  # dct:identifier complet (xsd:anyURI)
    title: str
    description: str

    # Descriptif
    acronym: str | None = None
    keywords: tuple[str, ...] = ()
    theme: tuple[str, ...] = ()  # dcat:theme, URIs data-theme
    dataset_type: str | None = None  # dct:type, URI, cardinalité SHACL = 1
    dataset_type_label: str | None = None  # skos:prefLabel de dct:type, en français
    access_rights: str | None = None  # dct:accessRights, URI, cardinalité SHACL = 1
    applicable_legislation: tuple[str, ...] = ()
    language: tuple[str, ...] = ()

    # Agents
    publisher: Agent | None = None
    creator: Agent | None = None
    contact_point: ContactPoint | None = None
    hdab: Agent | None = None

    # Contexte réglementaire / méthodologique
    provenance: str | None = None
    purpose: str | None = None
    legal_basis: tuple[str, ...] = ()
    personal_data: tuple[str, ...] = ()

    # Santé
    health_category: tuple[str, ...] = ()
    health_theme: tuple[str, ...] = ()
    spatial: tuple[str, ...] = ()
    number_of_records: int | None = None
    number_of_unique_individuals: int | None = None
    min_typical_age: int | None = None
    max_typical_age: int | None = None
    population_coverage: str | None = None
    retention_period: PeriodOfTime | None = None
    coding_system: tuple[str, ...] = ()
    code_values: tuple[str, ...] = ()  # healthdcatap:hasCodeValues (texte)

    # Temporel / cycle de vie
    issued: date | None = None  # dct:issued — la SP `issued` est un date, émis en xsd:date
    modified: datetime | None = (
        None  # dct:modified — max des dct:modified des distributions (données)
    )
    temporal: PeriodOfTime | None = None
    accrual_periodicity: str | None = None

    # Divers
    conforms_to: tuple[str, ...] = ()
    license: str | None = None
    is_referenced_by: tuple[str, ...] = ()
    landing_page: str | None = None  # dcat:landingPage — dataProductProperties.externalUrl
    pages: tuple[str, ...] = ()  # foaf:page — institutionalMemory.elements[].url
    # dct:relation vers le parent direct, ADR-0006 :
    # IRI stable `{base_uri}/dataset/{id}` du parent (= son dct:identifier).
    parent_iri: str | None = None  # dataProductProperties.parentDataProduct (1.8+)

    # Distributions
    distributions: tuple[Distribution, ...] = ()  # dcat:distribution
    samples: tuple[Distribution, ...] = ()  # adms:sample

    reading_issues: tuple[ValidationIssue, ...] = ()

    @property
    def exported_samples(self) -> tuple[Distribution, ...]:
        """Échantillons émis : sans `dcat:accessURL`, un échantillon est incomplet, donc omis."""

        return tuple(sample for sample in self.samples if sample.access_url)

    @property
    def exported_assets(self) -> tuple[Distribution, ...]:
        """Assets émis : les distributions, puis les échantillons complets."""

        return (*self.distributions, *self.exported_samples)

    @property
    def has_structured_data(self) -> bool:
        """healthdcatap:hasStructuredData — `true` ssi au moins un asset
        émis (distribution ou échantillon) porte un schéma, c.-à-d. une `Table`
        dérivée de `schemaMetadata` par le reader."""

        return any(d.table is not None for d in self.exported_assets)
