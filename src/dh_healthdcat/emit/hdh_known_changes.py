"""Ce que le HDH change dans un jeu, d'après `hdh_known_changes.yml` (#309, REQ-507).

Le fichier dit où et pourquoi ; ce module dit comment reconnaître chaque changement."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import yaml
from rdflib import RDF, Graph, Literal, URIRef
from rdflib.namespace import FOAF
from rdflib.term import Node

from dh_healthdcat.mapping.namespaces import CV, PREFIXES

KNOWN_CHANGES_FILE = Path(__file__).with_suffix(".yml")


def without_quotes(text: Node) -> str:
    """Le HDH remplace `"` par `'` dans tous les textes."""

    return str(text).replace('"', "'")


def address(uri: Node) -> object:
    """Ce que désigne une URL, quelle que soit sa forme : port par défaut, accents, `/` final
    du site. Le domaine d'un email ne dépend pas non plus de la casse."""

    text = str(uri)
    if text.startswith("mailto:"):
        local, _, domain = text.rpartition("@")
        return local, domain.casefold()
    try:
        url = httpx.URL(text)
    except httpx.InvalidURL:
        return text
    path = (url.raw_path or b"/").replace(b"%27", b"'")
    return url.scheme, url.userinfo, url.raw_host, url.port, path, url.fragment


# --- Transformations d'une valeur : (envoyé, reçu, id HDH) -------------------


def _same_text(
    sent: Node, received: Node, *, languages: Callable[[Literal, Literal], bool]
) -> bool:
    return (
        isinstance(sent, Literal)
        and isinstance(received, Literal)
        and languages(sent, received)
        and without_quotes(sent) == str(received)
    )


def _plain(literal: Literal) -> bool:
    return literal.language is None and literal.datatype is None


def _single_quotes(sent: Node, received: Node, _: str) -> bool:
    return _same_text(
        sent,
        received,
        languages=lambda s, r: (s.language, s.datatype) == (r.language, r.datatype),
    )


def _english(sent: Node, received: Node, _: str) -> bool:
    return _same_text(sent, received, languages=lambda s, r: _plain(s) and r.language == "en")


def _no_language(sent: Node, received: Node, _: str) -> bool:
    return _same_text(sent, received, languages=lambda s, r: bool(s.language) and _plain(r))


def _same_url(sent: Node, received: Node, _: str) -> bool:
    return (
        isinstance(sent, URIRef)
        and isinstance(received, URIRef)
        and address(sent) == address(received)
    )


_TRANSFORMATIONS: dict[str, Callable[[Node, Node, str], bool]] = {
    "same-url": _same_url,
    "single-quotes": _single_quotes,
    "english": _english,
    "no-language": _no_language,
    "same-day": lambda sent, received, _: str(sent)[:10] == str(received)[:10],
    "hdh-address": lambda _, received, hdh_id: str(received).endswith(f"/datasets/{hdh_id}"),
    "any": lambda *_: True,
}


# --- Conditions sur une valeur perdue ou ajoutée : (graphe, nœud, valeur) -----


def _empty(graph: Graph, _: Node, value: Node) -> bool:
    return set(graph.predicates(value)) <= {RDF.type}


def _agent_copy(graph: Graph, agent: Node, contact: Node) -> bool:
    copies: set[tuple[Node, Node]] = {
        (CV.email, Literal(str(m).removeprefix("mailto:"))) for m in graph.objects(agent, FOAF.mbox)
    }
    copies |= {(CV.contactPage, page) for page in graph.objects(agent, FOAF.homepage)}
    return {(p, v) for p, v in graph.predicate_objects(contact) if p != RDF.type} <= copies


_CONDITIONS: dict[str, Callable[[Graph, Node, Node], bool]] = {
    "always": lambda *_: True,
    "zero": lambda _graph, _node, value: str(value) == "0",
    "empty": _empty,
    "agent-copy": _agent_copy,
}


# --- Le fichier ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class KnownChange:
    rule: str  # transformation ou condition, d'après la section
    reason: str


