"""Compare le Turtle envoyé au HDH à celui qu'il rend (#309, REQ-506 et 507).

Les deux graphes sont parcourus ensemble depuis le jeu, propriété par propriété. Le HDH
régénère les URI des nœuds internes (`<distribution:{uuid}>`) : elles ne sont pas comparées.
S'il y a plusieurs nœuds sous une propriété, ceux qui se ressemblent le plus sont mis en
regard. Ce que rien ne relie au jeu n'est pas comparé.

`hdh_known_changes.yml` décrit les changements déjà recensés. Tout autre a `reason=None`."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum

from rdflib import RDF, Graph, Literal, URIRef
from rdflib.namespace import DCAT, DCTERMS, FOAF, RDFS
from rdflib.term import BNode, Node

from dh_healthdcat.emit.hdh_known_changes import KNOWN_CHANGES, address, without_quotes
from dh_healthdcat.mapping.namespaces import short_name

_INTERNAL = re.compile(r"[A-Za-z]+:[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE)
_NAMING = (DCTERMS.title, FOAF.name, RDFS.label)  # ce qui désigne un nœud dans un message
_EXCERPT_LENGTH = 200


class ComparisonError(Exception):
    """Un des deux graphes ne décrit pas un jeu."""


class DifferenceKind(StrEnum):
    LOST = "lost"
    ADDED = "added"
    CHANGED = "changed"


@dataclass(frozen=True, slots=True)
class Difference:
    kind: DifferenceKind
    path: str  # propriétés depuis le jeu : `dct:publisher/dct:type`
    sent: str | None
    received: str | None
    reason: str | None  # d'un changement connu ; None : écart à signaler

    def __str__(self) -> str:
        if self.kind is DifferenceKind.CHANGED:
            return f"{self.path} : {self.sent} devenu {self.received}"
        if self.kind is DifferenceKind.LOST:
            return f"{self.path} : {self.sent} perdu"
        return f"{self.path} : {self.received} ajouté"


# --- Comparaison -------------------------------------------------------------


def compare(sent: Graph, received: Graph, *, hdh_id: str) -> list[Difference]:
    """Ce que le HDH a perdu, ajouté ou changé, dans l'ordre des propriétés."""

    pair = (_dataset(sent, "envoyé"), _dataset(received, "rendu par le HDH"))
    forgotten = KNOWN_CHANGES.lost_uris(sent, pair[0])
    return list(_Comparison(sent, received, hdh_id, forgotten).nodes(pair, "", frozenset(pair)))


def dataset_title(graph: Graph) -> str | None:
    dataset = next(graph.subjects(RDF.type, DCAT.Dataset), None)
    title = graph.value(dataset, DCTERMS.title) if dataset is not None else None
    return None if title is None else str(title)


def _dataset(graph: Graph, which: str) -> Node:
    datasets = list(graph.subjects(RDF.type, DCAT.Dataset))
    if len(datasets) != 1:
        raise ComparisonError(
            f"Turtle {which} : un dcat:Dataset attendu, {len(datasets)} trouvé(s)"
        )
    return datasets[0]


