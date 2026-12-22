"""Contrôle qu'un graphe peut être écrit. L'écriture elle-même est dans `emit/files.py`."""

from __future__ import annotations

from rdflib import Graph


def serialization_error(graph: Graph) -> str | None:
    """Raison pour laquelle rdflib refuse d'écrire `graph`, ou None.

    Contrôlé en Turtle quel que soit le format demandé : le JSON-LD accepte
    d'écrire une IRI invalide, que le destinataire ne saurait pas relire."""

    try:
        graph.serialize(format="turtle", encoding="utf-8")
    except Exception as exc:  # rdflib lève une `Exception` nue sur une IRI invalide
        return str(exc)
    return None
