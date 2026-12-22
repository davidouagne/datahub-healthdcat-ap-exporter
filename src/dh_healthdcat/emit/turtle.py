"""Sérialisation du graphe HealthDCAT-AP vers un fichier (Lot 2 — P0-4/P1-1/P1-2/P1-3)."""

from __future__ import annotations

import re
from pathlib import Path

from rdflib import RDF, Graph, URIRef

from dh_healthdcat.mapping.namespaces import DCAT, bind_prefixes

FORMAT_TO_RDFLIB = {
    "turtle": "turtle",
    "json-ld": "json-ld",
    "n-triples": "nt",
}
FORMAT_TO_EXTENSION = {
    "turtle": ".ttl",
    "json-ld": ".jsonld",
    "n-triples": ".nt",
}


def file_stem(dataset_id: str) -> str:
    """`dataset_id` utilisable comme nom de fichier, sans sortir du dossier
    demandé : les caractères réservés (Windows compris) sont encodés en `%XX`."""

    return re.sub(r'[<>:"/\\|?*%]', lambda m: f"%{ord(m.group()):02X}", dataset_id)


def write_graph(graph: Graph, output_path: Path, *, fmt: str = "turtle") -> None:
    if fmt not in FORMAT_TO_RDFLIB:
        raise ValueError(f"Format inconnu '{fmt}' (attendu : {', '.join(FORMAT_TO_RDFLIB)})")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    graph.serialize(destination=str(output_path), format=FORMAT_TO_RDFLIB[fmt])


def serialization_error(graph: Graph) -> str | None:
    """Raison pour laquelle rdflib refuse d'écrire `graph`, ou None.

    Contrôlé en Turtle quel que soit le format demandé : le JSON-LD accepte
    d'écrire une IRI invalide, que le destinataire ne saurait pas relire."""

    try:
        graph.serialize(format="turtle", encoding="utf-8")
    except Exception as exc:  # rdflib lève une `Exception` nue sur une IRI invalide
        return str(exc)
    return None


def merge_into_catalog(
    graphs: list[Graph],
    *,
    catalog_uri: str,
    title: str,
    description: str,
    publisher_uri: str | None = None,
) -> Graph:
    """Enveloppe plusieurs graphes dcat:Dataset dans un unique dcat:Catalog
    (P1-3), aligné sur `CatalogSerializer` côté HDH."""

    from rdflib import Literal

    from dh_healthdcat.mapping.namespaces import DCT

    catalog = Graph()
    bind_prefixes(catalog)
    catalog_node = URIRef(catalog_uri)
    catalog.add((catalog_node, RDF.type, DCAT.Catalog))
    catalog.add((catalog_node, DCT.title, Literal(title, lang="fr")))
    catalog.add((catalog_node, DCT.description, Literal(description, lang="fr")))
    if publisher_uri:
        catalog.add((catalog_node, DCT.publisher, URIRef(publisher_uri)))

    for g in graphs:
        for dataset_uri in g.subjects(RDF.type, DCAT.Dataset):
            catalog.add((catalog_node, DCAT.dataset, dataset_uri))
        catalog += g

    return catalog
