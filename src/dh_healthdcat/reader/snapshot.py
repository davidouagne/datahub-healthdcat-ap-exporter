"""Instantané : tout ce qu'un export a lu dans DataHub, pour le refaire sans réseau (#306,
REQ-402 à 405, ADR-0008 §4).

Il ne contient ni adresse ni jeton DataHub, ni l'URI de base, à fournir au rejeu.

Le rejeu passe par le même `ReadContext` que la lecture : seul le `DataHubSource` change."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict
from typing import TYPE_CHECKING, Any, cast

from dh_healthdcat.reader.graph import (
    PropertyDefinition,
    ReadContext,
    SemitypedEntity,
    ServerInfo,
    aspect_from_json,
    aspect_to_json,
    profile_for_snapshot,
)

if TYPE_CHECKING:
    from datahub.ingestion.graph.filters import RawSearchFilter
    from datahub.metadata.schema_classes import DatasetProfileClass

# À augmenter quand la forme du fichier change, ou quand le reader lit un nouvel aspect
# (`ASPECTS_READ`) ou un nouveau champ du profil (`profile_for_snapshot`) : un ancien
# instantané ne l'a pas, et son rejeu le croirait vide.
FORMAT = 1

_PROFILE = "datasetProfile"


class SnapshotError(Exception):
    """Instantané impossible à écrire, à lire, ou auquel il manque une lecture. Pas une
    `ValueError` : `pipeline.prepare` la prendrait pour un DataProduct illisible."""


def dump(ctx: ReadContext, selected: Sequence[str]) -> bytes:
    """Contenu de l'instantané : ce que `ctx` a lu jusqu'ici pour exporter `selected`."""

    document = {
        "format": FORMAT,
        "server": asdict(ctx.server_info()),
        "selection": list(selected),
        "property_definitions": {
            name: asdict(definition) for name, definition in ctx.property_definitions.items()
        },
        "entities": {
            urn: {name: _encode(urn, name, aspect) for name, aspect in entity.items()}
            for urn, entity in ctx.entities_read.items()
        },
        "profiles": {
            urn: None if profile is None else _encode(urn, _PROFILE, profile_for_snapshot(profile))
            for urn, profile in ctx.profiles_read.items()
        },
        "entity_failures": ctx.entity_failures,
        "profile_failures": ctx.profile_failures,
    }
    # ASCII : un texte lu sans forme UTF-8 (demi-paire de substitution) s'écrit quand même.
    return json.dumps(document, indent=2, sort_keys=True).encode("ascii") + b"\n"


def _encode(urn: str, name: str, aspect: Any) -> dict[str, Any]:  # noqa: ANN401
    try:
        return aspect_to_json(aspect)
    except Exception as exc:  # avrogen lève aussi des `Exception` nues
        raise SnapshotError(f"aspect {name} de {urn} impossible à enregistrer ({exc})") from exc


def load(content: bytes) -> tuple[ReadContext, list[str]]:
    """Contexte de lecture qui rejoue l'instantané, et URN choisies à l'enregistrement."""

    try:
        document = json.loads(content)
    except ValueError as exc:
        raise SnapshotError(f"JSON illisible ({exc})") from exc
    found = document.get("format") if isinstance(document, dict) else None
    if found != FORMAT:
        raise SnapshotError(
            f"format d'instantané {json.dumps(found)} inconnu, format attendu : {FORMAT}"
        )
    try:
        definitions = {
            name: PropertyDefinition(**{**raw, "entity_types": tuple(raw["entity_types"])})
            for name, raw in document["property_definitions"].items()
        }
        graph = _SnapshotGraph(
            entities={
                urn: _decode_entity(aspects) for urn, aspects in document["entities"].items()
            },
            profiles={
                urn: None if raw is None else aspect_from_json(_PROFILE, raw)
                for urn, raw in document["profiles"].items()
            },
            entity_failures=dict(document["entity_failures"]),
            profile_failures=dict(document["profile_failures"]),
        )
        server = ServerInfo(**document["server"])
        selected = [str(urn) for urn in document["selection"]]
    except Exception as exc:  # avrogen lève aussi des `Exception` nues
        raise SnapshotError(f"contenu invalide ({type(exc).__name__} : {exc})") from exc
    ctx = ReadContext(source=graph, _property_definitions=definitions, _server_info=server)
    return ctx, selected


def _decode_entity(aspects: dict[str, Any]) -> SemitypedEntity:
    decoded = {name: aspect_from_json(name, raw) for name, raw in aspects.items()}
    return cast(
        "SemitypedEntity", {name: aspect for name, aspect in decoded.items() if aspect is not None}
    )


class _SnapshotGraph:
    """`DataHubSource` qui ne répond qu'avec ce que l'instantané contient."""

    def __init__(
        self,
        *,
        entities: dict[str, SemitypedEntity],
        profiles: dict[str, DatasetProfileClass | None],
        entity_failures: dict[str, str],
        profile_failures: dict[str, str],
    ) -> None:
        self._entities = entities
        self._profiles = profiles
        self._entity_failures = entity_failures
        self._profile_failures = profile_failures

    def get_entity_semityped(
        self, entity_urn: str, aspects: list[str] | None = None
    ) -> SemitypedEntity:
        _replay_failure(entity_urn, self._entity_failures, self._entities)
        if entity_urn not in self._entities:
            raise _missing(entity_urn)
        return self._entities[entity_urn]

    def get_latest_timeseries_value(
        self,
        entity_urn: str,
        aspect_type: type[DatasetProfileClass],
        filter_criteria_map: dict[str, str],
    ) -> DatasetProfileClass | None:
        _replay_failure(entity_urn, self._profile_failures, self._profiles)
        if entity_urn not in self._profiles:
            raise _missing(f"profil de {entity_urn}")
        return self._profiles[entity_urn]

    def get_urns_by_filter(
        self,
        *,
        entity_types: Sequence[str] | None = None,
        extra_or_filters: RawSearchFilter | None = None,
    ) -> Iterable[str]:
        raise _missing("recherche DataHub")

    def get_config(self) -> dict[str, Any]:
        raise _missing("configuration du serveur")


def _replay_failure(urn: str, failures: dict[str, str], read: Mapping[str, object]) -> None:
    """Relève l'échec enregistré. Une seule fois si une lecture suivante a réussi : le premier
    jeu était illisible, pas les suivants."""

    failure = failures.pop(urn, None) if urn in read else failures.get(urn)
    if failure is not None:
        raise ValueError(failure)


def _missing(what: str) -> SnapshotError:
    return SnapshotError(
        f"{what} absent de l'instantané : l'export enregistré a été interrompu avant cette "
        "lecture, ou vient d'une autre version de l'exporteur"
    )
