"""Double minimal de DataHub : un DataProduct entièrement renseigné, deux
assets (une distribution, un échantillon), publisher et HDAB portés par des
structured properties plates sur le DataProduct lui-même (pas de CorpGroup —
voir reader/agents.py pour pourquoi). Reproduit la forme exacte de
`get_entity_semityped()` avec des `SimpleNamespace` plutôt que les vraies
classes `acryl-datahub` — suffisant puisque le reader n'accède qu'à des
attributs, jamais au typage.

Fixture partagée par les tests qui lisent DataHub : reader, pipeline, push et CLI.
Un test adapte ce catalogue par `ctx.graph.data_product()` et `ctx.graph.asset(urn)`,
qui parlent de SP, d'assets et de liens : la forme des aspects DataHub ne sort pas
de ce module (#256).
Pas de réseau, pas d'instance DataHub : conforme à P0-1/G3 (le mapping doit
être testable hors ligne).
"""

from __future__ import annotations

import copy
from types import SimpleNamespace as NS

from dh_healthdcat import sp, sp_definitions
from dh_healthdcat.reader.graph import PropertyDefinition, ReadContext

DATAPRODUCT_URN = "urn:li:dataProduct:b78435bfad26dab4c11e6e41c2a72b53"
# URI de base de l'adoptant fictif (ADR-0005 §4 : jamais de valeur par défaut).
BASE_URI = "https://example.org"
ASSET_URN = "urn:li:dataset:(urn:li:dataPlatform:s3,sharing_layer_Patient.ndjson,PROD)"
SAMPLE_URN = "urn:li:dataset:(urn:li:dataPlatform:s3,sharing_layer_Patient_sample.ndjson,PROD)"

# Volontairement absente des définitions canoniques, pour vérifier la détection de dérive
# (reader/dataproduct.py::_warn_undeclared_properties).
UNDECLARED_PROPERTY = "healthdcatap.oldRemovedProperty"

# Illisible : pas de dataProductProperties.name côté DataHub (DataProduct
# invalide ou introuvable, reader/dataproduct.py:114-115 lève ValueError).
# Sert à exercer l'outcome "Unreadable" du pipeline (spec-feature-export-pipeline.md).
UNREADABLE_DATAPRODUCT_URN = "urn:li:dataProduct:unreadable"

# Lisible mais non conforme SHACL : dataProductProperties minimal (nom +
# description), aucune structured property, aucun asset. map_dataset()
# journalise une ERROR pour chaque champ exigé absent (dct:accessRights,
# dcatap:applicableLegislation, healthdcatap:hdab, dcat:distribution...) et
# validate_graph() renvoie conforms=False. Sert à exercer l'outcome "Rejected".
NONCONFORMING_DATAPRODUCT_URN = "urn:li:dataProduct:nonconforming"

# Ordre : valide, illisible, non conforme — utilisé par FakeGraph.get_urns_by_filter
# pour une sélection non filtrée (mixte, les trois outcomes du pipeline).
ALL_DATAPRODUCT_URNS = [DATAPRODUCT_URN, UNREADABLE_DATAPRODUCT_URN, NONCONFORMING_DATAPRODUCT_URN]


def _sp(name: str, *values: str | float) -> NS:
    return NS(propertyUrn=f"urn:li:structuredProperty:{name}", values=list(values))


def _member_of(*dataproduct_urns: str) -> NS:
    """Aspect asset `dataProducts` (serveur 1.8+) : DataProducts dont l'asset est membre."""

    return NS(dataProducts=[NS(destinationUrn=u, outputPort=False) for u in dataproduct_urns])


