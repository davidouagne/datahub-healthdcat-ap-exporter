"""Double minimal de DataHub : un DataProduct entièrement renseigné, deux
assets (une distribution, un échantillon), publisher et HDAB portés par des
structured properties plates sur le DataProduct lui-même (pas de CorpGroup —
voir reader/agents.py pour pourquoi).

Les aspects sont faits avec les classes du client `acryl-datahub`, comme ceux que
rend `get_entity_semityped()` : un attribut faux, ou renommé dans une version du
client, fait échouer les tests (#287). Le constructeur de ces classes refuse un
attribut inconnu, mais pas l'affectation : modifier un aspect par `_set`.

Fixture partagée par les tests qui lisent DataHub : reader, pipeline, push et CLI.
Un test adapte ce catalogue par `ctx.source.data_product()` et `ctx.source.asset(urn)`,
qui parlent de SP, d'assets et de liens : la forme des aspects DataHub ne sort pas
de ce module (#256).
Pas de réseau, pas d'instance DataHub : conforme à P0-1/G3 (le mapping doit
être testable hors ligne).
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from importlib.metadata import version
from types import SimpleNamespace
from typing import Any

from datahub.metadata import schema_classes as dh

from dh_healthdcat import sp, sp_definitions
from dh_healthdcat.reader.graph import PropertyDefinition, ReadContext

DATAPRODUCT_URN = "urn:li:dataProduct:b78435bfad26dab4c11e6e41c2a72b53"
# URI de base de l'adoptant fictif (ADR-0005 §4 : jamais de valeur par défaut).
BASE_URI = "https://example.org"
ASSET_URN = "urn:li:dataset:(urn:li:dataPlatform:s3,sharing_layer_Patient.ndjson,PROD)"
SAMPLE_URN = "urn:li:dataset:(urn:li:dataPlatform:s3,sharing_layer_Patient_sample.ndjson,PROD)"

# Volontairement absente des définitions canoniques, pour vérifier la détection de dérive
# (reader/assigned_properties.py::check_assigned_properties).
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


# Le client 1.7.0 ne connaît ni l'aspect `dataProducts` ni `parentDataProduct` ; un
# client plus récent, si : là, leur absence doit faire échouer les tests.
_CLIENT_1_7 = version("acryl-datahub").startswith("1.7.")

_STAMP = dh.AuditStampClass(time=0, actor="urn:li:corpuser:test")


def _set(aspect: Any, **values: Any) -> None:
    """Modifie des attributs d'un aspect, à condition que sa classe les déclare."""

    for name, value in values.items():
        assert hasattr(type(aspect), name), f"{type(aspect).__name__} n'a pas d'attribut {name!r}"
        setattr(aspect, name, value)


def _entity(*aspects: Any) -> dict[str, Any]:
    """Aspects d'une entité, sous le nom que leur donne le client."""

    return {aspect.get_aspect_name(): aspect for aspect in aspects}


def _sp(name: str, *values: str | float) -> dh.StructuredPropertyValueAssignmentClass:
    return dh.StructuredPropertyValueAssignmentClass(
        propertyUrn=f"urn:li:structuredProperty:{name}", values=list(values)
    )


def _tags(*urns: str) -> dh.GlobalTagsClass:
    return dh.GlobalTagsClass(tags=[dh.TagAssociationClass(tag=urn) for urn in urns])


def _association(urn: str) -> dh.DataProductAssociationClass:
    return dh.DataProductAssociationClass(destinationUrn=urn, outputPort=False)


def _member_of(*dataproduct_urns: str) -> dict[str, Any]:
    """Aspect asset `dataProducts` (serveur 1.8+) : DataProducts dont l'asset est membre."""

    associations = [_association(urn) for urn in dataproduct_urns]
    if _CLIENT_1_7:
        return {"dataProducts": SimpleNamespace(dataProducts=associations)}
    return _entity(dh.DataProductsClass(dataProducts=associations))


def _column(path: str, description: str | None, *, key: bool = False) -> dh.SchemaFieldClass:
    return dh.SchemaFieldClass(
        fieldPath=path,
        type=dh.SchemaFieldDataTypeClass(type=dh.StringTypeClass()),
        nativeDataType="string",
        description=description,
        isPartOfKey=key,
    )


