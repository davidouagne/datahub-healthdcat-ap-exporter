"""Fichiers officiels de la Release 8 embarqués dans `release8/` : profils, règles
et vocabulaires, générés par `scripts/build_embedded_rules.py` (#221)."""

from __future__ import annotations

import json
from collections.abc import Collection, Iterator
from functools import cache
from importlib import resources
from importlib.resources.abc import Traversable
from typing import Any, NamedTuple

from rdflib import DCTERMS, RDF, RDFS, SKOS, Graph, Literal, URIRef
from rdflib.term import Node

_ACCESS_RIGHT = "http://publications.europa.eu/resource/authority/access-right/"
# Profil officiel selon `dct:accessRights`. Aussi lu par scripts/official_validator.py.
PROFILES = {
    _ACCESS_RIGHT + "PUBLIC": "public",
    _ACCESS_RIGHT + "RESTRICTED": "restricted",
    _ACCESS_RIGHT + "NON_PUBLIC": "non-public",
}
_PROFILE_FOLDERS = ("shapes", "recommended")


def profile_for(rights: Collection[Node]) -> str:
    """Profil officiel d'un jeu, d'après ses valeurs de `dct:accessRights`.

    `ValueError`, avec un message pour l'utilisateur, s'il n'y en a pas un seul."""

    if not rights:
        raise ValueError("dct:accessRights absent : impossible de choisir le profil de validation")
    if len(rights) > 1:
        found = ", ".join(sorted(map(str, rights)))
        raise ValueError(f"une seule valeur de dct:accessRights attendue, trouvé : {found}")
    [right] = rights
    if str(right) not in PROFILES:
        raise ValueError(
            f"dct:accessRights inconnu, PUBLIC, RESTRICTED ou NON_PUBLIC attendu : {right}"
        )
    return PROFILES[str(right)]


class _Concept(NamedTuple):
    schemes: tuple[URIRef, ...]
    classes: tuple[URIRef, ...]


class _Vocabularies(NamedTuple):
    concepts: dict[str, _Concept]
    schemes: frozenset[str]
    instances: dict[str, tuple[URIRef, ...]]
    subclasses: Graph


def _release8() -> Traversable:
    return resources.files("dh_healthdcat.validate") / "release8"


def _rule_files(folder: Traversable, profile: str) -> Iterator[str]:
    """Règles communes, et celles du profil : les dossiers `shapes` et
    `recommended` ont un fichier par profil, en plus des fichiers communs."""

    for sub in folder.iterdir():
        for file in sub.iterdir():
            other = sub.name in _PROFILE_FOLDERS and file.name.startswith(
                tuple(f"{p}-" for p in PROFILES.values() if p != profile)
            )
            if not other:
                yield file.read_text(encoding="utf-8")


@cache
def load_rules(profile: str) -> Graph:
    rules = Graph()
    for text in _rule_files(_release8() / "rules", profile):
        rules.parse(data=text, format="turtle")
    return rules


@cache
def load_vocabularies() -> _Vocabularies:
    raw: dict[str, Any] = json.loads(
        (_release8() / "vocabularies.json").read_text(encoding="utf-8")
    )
    concepts: dict[str, _Concept] = {}
    for group in raw["concepts"]:
        scheme = URIRef(group["scheme"])
        classes = tuple(URIRef(c) for c in group["classes"])
        for line in group["codes"]:
            for code in line.split():
                known = concepts.get(group["base"] + code, _Concept((), ()))
                concepts[group["base"] + code] = _Concept(
                    (*known.schemes, scheme), (*known.classes, *classes)
                )
    instances: dict[str, tuple[URIRef, ...]] = {}
    for rdf_class, nodes in raw["instances"].items():
        for node in nodes:
            instances[node] = (*instances.get(node, ()), URIRef(rdf_class))
    subclasses = Graph()
    for sub, sup in raw["subclasses"]:
        subclasses.add((URIRef(sub), RDFS.subClassOf, URIRef(sup)))
    return _Vocabularies(concepts, frozenset(raw["schemes"]), instances, subclasses)


def _type_checked(node: Node) -> Node:
    """`node`, dont rdflib a contrôlé la valeur si c'est un littéral typé.

    Il ne contrôle pas un littéral construit depuis une valeur Python, comme
    `Literal(-5, datatype=XSD.nonNegativeInteger)` : `ill_typed` reste à None et
    pyshacl l'accepte. Reconstruit depuis son texte, il est contrôlé (#281)."""

    if isinstance(node, Literal) and node.datatype is not None and node.ill_typed is None:
        return Literal(str(node), datatype=node.datatype)
    return node


def with_vocabularies(data: Graph) -> Graph:
    """Copie de `data`, avec ce que les vocabulaires officiels disent des nœuds cités.
    La valeur de ses littéraux typés est contrôlée, comme à la lecture d'un fichier.

    Un concept officiel a toujours un libellé, et un vocabulaire un titre ; ils ne
    sont pas embarqués, le code et l'URI en tiennent lieu."""

    vocabularies = load_vocabularies()
    merged = Graph()
    for subject, predicate, value in data:
        merged.add((subject, predicate, _type_checked(value)))
    merged += vocabularies.subclasses
    cited = {n for n in data.all_nodes() if isinstance(n, URIRef)}
    schemes = {n for n in cited if str(n) in vocabularies.schemes}
    for node in cited:
        for rdf_class in vocabularies.instances.get(str(node), ()):
            merged.add((node, RDF.type, rdf_class))
        concept = vocabularies.concepts.get(str(node))
        if concept is None:
            continue
        merged.add((node, SKOS.prefLabel, Literal(str(node))))
        for rdf_class in (SKOS.Concept, *concept.classes):
            merged.add((node, RDF.type, rdf_class))
        for scheme in concept.schemes:
            merged.add((node, SKOS.inScheme, scheme))
        schemes.update(concept.schemes)
    for scheme in schemes:
        merged.add((scheme, RDF.type, SKOS.ConceptScheme))
        merged.add((scheme, DCTERMS.title, Literal(str(scheme))))
    return merged