def _entities() -> dict[str, dict]:
    return {
        DATAPRODUCT_URN: {
            "dataProductProperties": NS(
                name="Venues et sejours des patients",
                description="Enregistrements de venues et sejours.",
                assets=[
                    NS(destinationUrn=ASSET_URN, outputPort=False),
                    NS(destinationUrn=SAMPLE_URN, outputPort=False),
                ],
                externalUrl=None,
            ),
            "ownership": NS(
                owners=[
                    NS(
                        owner="urn:li:corpuser:antoine.sansegundo",
                        typeUrn=None,
                        type="TECHNICAL_OWNER",
                    )
                ]
            ),
            "globalTags": NS(tags=[NS(tag="urn:li:tag:aphp:access")]),
            "glossaryTerms": NS(terms=[]),
            "domains": NS(domains=["urn:li:domain:9306fe49bb1f70f491a712ff19b8d972"]),
            "structuredProperties": NS(
                properties=[
                    _sp("healthdcatap.datasetType", "PERSONAL_DATA"),
                    _sp("healthdcatap.accessRights", "NON_PUBLIC"),
                    _sp(
                        "healthdcatap.applicableLegislation",
                        "COMMISSION IMPLEMENTING REGULATION (EU) 2023/138",
                    ),
                    _sp("healthdcatap.healthCategory", "HRAD"),
                    _sp("healthdcatap.healthTheme", "health_systems"),
                    _sp("healthdcatap.spatialCoverage", "FRA"),
                    _sp(
                        "healthdcatap.provenance",
                        "Donnees issues du dossier patient informatise ORBIS.",
                    ),
                    _sp(
                        "healthdcatap.purpose",
                        "Recherche et pilotage de l'activite hospitaliere.",
                    ),
                    _sp("healthdcatap.contactPointName", "Coordination EDS"),
                    _sp("healthdcatap.contactPointEmail", "eds-coord@aphp.fr"),
                    _sp("healthdcatap.contactPointUrl", "https://eds.aphp.fr"),
                    _sp("healthdcatap.license", "https://eds.aphp.fr/licence"),
                    _sp("healthdcatap.referenceSpecification", "HL7-FHIR-R4"),
                    # isReferencedBy : DOI nu, DOI préfixé "doi:", et URL complète
                    _sp(
                        "healthdcatap.isReferencedBy",
                        "10.1234/abcd.2019",
                        "doi:10.5555/xyz",
                        "https://hal.science/hal-04",
                    ),
                    _sp(
                        "healthdcatap.numberOfRecords", "1000000000"
                    ),  # string au lieu de number : coercition
                    _sp("healthdcatap.publishingFrequency", "DAILY"),
                    _sp(UNDECLARED_PROPERTY, "x"),
                    # Publisher (structured properties plates sur le DataProduct)
                    _sp(
                        "healthdcatap.publisherName",
                        "Assistance Publique - Hopitaux de Paris",
                    ),
                    _sp("healthdcatap.publisherHomepage", "https://www.aphp.fr"),
                    _sp("healthdcatap.publisherEmail", "eds-contact@aphp.fr"),
                    _sp("healthdcatap.publisherType", "Hospital or Healthcare System"),
                    _sp("healthdcatap.publisherNote", "EDS de l'AP-HP"),
                    # HDAB
                    _sp("healthdcatap.hdabName", "Health Data Hub"),
                    _sp("healthdcatap.hdabHomepage", "https://health-data-hub.fr"),
                    _sp("healthdcatap.hdabEmail", "contact@health-data-hub.fr"),
                ]
            ),
        },
        ASSET_URN: {
            "datasetProperties": NS(
                name="Patient.ndjson",
                description="Ressources FHIR Patient",
                externalUrl=None,
                created=None,
                lastModified=None,
            ),
            "editableDatasetProperties": None,
            "schemaMetadata": NS(
                fields=[
                    NS(
                        fieldPath="id",
                        nativeDataType="string",
                        description="Identifiant",
                        isPartOfKey=True,
                    ),
                    NS(
                        fieldPath="gender",
                        nativeDataType="string",
                        description="Sexe",
                        isPartOfKey=False,
                    ),
                ]
            ),
            "deprecation": None,
            "dataProducts": _member_of(DATAPRODUCT_URN),
            "globalTags": NS(tags=[]),
            "structuredProperties": NS(
                properties=[
                    _sp(
                        "healthdcatap.accessUrl",
                        "https://s3.aphp.fr/sharing-layer/Patient.ndjson",
                    ),
                    _sp("healthdcatap.distributionStatus", "COMPLETED"),
                ]
            ),
        },
        SAMPLE_URN: {
            "datasetProperties": NS(
                name="Patient_sample.ndjson",
                description="Echantillon FHIR Patient",
                externalUrl=None,
                created=None,
                lastModified=None,
            ),
            "editableDatasetProperties": None,
            "schemaMetadata": NS(fields=[]),
            "deprecation": None,
            "dataProducts": _member_of(DATAPRODUCT_URN),
            "globalTags": NS(tags=[NS(tag="urn:li:tag:dcat:sample")]),
            "structuredProperties": NS(
                properties=[
                    _sp(
                        "healthdcatap.accessUrl",
                        "https://s3.aphp.fr/sharing-layer/Patient_sample.ndjson",
                    )
                ]
            ),
        },
        UNREADABLE_DATAPRODUCT_URN: {
            "dataProductProperties": None,
        },
        NONCONFORMING_DATAPRODUCT_URN: {
            "dataProductProperties": NS(
                name="DataProduct en cours de peuplement",
                description="Squelette sans propriétés HealthDCAT-AP renseignées.",
                assets=[],
                externalUrl=None,
            ),
        },
    }


# Profil (aspect timeseries datasetProfile) : renseigné uniquement pour
# ASSET_URN (la distribution), pas SAMPLE_URN — un adms:sample n'exige pas
# dcat:byteSize, inutile de lui en fournir un pour que les tests restent
# significatifs sur ce point.
_PROFILES = {ASSET_URN: NS(sizeInBytes=123456)}


