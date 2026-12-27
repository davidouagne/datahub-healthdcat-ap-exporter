"""Contrôle des SP remplies d'une entité : aucune n'est ignorée en silence.

- Que le serveur DataHub ne définit pas : WARNING, une dérive à montrer.
- Que l'exporteur ne lit pas sur cette entité, ou ne connaît pas : WARNING (#302).
- Que le serveur définit autrement que `sp_definitions.yml` : ERROR, qui exclut le
  DataProduct (ADR-0008, #300). Ses valeurs ont été saisies sous une autre règle.
"""

from __future__ import annotations

from dh_healthdcat import sp, sp_definitions
from dh_healthdcat.model import IssueReport, Severity
from dh_healthdcat.reader import urns
from dh_healthdcat.reader.graph import PropertyDefinition, ReadContext, SemitypedEntity
from dh_healthdcat.reader.values import is_filled


def check_assigned_properties(
    ctx: ReadContext, entity: SemitypedEntity, report: IssueReport
) -> None:
    """Consigne dans `report`, qui désigne `entity`, une anomalie au plus par SP."""

    aspect = entity.get("structuredProperties")
    if aspect is None:
        return
    # Une SP peut être assignée deux fois. Les textes vides comptent comme absents.
    filled: dict[str, list[str | float]] = {}
    for assignment in aspect.properties:
        qualified_name = urns.structured_property_name(assignment.propertyUrn)
        filled.setdefault(qualified_name, []).extend(filter(is_filled, assignment.values))

    for qualified_name, values in filled.items():
        on_server = ctx.property_definitions.get(qualified_name)
        if on_server is None:
            # Définition renommée ou supprimée, dont la valeur reste sur d'anciennes entités.
            report.warn(
                "(référentiel)",
                qualified_name,
                "propriété structurée assignée mais absente du référentiel "
                "DataHub (définition supprimée ou renommée ?)",
            )
        elif values and (name := sp.local_name(qualified_name)) is not None:
            _check_definition(name, values, on_server, report)


def _check_definition(
    name: str, values: list[str | float], on_server: PropertyDefinition, report: IssueReport
) -> None:
    field = sp.qualified(name)
    ignored = f"valeur ignorée ({', '.join(sorted(map(repr, values)))})"
    expected = sp_definitions.by_name().get(name)
    if expected is None:
        report.warn("(référentiel)", field, f"inconnue de l'exporteur, jamais lue, {ignored}")
    elif urns.entity_type_of(report.dataset_urn) not in expected.entity_types:
        report.warn(
            expected.rdf_property,
            field,
            f"jamais lue sur cette entité, à saisir sur {' ou '.join(expected.entity_types)}, "
            f"{ignored}",
        )
    elif differences := _differences(on_server, expected):
        report.add(
            Severity.ERROR,
            expected.rdf_property,
            field,
            f"définie autrement sur le serveur DataHub : {', '.join(differences)}",
        )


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