@dataclass(frozen=True, slots=True)
class _Comparison:
    sent: Graph
    received: Graph
    hdh_id: str
    # URI → raison de la perte connue d'une propriété qui la cite. Le HDH perd alors aussi le
    # type que l'exporteur donne à cette URI, même si une autre propriété la cite encore.
    forgotten: dict[Node, str]

    def nodes(
        self, pair: tuple[Node, Node], path: str, ancestors: frozenset[Node]
    ) -> Iterator[Difference]:
        """Écarts entre deux nœuds mis en regard. `ancestors` évite de tourner en rond :
        une distribution renvoie à son jeu."""

        sent, received = pair
        predicates = {*self.sent.predicates(sent), *self.received.predicates(received)}
        for name, predicate in sorted((short_name(p), p) for p in predicates):
            here = f"{path}/{name}" if path else name
            sent_values, sent_nodes = _values(self.sent, sent, predicate, ancestors)
            received_values, received_nodes = _values(self.received, received, predicate, ancestors)
            yield from self._leaves(pair, sent_values, received_values, here)
            pairs, lost, added = self._pair_nodes(sent_nodes, received_nodes, ancestors)
            # Une URI citée des deux côtés peut y être décrite différemment.
            pairs += [
                (uri, uri)
                for uri in sorted(sent_values & received_values, key=repr)
                if isinstance(uri, URIRef) and uri not in ancestors
            ]
            for matched in pairs:
                yield from self.nodes(matched, here, ancestors | set(matched))
            for node in lost:
                yield self._lost(here, sent, node)
            for node in added:
                yield self._added(here, received, node)

    def _leaves(
        self, pair: tuple[Node, Node], sent: set[Node], received: set[Node], path: str
    ) -> Iterator[Difference]:
        lost, added = sorted(sent - received, key=repr), sorted(received - sent, key=repr)
        for value in list(lost):
            for candidate in added:
                reason = KNOWN_CHANGES.reason_for_change(path, value, candidate, self.hdh_id)
                if reason is not None:
                    lost.remove(value)
                    added.remove(candidate)
                    yield _changed(path, value, candidate, reason)
                    break
        remaining = [self._lost(path, pair[0], value) for value in lost]
        remaining += [self._added(path, pair[1], value) for value in added]
        if len(lost) == len(added) == 1 and all(d.reason is None for d in remaining):
            yield _changed(path, lost[0], added[0], None)
        else:
            yield from remaining

    def _lost(self, path: str, node: Node, value: Node) -> Difference:
        reason = KNOWN_CHANGES.reason_for_loss(path, self.sent, node, value)
        if reason is None and path.endswith("/rdf:type"):
            reason = self.forgotten.get(node)
        return Difference(DifferenceKind.LOST, path, _describe(value, self.sent), None, reason)

    def _added(self, path: str, node: Node, value: Node) -> Difference:
        reason = KNOWN_CHANGES.reason_for_addition(path, self.received, node, value)
        text = _describe(value, self.received)
        return Difference(DifferenceKind.ADDED, path, None, text, reason)

    def _pair_nodes(
        self, sent: list[Node], received: list[Node], ancestors: frozenset[Node]
    ) -> tuple[list[tuple[Node, Node]], list[Node], list[Node]]:
        """Paires, les plus ressemblantes d'abord, puis nœuds restés seuls de chaque côté."""

        sent_content = {node: _content(self.sent, node, ancestors) for node in sent}
        received_content = {node: _content(self.received, node, ancestors) for node in received}
        candidates = sorted(
            (-len(a & b), len(a ^ b), first, second)
            for first, a in sent_content.items()
            for second, b in received_content.items()
        )
        pairs: list[tuple[Node, Node]] = []
        for _, _, first, second in candidates:
            if first in sent_content and second in received_content:
                pairs.append((first, second))
                del sent_content[first], received_content[second]
        return pairs, list(sent_content), list(received_content)


def _changed(path: str, sent: Node, received: Node, reason: str | None) -> Difference:
    return Difference(DifferenceKind.CHANGED, path, _text(sent), _text(received), reason)


def _values(
    graph: Graph, node: Node, predicate: Node, ancestors: frozenset[Node]
) -> tuple[set[Node], list[Node]]:
    """Valeurs à comparer telles quelles, et nœuds internes à parcourir."""

    values = set(graph.objects(node, predicate))
    nodes = {v for v in values if _is_internal(v) and v not in ancestors}
    return values - nodes, sorted(nodes, key=repr)


def _is_internal(value: Node) -> bool:
    return isinstance(value, BNode) or (
        isinstance(value, URIRef) and _INTERNAL.fullmatch(str(value)) is not None
    )


def _content(graph: Graph, node: Node, ancestors: frozenset[Node]) -> frozenset[tuple[str, object]]:
    """Ce que contient un nœud, pour juger de sa ressemblance avec un autre : sans les langues
    ni les types, que le HDH change."""

    content: set[tuple[str, object]] = set()
    ancestors |= {node}
    for predicate, value in graph.predicate_objects(node):
        if not _is_internal(value):
            text = address(value) if isinstance(value, URIRef) else without_quotes(value)
            content.add((str(predicate), text))
        elif value not in ancestors:
            content |= {(f"{predicate} {p}", v) for p, v in _content(graph, value, ancestors)}
    return frozenset(content)


# --- Messages ----------------------------------------------------------------


def _text(value: Node) -> str:
    if not isinstance(value, Literal):
        return f"<{value}>"
    text = str(value)
    excerpt = text if len(text) <= _EXCERPT_LENGTH else f"{text[:_EXCERPT_LENGTH]}…"
    return repr(excerpt) + (f"@{value.language}" if value.language else "")


def _describe(value: Node, graph: Graph) -> str:
    if not _is_internal(value):
        return _text(value)
    names = [name for p in _NAMING if (name := graph.value(value, p)) is not None]
    if names:
        return f"nœud {_text(names[0])}"
    content = sorted(
        f"{short_name(p)} {_text(v)}"
        for p, v in graph.predicate_objects(value)
        if p != RDF.type and not _is_internal(v)
    )
    return f"nœud ({', '.join(content)})" if content else "nœud vide"