@dataclass(frozen=True, slots=True)
class KnownChanges:
    everywhere: tuple[KnownChange, ...]
    lost: dict[str, KnownChange]  # par chemin de propriétés depuis le jeu
    changed: dict[str, KnownChange]
    added: dict[str, KnownChange]

    def reason_for_change(self, path: str, sent: Node, received: Node, hdh_id: str) -> str | None:
        here = [self.changed[path]] if path in self.changed else []
        for change in (*self.everywhere, *here):
            if _TRANSFORMATIONS[change.rule](sent, received, hdh_id):
                return change.reason
        return None

    def reason_for_loss(self, path: str, graph: Graph, node: Node, value: Node) -> str | None:
        return _reason(self.lost.get(path), graph, node, value)

    def reason_for_addition(self, path: str, graph: Graph, node: Node, value: Node) -> str | None:
        return _reason(self.added.get(path), graph, node, value)

    def lost_uris(self, graph: Graph, dataset: Node) -> dict[Node, str]:
        """Les URI citées par une propriété que le HDH perd, avec la raison de la perte."""

        uris: dict[Node, str] = {}
        for path, change in self.lost.items():
            nodes = {dataset}
            for name in path.split("/"):
                nodes = {value for node in nodes for value in graph.objects(node, _expand(name))}
            uris |= {node: change.reason for node in nodes if isinstance(node, URIRef)}
        return uris


def _reason(change: KnownChange | None, graph: Graph, node: Node, value: Node) -> str | None:
    if change is None or not _CONDITIONS[change.rule](graph, node, value):
        return None
    return change.reason


def _expand(name: str) -> URIRef:
    prefix, _, local = name.partition(":")
    return URIRef(PREFIXES[prefix] + local)


def parse_known_changes(raw: Any) -> KnownChanges:  # noqa: ANN401 — contenu YAML, contrôlé ici
    """`ValueError` si le fichier est mal écrit : une faute de frappe y cacherait une entrée."""

    sections = ("everywhere", "lost", "changed", "added")
    if not isinstance(raw, dict) or not set(raw) <= set(sections):
        raise ValueError(f"changements connus : sections {', '.join(sections)} attendues")
    everywhere, lost, changed, added = (raw.get(name) or {} for name in sections)
    for path in (*lost, *changed, *added):
        for name in str(path).split("/"):
            prefix, _, local = name.partition(":")
            if prefix not in PREFIXES or not local:
                raise ValueError(f"{path} : noms à préfixe connu attendus, comme dct:title")
    return KnownChanges(
        everywhere=tuple(
            _parse_change(rule, {"to": rule, "reason": reason}, "to", _TRANSFORMATIONS)
            for rule, reason in everywhere.items()
        ),
        lost={path: _parse_condition(path, change) for path, change in lost.items()},
        changed={
            path: _parse_change(path, change, "to", _TRANSFORMATIONS)
            for path, change in changed.items()
        },
        added={path: _parse_condition(path, change) for path, change in added.items()},
    )


def _parse_condition(path: str, change: Any) -> KnownChange:  # noqa: ANN401
    if not isinstance(change, dict):  # une raison seule
        change = {"when": "always", "reason": change}
    return _parse_change(path, change, "when", _CONDITIONS)


def _parse_change(where: str, change: Any, key: str, rules: dict[str, Any]) -> KnownChange:  # noqa: ANN401
    if not isinstance(change, dict) or set(change) != {key, "reason"}:
        raise ValueError(f"{where} : clés {key} et reason attendues")
    if change[key] not in rules:
        raise ValueError(f"{where} : {key} inconnu : {change[key]}")
    if not isinstance(change["reason"], str) or not change["reason"].strip():
        raise ValueError(f"{where} : raison vide")
    return KnownChange(rule=change[key], reason=change["reason"])


KNOWN_CHANGES = parse_known_changes(yaml.safe_load(KNOWN_CHANGES_FILE.read_text(encoding="utf-8")))