def _schema(*columns: dh.SchemaFieldClass) -> dh.SchemaMetadataClass:
    return dh.SchemaMetadataClass(
        schemaName="test",
        platform="urn:li:dataPlatform:s3",
        version=0,
        hash="",
        platformSchema=dh.OtherSchemaClass(rawSchema=""),
        fields=list(columns),
    )


def _entities() -> dict[str, dict[str, Any]]:
    return {
        DATAPRODUCT_URN: _entity(
            dh.DataProductPropertiesClass(
                name="Venues et sejours des patients",
                description="Enregistrements de venues et sejours.",
                assets=[_association(ASSET_URN), _association(SAMPLE_URN)],
            ),
            dh.OwnershipClass(
                owners=[
                    dh.OwnerClass(
                        owner="urn:li:corpuser:antoine.sansegundo", type="TECHNICAL_OWNER"
                    )
                ]
            ),
            _tags("urn:li:tag:aphp:access"),
            dh.DomainsClass(domains=["urn:li:domain:9306fe49bb1f70f491a712ff19b8d972"]),
            dh.StructuredPropertiesClass(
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
        ),
        ASSET_URN: {
            **_entity(
                dh.DatasetPropertiesClass(
                    name="Patient.ndjson", description="Ressources FHIR Patient"
                ),
                _schema(
                    _column("id", "Identifiant", key=True),
                    _column("gender", "Sexe"),
                ),
                _tags(),
                dh.StructuredPropertiesClass(
                    properties=[
                        _sp(
                            "healthdcatap.accessUrl",
                            "https://s3.aphp.fr/sharing-layer/Patient.ndjson",
                        ),
                        _sp("healthdcatap.distributionFormat", "JSON"),
                        _sp("healthdcatap.distributionStatus", "COMPLETED"),
                    ]
                ),
            ),
            **_member_of(DATAPRODUCT_URN),
        },
        SAMPLE_URN: {
            **_entity(
                dh.DatasetPropertiesClass(
                    name="Patient_sample.ndjson", description="Echantillon FHIR Patient"
                ),
                _schema(),
                _tags("urn:li:tag:dcat:sample"),
                dh.StructuredPropertiesClass(
                    properties=[
                        _sp(
                            "healthdcatap.accessUrl",
                            "https://s3.aphp.fr/sharing-layer/Patient_sample.ndjson",
                        ),
                        _sp("healthdcatap.distributionFormat", "JSON"),
                    ]
                ),
            ),
            **_member_of(DATAPRODUCT_URN),
        },
        UNREADABLE_DATAPRODUCT_URN: {},
        NONCONFORMING_DATAPRODUCT_URN: _entity(
            dh.DataProductPropertiesClass(
                name="DataProduct en cours de peuplement",
                description="Squelette sans propriétés HealthDCAT-AP renseignées.",
                assets=[],
            ),
        ),
    }


def _profile(size: int) -> dh.DatasetProfileClass:
    return dh.DatasetProfileClass(timestampMillis=0, sizeInBytes=size)


# Profil (aspect timeseries datasetProfile) : renseigné uniquement pour
# ASSET_URN (la distribution), pas SAMPLE_URN — un adms:sample n'exige pas
# dcat:byteSize, inutile de lui en fournir un pour que les tests restent
# significatifs sur ce point.
_PROFILES = {ASSET_URN: _profile(123456)}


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

    def _put(self, aspect: Any) -> None:
        """Ajoute ou remplace un aspect."""

        self._aspects.update(_entity(aspect))

    def set_removed(self, removed: bool) -> None:
        """Supprime l'entité (suppression logique) ; False : la restaure, l'aspect reste présent."""

        self._put(dh.StatusClass(removed=removed))

    @property
    def aspect_names(self) -> list[str]:
        return sorted(self._aspects)

    def remove_aspect(self, name: str) -> None:
        """L'entité n'a pas cet aspect."""

        self._aspects.pop(name, None)

    def clear_sps(self) -> None:
        self._put(dh.StructuredPropertiesClass(properties=[]))

    def set_sp(self, name: str, *values: str | float) -> None:
        """Remplace les valeurs de la SP de nom local `name` ; sans valeur, la retire."""

        self.assign(sp.qualified(name), *values)

    def assign(self, qualified_name: str, *values: str | float) -> None:
        """Comme `set_sp`, pour une SP de n'importe quel préfixe."""

        assignment = _sp(qualified_name, *values)
        properties = self._aspects["structuredProperties"].properties
        properties[:] = [p for p in properties if p.propertyUrn != assignment.propertyUrn]
        if values:
            properties.append(assignment)


class _PropertiesWithoutParent(dh.DataProductPropertiesClass):
    """`dataProductProperties` tel que le client 1.7.0 le déclare."""

    parentDataProduct = property()  # sans lecture : AttributeError, comme un attribut absent


class FakeDataProduct(_FakeEntity):
    @property
    def _properties(self) -> Any:
        return self._aspects["dataProductProperties"]

    def set_title(self, title: str) -> None:
        _set(self._properties, name=title)

    def set_description(self, description: str | None) -> None:
        _set(self._properties, description=description)

    def set_documentation(self, *, external_url: str | None, links: list[str]) -> None:
        _set(self._properties, externalUrl=external_url)
        self._put(
            dh.InstitutionalMemoryClass(
                elements=[
                    dh.InstitutionalMemoryMetadataClass(
                        url=url, description="doc", createStamp=_STAMP
                    )
                    for url in links
                ]
            )
        )

    def set_tags(self, *urns: str) -> None:
        self._put(_tags(*urns))

    def set_glossary_terms(self, *urns: str) -> None:
        self._put(
            dh.GlossaryTermsClass(
                terms=[dh.GlossaryTermAssociationClass(urn=urn) for urn in urns], auditStamp=_STAMP
            )
        )

    def set_parent(self, urn: str | None) -> None:
        if _CLIENT_1_7:
            self._properties.parentDataProduct = urn
        else:
            _set(self._properties, parentDataProduct=urn)

    def remove_parent_attribute(self) -> None:
        """Attribut `parentDataProduct` absent, comme avec le client 1.7.0."""

        self._properties.__class__ = _PropertiesWithoutParent

    @property
    def has_parent_attribute(self) -> bool:
        return hasattr(self._properties, "parentDataProduct")

    def add_asset(self, urn: str) -> None:
        self._properties.assets.append(_association(urn))

    def set_output_ports(self, *urns: str) -> None:
        """Ces assets, et eux seuls, sont des output ports."""

        for association in self._properties.assets:
            _set(association, outputPort=association.destinationUrn in urns)

    def replace_asset(self, old_urn: str, new_urn: str) -> None:
        for association in self._properties.assets:
            if association.destinationUrn == old_urn:
                _set(association, destinationUrn=new_urn)


class FakeAsset(_FakeEntity):
    @property
    def _properties(self) -> Any:
        return self._aspects["datasetProperties"]

    @property
    def _edited_properties(self) -> Any:
        """Propriétés saisies dans l'interface DataHub, vides au départ."""

        aspect_class = dh.EditableDatasetPropertiesClass
        return self._aspects.setdefault(aspect_class.get_aspect_name(), aspect_class())

    def set_title(self, title: str) -> None:
        _set(self._properties, name=title)

    def set_edited_title(self, title: str | None) -> None:
        """Titre saisi dans l'interface."""

        _set(self._edited_properties, name=title)

    def set_external_url(self, url: str) -> None:
        _set(self._properties, externalUrl=url)

    def set_descriptions(self, *, ingested: str | None, edited: str | None) -> None:
        """Description de l'ingestion, et celle saisie dans l'interface."""

        _set(self._properties, description=ingested)
        _set(self._edited_properties, description=edited)

    def set_created(self, millis: int) -> None:
        _set(self._properties, created=dh.TimeStampClass(time=millis))

    def set_last_modified(self, millis: int) -> None:
        _set(self._properties, lastModified=dh.TimeStampClass(time=millis))

    def set_deprecated(self, deprecated: bool) -> None:
        """Déprécie l'asset ; False : dépréciation annulée, l'aspect reste présent."""

        self._put(dh.DeprecationClass(deprecated=deprecated, note="", actor=_STAMP.actor))

    def set_columns(
        self,
        ingested: dict[str, str | None],
        edited: list[tuple[str, str | None]] | None = None,
        *,
        keys: Mapping[str, bool] | None = None,
    ) -> None:
        """Colonnes et leur description : celle de l'ingestion, puis celles saisies dans
        l'interface (None : aspect absent). `keys` : colonnes qui font partie de la clé."""

        is_key = keys or {}
        self._put(
            _schema(*(_column(p, text, key=is_key.get(p, False)) for p, text in ingested.items()))
        )
        if edited is not None:
            self.set_edited_columns(edited)

    def set_edited_columns(self, edited: list[tuple[str, str | None]]) -> None:
        """Descriptions de colonnes saisies dans l'interface."""

        self._put(
            dh.EditableSchemaMetadataClass(
                editableSchemaFieldInfo=[
                    dh.EditableSchemaFieldInfoClass(fieldPath=path, description=text)
                    for path, text in edited
                ]
            )
        )

    def set_primary_key(self, *paths: str) -> None:
        """Clé primaire déclarée par la source, au niveau du schéma."""

        _set(self._aspects["schemaMetadata"], primaryKeys=list(paths))

    def set_edited_primary_key(self, *paths: str) -> None:
        """Clé primaire saisie dans DataHub, faute de clé déclarée par la source."""

        if _CLIENT_1_7:  # classe absente avant le client 1.7.0.20
            self._aspects["editablePrimaryKeys"] = SimpleNamespace(primaryKeys=list(paths))
        else:
            self._put(dh.EditablePrimaryKeysClass(primaryKeys=list(paths)))

    def add_column(
        self, path: str, description: str | None = "Ajoutée", *, key: bool = False
    ) -> None:
        """Ajoute une colonne, même si ce chemin existe déjà."""

        self._aspects["schemaMetadata"].fields.append(_column(path, description, key=key))

    def add_membership(self, dataproduct_urn: str) -> None:
        """L'aspect `dataProducts` de l'asset cite aussi ce DataProduct."""

        self._aspects["dataProducts"].dataProducts.append(_association(dataproduct_urn))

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
        # Réponse de la recherche, dans l'ordre où DataHub la rendrait.
        self.search_results: list[str] = list(ALL_DATAPRODUCT_URNS)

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

    def rename_data_product(self, new_urn: str) -> None:
        self._entities[new_urn] = self._entities.pop(DATAPRODUCT_URN)

    def rename_asset(self, old_urn: str, new_urn: str) -> FakeAsset:
        """Donne un autre URN à un asset du DataProduct valide."""

        self._entities[new_urn] = self._entities.pop(old_urn)
        self.data_product().replace_asset(old_urn, new_urn)
        return self.asset(new_urn)

    def set_size(self, size: int, urn: str = ASSET_URN) -> None:
        """Taille en octets du profil de l'asset."""

        self._profiles[urn] = _profile(size)

    def get_entity_semityped(self, urn: str, aspects: list[str] | None = None) -> dict:
        """Comme DataHub, ne renvoie que les aspects demandés : un aspect lu
        par le reader mais absent de `ASPECTS_READ` est donc invisible ici et
        fait échouer les tests (#142)."""

        assert aspects, "ReadContext doit demander une liste d'aspects explicite"
        self.get_entity_semityped_calls.append(urn)
        self.requested_aspects[urn] = list(aspects)
        entity = self._entities.get(urn, {})  # comme DataHub, même si l'entité n'existe pas
        return _RequestedAspects(
            {name: value for name, value in entity.items() if name in aspects}, aspects
        )

    def get_urns_by_filter(self, *, entity_types=None, extra_or_filters=None, **kwargs):
        self.last_extra_or_filters = extra_or_filters
        if entity_types == ["dataProduct"]:
            return list(self.search_results)
        return []

    def get_config(self) -> dict:
        if isinstance(self.config, Exception):
            raise self.config
        return self.config

    def get_latest_timeseries_value(self, entity_urn, aspect_type, filter_criteria_map):
        return self._profiles.get(entity_urn)


def build_context() -> ReadContext:
    ctx = ReadContext(source=FakeGraph())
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


def redefine(
    ctx: ReadContext, name: str, *, cardinality: str | None = None, value_type: str | None = None
) -> None:
    """La SP de nom local `name`, définie autrement sur le serveur."""

    definition = ctx.property_definitions[sp.qualified(name)]
    if cardinality is not None:
        definition.cardinality = cardinality
    if value_type is not None:
        definition.value_type = f"urn:li:dataType:datahub.{value_type}"


def declare(ctx: ReadContext, qualified_name: str) -> None:
    """SP que le serveur définit, mais pas le projet."""

    ctx.property_definitions[qualified_name] = PropertyDefinition(
        qualified_name=qualified_name,
        urn=f"urn:li:structuredProperty:{qualified_name}",
        value_type="urn:li:dataType:datahub.string",
        cardinality="SINGLE",
    )
