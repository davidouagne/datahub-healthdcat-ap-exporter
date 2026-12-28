"""Contrat de sortie : `output_contract.yml` décrit tout ce que l'exporteur peut émettre.

Aucune règle officielle ne ferme la sortie : SHACL laisse passer une propriété qu'il ne
nomme pas. Un triplet hors du contrat est un bug de l'exporteur (ADR-0008) : une exception,
qui arrête la commande. Les minimums restent du ressort de SHACL.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from rdflib import RDF, Graph, Literal, URIRef
from rdflib.term import Node

from dh_healthdcat.mapping.namespaces import PREFIXES

CONTRACT_FILE = Path(__file__).with_suffix(".yml")
# Clé qui accompagne chaque nature de valeur.
_DETAIL = {"iri": None, "node": "class", "literal": "type"}


class OutputContractError(Exception):
    """L'exporteur émet autre chose que son contrat, ou le contrat est mal écrit.

    Pas une `ValueError` : `prepare()` la prendrait pour un jeu illisible."""


@dataclass(frozen=True, slots=True)
class Property:
    """Ce qu'une propriété peut porter, pour une classe."""

    kind: str  # iri | node | literal
    node_class: URIRef | None = None
    types: tuple[str, ...] = ()  # `text`, `@fr`, `xsd:date`…
    maximum: int | None = None
    justification: str | None = None

    def accepts(self, value: Node, graph: Graph) -> bool:
        if self.kind == "literal":
            return isinstance(value, Literal) and _literal_type(value) in self.types
        if not isinstance(value, URIRef):
            return False
        return self.node_class is None or (value, RDF.type, self.node_class) in graph

    def __str__(self) -> str:
        if self.node_class is not None:
            return f"node {_short(self.node_class)}"
        return " ou ".join(self.types) or self.kind


@dataclass(frozen=True, slots=True)
class DescribedClass:
    """Propriétés permises pour une classe. `justification`, comme celle de `Property` : pourquoi
    émettre ce qu'aucune règle de la Release 8 ne nomme."""

    properties: dict[Node, Property]
    justification: str | None = None


Contract = dict[Node, DescribedClass]


# --- Contrôle d'un graphe ----------------------------------------------------


def check_output(graph: Graph, dataproduct_urn: str) -> None:
    """Lève `OutputContractError`, qui cite chaque écart de `graph` au contrat."""

    deviations = sorted(
        deviation for node in set(graph.subjects()) for deviation in _deviations(graph, node)
    )
    if deviations:
        raise OutputContractError(
            f"bug de l'exporteur, triplets hors du contrat de sortie pour {dataproduct_urn} : "
            + " ; ".join(deviations)
        )


def _deviations(graph: Graph, node: Node) -> Iterator[str]:
    classes = sorted(graph.objects(node, RDF.type), key=str)
    about = f"{' + '.join(map(_short, classes)) or 'nœud sans classe'} <{node}>"
    for rdf_class in classes:
        if rdf_class not in CONTRACT:
            yield f"{about} : classe hors du contrat"

    for predicate in set(graph.predicates(node)) - {RDF.type}:
        # Un nœud à plusieurs classes a droit à ce que permet chacune.
        described = [CONTRACT[c].properties for c in classes if c in CONTRACT]
        allowed = [properties[predicate] for properties in described if predicate in properties]
        prefix = f"{about}, {_short(predicate)}"
        if not allowed:
            yield f"{prefix} : propriété hors du contrat"
            continue
        values = list(graph.objects(node, predicate))
        for value in values:
            if not any(expected.accepts(value, graph) for expected in allowed):
                yield (
                    f"{prefix} : {' ou '.join(map(str, allowed))} attendu, "
                    f"reçu {_describe(value, graph)}"
                )
        maximums = [expected.maximum for expected in allowed if expected.maximum is not None]
        if len(maximums) == len(allowed) and len(values) > max(maximums):
            yield f"{prefix} : {len(values)} valeurs, maximum {max(maximums)}"


def _literal_type(literal: Literal) -> str:
    if literal.language:
        return f"@{literal.language}"
    return "text" if literal.datatype is None else _short(literal.datatype)


def _describe(value: Node, graph: Graph) -> str:
    if isinstance(value, Literal):
        return f"{_literal_type(value)} {str(value)!r}"
    if not isinstance(value, URIRef):
        return "nœud anonyme"
    classes = " + ".join(sorted(map(_short, graph.objects(value, RDF.type))))
    return f"iri <{value}> ({classes or 'sans classe'})"


