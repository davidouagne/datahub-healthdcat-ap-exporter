"""Contrôle des SP remplies d'une entité contre leur définition sur le serveur DataHub.

Une SP que le serveur définit autrement que `sp_definitions.yml` donne une ERROR, qui
exclut le DataProduct (ADR-0008) : ses valeurs ont été saisies sous une autre règle. Une SP
que le serveur ne définit pas ne donne qu'un WARNING.
"""

from __future__ import annotations

from dh_healthdcat import sp, sp_definitions
from dh_healthdcat.model import IssueReport, Severity
from dh_healthdcat.reader import urns
from dh_healthdcat.reader.graph import PropertyDefinition, ReadContext, SemitypedEntity
from dh_healthdcat.reader.values import is_filled


def check_server_definitions(
    ctx: ReadContext, entity: SemitypedEntity, report: IssueReport
) -> None:
    """Consigne dans `report`, qui désigne `entity`, un écart au plus par SP."""

    aspect = entity.get("structuredProperties")
    if aspect is None:
        return
    entity_type = urns.entity_type_of(report.dataset_urn)
    expected = {
        sp.qualified(definition.name): definition
        for definition in sp_definitions.definitions()
        if entity_type in definition.entity_types  # les autres ne sont jamais lues ici
    }
    reported: set[str] = set()
    for assignment in aspect.properties:
        qualified_name = urns.structured_property_name(assignment.propertyUrn)
        if qualified_name in reported:
            continue
        on_server = ctx.property_definitions.get(qualified_name)
        definition = expected.get(qualified_name)
        if on_server is None:
            # Définition renommée ou supprimée dans DataHub, dont la valeur reste sur
            # d'anciennes entités : une dérive à montrer.
            report.warn(
                "(référentiel)",
                qualified_name,
                "propriété structurée assignée mais absente du référentiel "
                "DataHub (définition supprimée ou renommée ?)",
            )
        elif (
            definition is not None
            and any(is_filled(value) for value in assignment.values)
            and (differences := _differences(on_server, definition))
        ):
            report.add(
                Severity.ERROR,
                definition.rdf_property,
                qualified_name,
                f"définie autrement sur le serveur DataHub : {', '.join(differences)}",
            )
        else:
            continue
        reported.add(qualified_name)


def _differences(on_server: PropertyDefinition, expected: sp_definitions.Definition) -> list[str]:
    server_type = urns.data_type_name(on_server.value_type)
    differences = []
    if _type_family(server_type) != _type_family(expected.type):
        differences.append(f"type {server_type} au lieu de {expected.type}")
    if on_server.cardinality != expected.cardinality:
        differences.append(f"cardinalité {on_server.cardinality} au lieu de {expected.cardinality}")
    return differences


def _type_family(type_: str) -> str:
    """`rich_text` est un texte, saisi dans un éditeur enrichi."""

    return "string" if type_ == "rich_text" else type_
