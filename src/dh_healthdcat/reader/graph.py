"""Contexte de lecture DataHub : connexion + caches.

`ReadContext` porte tout ce que le reader interroge à répétition pendant un
export :

- `get_entity(urn)` mémoïse `DataHubGraph.get_entity_semityped()`, limité aux
  aspects que le reader lit (`ASPECTS_READ`) — un export
  relit le même asset pour chaque DataProduct qui le cite (P0-1).
- `property_definitions` résout une seule fois, au démarrage, toutes les
  définitions de structured properties via `StructuredProperties.list()`,
  indexées par `qualified_name` (P0-2).
- `get_dataset_profile(urn)` mémoïse `DataHubGraph.get_latest_timeseries_value()`
  pour l'aspect `datasetProfile` (timeseries, donc absent de
  `get_entity_semityped()` — voir sa docstring côté acryl-datahub), seule
  source de `dcat:byteSize`.
- `find_data_product_urns(query)` traduit une `DataProductQuery` neutre en
  filtre de recherche DataHub (`to_datahub_filter`) et l'évalue côté serveur.

Volontairement découplé de `acryl-datahub` au-delà de cette frontière : le
reste du code ne connaît que `ReadContext`, `DataProductQuery` et les types
d'aspects nommés ici (jamais chargés à l'exécution), ce qui permet
de le tester avec un double (voir tests/fixtures/) sans instance DataHub ni
réseau, et cantonne ici toute adaptation entre versions DataHub (ADR-0004 §4).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Protocol, TypeAlias

from dh_healthdcat.reader import urns

if TYPE_CHECKING:
    # Types seulement : acryl-datahub n'est pas chargé à l'import de ce module.
    from datahub.ingestion.graph.filters import RawSearchFilter
    from datahub.metadata.schema_classes import (
        AspectBag,
        DataProductPropertiesClass,
        DatasetProfileClass,
        SchemaFieldClass,
    )

TagMode = Literal["any", "all"]


# Ce que `DataHubGraph.get_entity_semityped()` retourne : un mapping
# aspect_name -> objet d'aspect typé, absent si l'entité n'a pas cet aspect.
SemitypedEntity: TypeAlias = "AspectBag"

# Types DataHub dont le reste du reader a besoin, nommés ici : seule frontière
# avec acryl-datahub (ADR-0004 §4).
DataProductProperties: TypeAlias = "DataProductPropertiesClass"
SchemaField: TypeAlias = "SchemaFieldClass"


class DataHubSource(Protocol):
    """Sous-ensemble de `DataHubGraph` dont le reader dépend. N'importe quel
    objet respectant cette interface (y compris un double de test) convient."""

    def get_entity_semityped(
        self, entity_urn: str, aspects: list[str] | None = None
    ) -> SemitypedEntity: ...

    def get_urns_by_filter(
        self,
        *,
        entity_types: Sequence[str] | None = None,
        extra_or_filters: RawSearchFilter | None = None,
    ) -> Iterable[str]: ...

    def get_latest_timeseries_value(
        self,
        entity_urn: str,
        aspect_type: type[DatasetProfileClass],
        filter_criteria_map: dict[str, str],
    ) -> DatasetProfileClass | None: ...

    def get_config(self) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class ServerInfo:
    """Ce que l'exporteur retient de `/config` : la version brute du serveur
    (ex. `v1.7.0.1`, None si absente ou `/config` inaccessible) et s'il s'agit
    de DataHub Cloud (`datahub.serverEnv` autre que `core`)."""

    version: str | None
    is_cloud: bool = False
    unreachable: bool = False


@dataclass(slots=True)
class PropertyDefinition:
    qualified_name: str
    urn: str
    value_type: str  # ex. "urn:li:dataType:datahub.string"
    cardinality: str  # "SINGLE" | "MULTIPLE"
    entity_types: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DataProductQuery:
    """Critères de sélection des DataProducts, en termes neutres : URN déjà
    normalisées (`urn:li:domain:…`, `urn:li:tag:…`), aucune notion de filtre
    DataHub. Domaines en OU ; tags en OU (`any`) ou en ET (`all`) ; les tags
    exclus écartent tout DataProduct qui en porte un ; les trois groupes se
    combinent en ET."""

    domains: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    tag_mode: TagMode = "any"
    exclude_tags: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not (self.domains or self.tags or self.exclude_tags)


def to_datahub_filter(query: DataProductQuery) -> RawSearchFilter | None:
    """`extra_or_filters` (forme brute attendue par
    `DataHubGraph.get_urns_by_filter`) équivalent à `query`, ou None pour une
    requête vide — tout le catalogue, sans aller-retour de recherche inutile.

    Seul point du code qui manipule `FilterDsl`, la zone la plus fragile d'une
    version d'acryl-datahub à l'autre (classes privées `_DomainFilter` /
    `_TagFilter` / `_Not`, utilisées uniquement via `.compile()`/`.to_raw()`)."""

    if query.is_empty:
        return None

    # Import différé : FilterDsl dépend de pydantic v2 côté acryl-datahub,
    # inutile de le charger pour un export qui ne filtre pas (même raison que
    # `_load_property_definitions` pour StructuredProperties).
    from datahub.sdk.search_filters import FilterDsl as F

    clauses: list[Any] = []
    if query.domains:
        clauses.append(F.domain(list(query.domains)))
    if query.tags:
        if query.tag_mode == "any":
            clauses.append(F.tag(list(query.tags)))
        else:  # "all"
            clauses.extend(F.tag([t]) for t in query.tags)
    if query.exclude_tags:
        clauses.append(F.not_(F.tag(list(query.exclude_tags))))

    combined = clauses[0] if len(clauses) == 1 else F.and_(*clauses)
    return [{"and": [rule.to_raw() for rule in group["and"]]} for group in combined.compile()]


# Aspects demandés à DataHub, par type d'entité : exactement ceux que le reader
# lit (`entity.get(...)`). Seule liste à tenir à jour quand le reader lit un
# nouvel aspect — le double de test ne renvoie que les aspects demandés, donc
# un oubli ici fait échouer les tests. Demander une liste explicite plutôt que
# tous les aspects évite qu'un aspect ajouté par une version serveur plus
# récente, inconnu du client installé, soit téléchargé puis journalisé
# (`Ignoring unknown aspect type …`) à chaque entité lue (#142).
# Ajouter un aspect change aussi le format des instantanés (`reader/snapshot.py::FORMAT`).
ASPECTS_READ: dict[str, tuple[str, ...]] = {
    "dataProduct": (
        "dataProductProperties",
        "structuredProperties",
        "globalTags",
        "status",
        "institutionalMemory",
    ),
    "dataset": (
        "datasetProperties",
        "editableDatasetProperties",
        "schemaMetadata",
        "editableSchemaMetadata",
        # Client 1.7.0.20+ ; un nom inconnu du serveur est ignoré, comme `dataProducts`.
        "editablePrimaryKeys",
        "globalTags",
        "status",
        "structuredProperties",
        # Serveur 1.8+ ; un GMS 1.7 ignore ce nom inconnu (sondé, #189).
        "dataProducts",
    ),
}


def is_removed(entity: SemitypedEntity) -> bool:
    """Suppression logique dans DataHub : la recherche ne trouve plus l'entité, mais ses
    aspects restent lisibles par URN (#301)."""

    status = entity.get("status")
    return status is not None and bool(status.removed)


def data_products_of(entity: SemitypedEntity) -> tuple[str, ...]:
    """URN des DataProducts dont l'asset est membre, d'après l'aspect asset
    `dataProducts` (serveur 1.8+), sinon `()`.

    Adaptation de version constatée (#189, ADR-0004 §4) : un serveur 1.7 ne
    renvoie pas l'aspect, et le client 1.7.0 l'écarte (aspect inconnu). Miroir
    maintenu par DataHub, pour contrôle seulement : la source qui fait foi
    reste `dataProductProperties.assets`."""

    aspect = entity.get("dataProducts")
    associations = getattr(aspect, "dataProducts", None) or ()
    return tuple(a.destinationUrn for a in associations)


def edited_primary_key(entity: SemitypedEntity) -> tuple[str, ...]:
    """Clé primaire saisie dans DataHub pour un asset dont la source n'en déclare pas (#343).

    Adaptation de version (ADR-0004 §4) : le client 1.7.0 (borne basse de la plage), jusqu'à
    la 1.7.0.19, ne connaît pas l'aspect `editablePrimaryKeys` et l'écarte. `()` alors."""

    return tuple(getattr(entity.get("editablePrimaryKeys"), "primaryKeys", None) or ())


# Annotations d'un `fieldPath` v2 : `[version=2.0]`, `[key=True]`, `[type=…]`.
_V2_ANNOTATION = re.compile(r"\[(?:version|key|type)=[^\]]*\]\.?")


def readable_field_path(field_path: str) -> str:
    """`fieldPath` v2 → chemin lisible (`[version=2.0]…adresse.[type=string].ville`
    → `adresse.ville`). Un autre chemin est inchangé, comme un chemin v2 qui ne
    nomme aucun champ. Deux colonnes peuvent avoir le même chemin lisible.

    Ne passe pas par `get_simple_field_path_from_v2_field_path` d'acryl-datahub,
    qui perd les noms finissant par `]` (`adresse.codes[0]` → `adresse`)."""

    if not field_path.startswith("[version=2.0]"):
        return field_path
    return _V2_ANNOTATION.sub("", field_path).strip(".") or field_path


def parent_data_product(properties: DataProductProperties | None) -> str | None:
    """`dataProductProperties.parentDataProduct` (serveur 1.8+), sinon None.

    Adaptation de version constatée (#146, ADR-0004 §4) : un serveur 1.7 ne
    renvoie pas le champ, et le client 1.7.0 (borne basse de la plage) ne le
    déclare même pas sur `DataProductPropertiesClass`."""

    return getattr(properties, "parentDataProduct", None)


def aspect_to_json(aspect: Any) -> dict[str, Any]:  # noqa: ANN401
    """Aspect typé → JSON, pour l'instantané (`reader/snapshot.py`)."""

    raw: dict[str, Any] = aspect.to_obj()
    return raw


def aspect_from_json(name: str, raw: dict[str, Any]) -> Any | None:  # noqa: ANN401
    """Inverse d'`aspect_to_json`. None si le client installé ne connaît pas l'aspect : il
    l'écarte aussi quand il lit le serveur."""

    from datahub.metadata.schema_classes import ASPECT_NAME_MAP

    aspect_class = ASPECT_NAME_MAP.get(name)
    return None if aspect_class is None else aspect_class.from_obj(raw)


def profile_for_snapshot(profile: DatasetProfileClass) -> DatasetProfileClass:
    """Le profil réduit à ce que le reader en lit. Le reste ne doit pas quitter DataHub : le
    profil des colonnes contient des valeurs réelles, donc ici des données de santé."""

    from datahub.metadata.schema_classes import DatasetProfileClass

    return DatasetProfileClass(
        timestampMillis=profile.timestampMillis, sizeInBytes=profile.sizeInBytes
    )


@dataclass(slots=True)
class ReadContext:
    source: DataHubSource
    _entity_cache: dict[str, SemitypedEntity] = field(default_factory=dict)
    _property_definitions: dict[str, PropertyDefinition] | None = field(default=None, repr=False)
    _profile_cache: dict[str, DatasetProfileClass | None] = field(default_factory=dict, repr=False)
    _server_info: ServerInfo | None = field(default=None, repr=False)
    # Lectures en échec : le jeu est alors illisible, et l'export continue. Notées pour que
    # l'instantané les rejoue ; jamais resservies ici, où une nouvelle lecture peut réussir.
    entity_failures: dict[str, str] = field(default_factory=dict, repr=False)
    profile_failures: dict[str, str] = field(default_factory=dict, repr=False)

    @property
    def entities_read(self) -> Mapping[str, SemitypedEntity]:
        """Entités lues jusqu'ici, par URN."""

        return self._entity_cache

    @property
    def profiles_read(self) -> Mapping[str, DatasetProfileClass | None]:
        """Profils demandés jusqu'ici, par URN de Dataset ; None : il n'y en a pas."""

        return self._profile_cache

    def get_entity(self, urn: str) -> SemitypedEntity:
        """Aspects `ASPECTS_READ` de l'entité, mémoïsés par URN. Une liste par
        type d'entité : le cache ne peut donc pas servir à un appelant une
        entité lue avec d'autres aspects que ceux qu'il attend."""

        cached = self._entity_cache.get(urn)
        if cached is None:
            entity_type = urns.entity_type_of(urn)
            aspects = ASPECTS_READ.get(entity_type)
            if aspects is None:
                raise ValueError(
                    f"type d'entité {entity_type!r} absent de ASPECTS_READ "
                    "(reader/graph.py) : déclarer les aspects lus"
                )
            try:
                cached = self.source.get_entity_semityped(urn, aspects=list(aspects))
            except ValueError as exc:
                self.entity_failures[urn] = str(exc)
                raise
            self._entity_cache[urn] = cached
        return cached

    def get_dataset_profile(self, dataset_urn: str) -> DatasetProfileClass | None:
        """Dernier `datasetProfile` (timeseries) d'un Dataset, ou None.

        Mémoïsé séparément de `get_entity` : `datasetProfile` n'apparaît
        jamais dans `get_entity_semityped()` (c'est un aspect timeseries —
        appeler `get_aspect` dessus lève `TypeError` côté acryl-datahub), il
        se lit via un endpoint distinct.
        """

        if dataset_urn in self._profile_cache:
            return self._profile_cache[dataset_urn]

        from datahub.metadata.schema_classes import DatasetProfileClass

        try:
            profile = self.source.get_latest_timeseries_value(dataset_urn, DatasetProfileClass, {})
        except ValueError as exc:
            self.profile_failures[dataset_urn] = str(exc)
            raise
        self._profile_cache[dataset_urn] = profile
        return profile

    def server_info(self) -> ServerInfo:
        """Version du serveur DataHub, lue sur `/config` (ADR-0004 §5).

        Lit le dict brut de `get_config()` plutôt que `RestServiceConfig`, dont
        le module a changé entre deux clients de la plage. Un échec de lecture
        n'interrompt rien : la version est alors simplement inconnue. Lue une fois."""

        if self._server_info is None:
            self._server_info = self._load_server_info()
        return self._server_info

    def _load_server_info(self) -> ServerInfo:
        try:
            config = self.source.get_config()
        except Exception:  # réseau, authentification, réponse illisible
            return ServerInfo(version=None, unreachable=True)
        versions = config.get("versions") or {}
        version = (versions.get("acryldata/datahub") or {}).get("version")
        server_env = (config.get("datahub") or {}).get("serverEnv")
        return ServerInfo(
            version=version if isinstance(version, str) and version else None,
            is_cloud=bool(server_env) and server_env != "core",
        )

    def find_data_product_urns(self, query: DataProductQuery) -> list[str]:
        """URN des DataProducts satisfaisant `query`, en une seule requête de
        recherche évaluée côté serveur (pas d'énumération + test un par un).

        Triés : l'ordre de la recherche peut varier d'un appel à l'autre, et
        l'ordre d'envoi comme le fichier refusé entre homonymes en dépendent."""

        return sorted(
            self.source.get_urns_by_filter(
                entity_types=["dataProduct"], extra_or_filters=to_datahub_filter(query)
            )
        )

    @property
    def property_definitions(self) -> dict[str, PropertyDefinition]:
        if self._property_definitions is None:
            self._property_definitions = self._load_property_definitions()
        return self._property_definitions

    def _load_property_definitions(self) -> dict[str, PropertyDefinition]:
        # Import différé : StructuredProperties dépend de pydantic v2 côté
        # acryl-datahub, pas la peine de le charger si on ne fait que du mapping.
        from datahub.api.entities.structuredproperties.structuredproperties import (
            StructuredProperties,
        )

        definitions: dict[str, PropertyDefinition] = {}
        for prop in StructuredProperties.list(self.source):  # type: ignore[arg-type]
            qualified_name = prop.qualified_name
            urn = prop.urn
            if qualified_name is None or urn is None:
                continue
            definitions[qualified_name] = PropertyDefinition(
                qualified_name=qualified_name,
                urn=urn,
                value_type=prop.type,
                cardinality=prop.cardinality or "SINGLE",
                entity_types=tuple(prop.entity_types or ()),
            )
        return definitions


def from_env() -> ReadContext:
    """Connexion GMS via les variables d'environnement / `~/.datahubenv`
    (mêmes conventions que la CLI `datahub`)."""

    from datahub.ingestion.graph.client import DataHubGraph, get_default_graph

    graph: DataHubGraph = get_default_graph()
    return ReadContext(source=graph)


def from_config(server: str, token: str | None = None) -> ReadContext:
    from datahub.ingestion.graph.client import DataHubGraph
    from datahub.ingestion.graph.config import DatahubClientConfig

    graph = DataHubGraph(DatahubClientConfig(server=server, token=token))
    return ReadContext(source=graph)