class _RequestedAspects(dict):
    """Entité renvoyée par `FakeGraph` : lire un aspect non demandé lève, même
    si la fixture ne le porte pas — un oubli dans `ASPECTS_READ` est détecté
    dès que le reader *tente* la lecture, pas seulement quand la donnée
    existe."""

    def __init__(self, aspects: dict, requested: list[str]) -> None:
        super().__init__(aspects)
        self._requested = frozenset(requested)

    def get(self, name, default=None, /):
        assert name in self._requested, (
            f"aspect {name!r} lu sans avoir été demandé (ASPECTS_READ, reader/graph.py)"
        )
        return super().get(name, default)


class _FakeEntity:
    """Vue modifiable d'une entité du catalogue de test."""

    def __init__(self, aspects: dict) -> None:
        self._aspects = aspects

    def set_sp(self, name: str, *values: str | float) -> None:
        """Remplace les valeurs de la SP de nom local `name` ; sans valeur, la retire."""

        assignment = _sp(sp.qualified(name), *values)
        properties = self._aspects["structuredProperties"].properties
        properties[:] = [p for p in properties if p.propertyUrn != assignment.propertyUrn]
        if values:
            properties.append(assignment)


class FakeDataProduct(_FakeEntity):
    @property
    def _properties(self) -> NS:
        return self._aspects["dataProductProperties"]

    def set_title(self, title: str) -> None:
        self._properties.name = title

    def set_description(self, description: str | None) -> None:
        self._properties.description = description

    def set_documentation(self, *, external_url: str | None, links: list[str]) -> None:
        self._properties.externalUrl = external_url
        self._aspects["institutionalMemory"] = NS(
            elements=[NS(url=url, description="doc") for url in links]
        )

    def set_tags(self, *urns: str) -> None:
        self._aspects["globalTags"] = NS(tags=[NS(tag=urn) for urn in urns])

    def set_glossary_terms(self, *urns: str) -> None:
        self._aspects["glossaryTerms"] = NS(terms=[NS(urn=urn) for urn in urns])

    def set_parent(self, urn: str | None) -> None:
        self._properties.parentDataProduct = urn

    @property
    def has_parent_attribute(self) -> bool:
        """Faux tant que `set_parent` n'a pas été appelé, comme avec le client 1.7.0."""

        return hasattr(self._properties, "parentDataProduct")

    def add_asset(self, urn: str) -> None:
        self._properties.assets.append(NS(destinationUrn=urn, outputPort=False))

    def set_output_ports(self, *urns: str) -> None:
        """Ces assets, et eux seuls, sont des output ports."""

        for association in self._properties.assets:
            association.outputPort = association.destinationUrn in urns

    def replace_asset(self, old_urn: str, new_urn: str) -> None:
        for association in self._properties.assets:
            if association.destinationUrn == old_urn:
                association.destinationUrn = new_urn


class FakeAsset(_FakeEntity):
    def _edited_properties(self) -> NS:
        """Propriétés saisies dans l'interface DataHub, vides au départ."""

        if self._aspects["editableDatasetProperties"] is None:
            self._aspects["editableDatasetProperties"] = NS(description=None, name=None)
        return self._aspects["editableDatasetProperties"]

    def set_title(self, title: str) -> None:
        self._aspects["datasetProperties"].name = title

    def set_edited_title(self, title: str | None) -> None:
        """Titre saisi dans l'interface."""

        self._edited_properties().name = title

    def set_external_url(self, url: str) -> None:
        self._aspects["datasetProperties"].externalUrl = url

    def set_descriptions(self, *, ingested: str | None, edited: str | None) -> None:
        """Description de l'ingestion, et celle saisie dans l'interface."""

        self._aspects["datasetProperties"].description = ingested
        self._edited_properties().description = edited

    def set_created(self, millis: int) -> None:
        self._aspects["datasetProperties"].created = NS(time=millis)

    def set_last_modified(self, millis: int) -> None:
        self._aspects["datasetProperties"].lastModified = NS(time=millis)

    def clear_sps(self) -> None:
        self._aspects["structuredProperties"] = NS(properties=[])

    def set_columns(
        self,
        ingested: dict[str, str | None],
        edited: list[tuple[str, str | None]] | None = None,
    ) -> None:
        """Colonnes et leur description : celle de l'ingestion, puis celles saisies dans
        l'interface (None : aspect absent)."""

        self._aspects["schemaMetadata"] = NS(
            fields=[
                NS(fieldPath=path, description=text, nativeDataType="string", isPartOfKey=False)
                for path, text in ingested.items()
            ]
        )
        if edited is not None:
            self._aspects["editableSchemaMetadata"] = NS(
                editableSchemaFieldInfo=[NS(fieldPath=p, description=text) for p, text in edited]
            )

    def add_membership(self, dataproduct_urn: str) -> None:
        """L'aspect `dataProducts` de l'asset cite aussi ce DataProduct."""

        self._aspects["dataProducts"].dataProducts.extend(_member_of(dataproduct_urn).dataProducts)

    def remove_memberships(self) -> None:
        """Aspect `dataProducts` absent, comme sur un serveur 1.7."""

        del self._aspects["dataProducts"]