def _short(uri: Node) -> str:
    """`http://purl.org/dc/terms/title` → `dct:title` ; `<uri>` sans préfixe connu."""

    # Le plus long d'abord : `ont` prolonge `eli`.
    for prefix, namespace in sorted(PREFIXES.items(), key=lambda item: -len(item[1])):
        if str(uri).startswith(namespace):
            return f"{prefix}:{str(uri).removeprefix(namespace)}"
    return f"<{uri}>"


# --- Lecture du fichier ------------------------------------------------------


def parse_contract(raw: Any) -> Contract:  # noqa: ANN401 — contenu YAML, contrôlé ici
    """Contrat décrit par `raw` ; `OutputContractError` s'il est mal écrit."""

    if not isinstance(raw, dict):
        raise OutputContractError("contrat de sortie : une description par classe attendue")
    contract: Contract = {}
    for class_name, description in raw.items():
        if not isinstance(description, dict):
            raise OutputContractError(f"{class_name} : propriétés attendues, ou {{}}")
        contract[_expand(class_name)] = DescribedClass(
            {
                _expand(name): _parse_property(f"{class_name}, {name}", value)
                for name, value in description.items()
                if name != "justification"
            },
            _parse_justification(class_name, description),
        )
    for rdf_class, described in contract.items():
        for name, expected in described.properties.items():
            if expected.node_class is not None and expected.node_class not in contract:
                raise OutputContractError(
                    f"{_short(rdf_class)}, {_short(name)} : la classe "
                    f"{_short(expected.node_class)} n'est pas décrite"
                )
    return contract


def _parse_property(where: str, description: Any) -> Property:  # noqa: ANN401
    kind = description.get("kind") if isinstance(description, dict) else None
    if kind not in _DETAIL:
        raise OutputContractError(f"{where} : kind iri, node ou literal attendu, reçu {kind!r}")
    detail = _DETAIL[kind]
    required = {"kind"} | ({detail} if detail else set())
    keys = set(description)
    if not required <= keys <= required | {"max", "justification"}:
        raise OutputContractError(
            f"{where} : clés {', '.join(sorted(required))} attendues, max et justification "
            f"permises, reçu {', '.join(sorted(map(str, keys)))}"
        )
    maximum = description.get("max")
    if maximum is not None and (type(maximum) is not int or maximum < 1):
        raise OutputContractError(f"{where} : max doit être un entier positif, reçu {maximum!r}")

    types = description.get("type", [])
    types = tuple(types) if isinstance(types, list) else (types,)
    if kind == "literal" and not types:
        raise OutputContractError(f"{where} : type vide")
    for name in types:
        if name != "text" and not re.fullmatch(r"@[a-z]+(-[a-z0-9]+)*", str(name)):
            _expand(name)
    return Property(
        kind=kind,
        node_class=_expand(description["class"]) if kind == "node" else None,
        types=types,
        maximum=maximum,
        justification=_parse_justification(where, description),
    )


def _parse_justification(where: str, description: dict[Any, Any]) -> str | None:
    if "justification" not in description:
        return None
    text = description["justification"]
    if not isinstance(text, str) or not text.strip():
        raise OutputContractError(f"{where} : justification vide")
    return text


def _expand(name: Any) -> URIRef:  # noqa: ANN401
    """`dct:title` → `http://purl.org/dc/terms/title`."""

    prefix, separator, local = str(name).partition(":")
    if not (separator and local and prefix in PREFIXES):
        raise OutputContractError(f"{name} : nom à préfixe connu attendu, comme dct:title")
    return URIRef(PREFIXES[prefix] + local)


class _UniqueKeysLoader(yaml.SafeLoader):
    """Refuse une clé écrite deux fois, dont YAML garderait la dernière sans rien dire."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        keys = [self.construct_object(key, deep=deep) for key, _ in node.value]
        if repeated := {key for key in keys if keys.count(key) > 1}:
            raise OutputContractError(
                f"contrat de sortie : {', '.join(sorted(map(str, repeated)))} écrit deux fois, "
                f"ligne {node.start_mark.line + 1} et suivantes"
            )
        return super().construct_mapping(node, deep=deep)


def read_contract(text: str) -> Contract:
    return parse_contract(yaml.load(text, _UniqueKeysLoader))


# Lu dès l'import : un contrat mal écrit empêche tout export.
CONTRACT = read_contract(CONTRACT_FILE.read_text(encoding="utf-8"))