class FakeGraph:
    """Substitut minimal de `DataHubGraph` : `get_entity_semityped` et
    `get_latest_timeseries_value` sont ce que `ReadContext` utilise.

    `get_entity_semityped_calls` et `last_extra_or_filters` instrumentent le
    double pour tests/unit/test_selection.py : ils permettent de prouver que
    `select_data_product_urns` ne fait plus d'appel par entité (N+1, voir
    docs/specs/feature-tag-filtering.md) et de vérifier quel filtre a
    effectivement été transmis à `get_urns_by_filter`."""

    def __init__(self) -> None:
        self._entities = _entities()
        self._profiles = dict(_PROFILES)
        self.get_entity_semityped_calls: list[str] = []
        self.requested_aspects: dict[str, list[str]] = {}
        # Réponse de /config ; une Exception simule un /config inaccessible.
        self.config: dict | Exception = {
            "versions": {"acryldata/datahub": {"version": "v1.7.0.1"}},
            "datahub": {"serverEnv": "core"},
        }
        self.last_extra_or_filters: object = None

    def data_product(self, urn: str = DATAPRODUCT_URN) -> FakeDataProduct:
        return FakeDataProduct(self._entities[urn])

    def asset(self, urn: str = ASSET_URN) -> FakeAsset:
        return FakeAsset(self._entities[urn])

    def copy_data_product(self, new_urn: str, *, title: str) -> FakeDataProduct:
        """Copie du DataProduct valide, avec les mêmes assets."""

        self._entities[new_urn] = copy.deepcopy(self._entities[DATAPRODUCT_URN])
        data_product = self.data_product(new_urn)
        data_product.set_title(title)
        return data_product

    def copy_asset(self, new_urn: str, *, title: str) -> FakeAsset:
        """Copie de l'asset `ASSET_URN`, à rattacher par `FakeDataProduct.add_asset`."""

        self._entities[new_urn] = copy.deepcopy(self._entities[ASSET_URN])
        asset = self.asset(new_urn)
        asset.set_title(title)
        return asset

    def rename_asset(self, old_urn: str, new_urn: str) -> FakeAsset:
        """Donne un autre URN à un asset du DataProduct valide."""

        self._entities[new_urn] = self._entities.pop(old_urn)
        self.data_product().replace_asset(old_urn, new_urn)
        return self.asset(new_urn)

    def set_size(self, size: int, urn: str = ASSET_URN) -> None:
        """Taille en octets du profil de l'asset."""

        self._profiles[urn] = NS(sizeInBytes=size)

    def add_glossary_term(self, urn: str, label: str) -> None:
        self._entities[urn] = {"glossaryTermInfo": NS(name=label)}

    def get_entity_semityped(self, urn: str, aspects: list[str] | None = None) -> dict:
        """Comme DataHub, ne renvoie que les aspects demandés : un aspect lu
        par le reader mais absent de `ASPECTS_READ` est donc invisible ici et
        fait échouer les tests (#142)."""

        assert aspects, "ReadContext doit demander une liste d'aspects explicite"
        self.get_entity_semityped_calls.append(urn)
        self.requested_aspects[urn] = list(aspects)
        entity = self._entities[urn]
        return _RequestedAspects(
            {name: value for name, value in entity.items() if name in aspects}, aspects
        )

    def get_urns_by_filter(self, *, entity_types=None, extra_or_filters=None, **kwargs):
        self.last_extra_or_filters = extra_or_filters
        if entity_types == ["dataProduct"]:
            return list(ALL_DATAPRODUCT_URNS)
        return []

    def get_config(self) -> dict:
        if isinstance(self.config, Exception):
            raise self.config
        return self.config

    def get_latest_timeseries_value(self, entity_urn, aspect_type, filter_criteria_map):
        return self._profiles.get(entity_urn)


def build_context() -> ReadContext:
    ctx = ReadContext(graph=FakeGraph())
    # Court-circuite StructuredProperties.list() (appel réseau réel) :
    ctx._property_definitions = {
        sp.qualified(definition.name): PropertyDefinition(
            qualified_name=sp.qualified(definition.name),
            urn=f"urn:li:structuredProperty:{sp.qualified(definition.name)}",
            value_type=f"urn:li:dataType:datahub.{definition.type}",
            cardinality=definition.cardinality,
            entity_types=definition.entity_types,
        )
        for definition in sp_definitions.definitions()
    }
    return ctx
