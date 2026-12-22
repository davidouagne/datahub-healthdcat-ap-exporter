"""Exports non conformes, pour comparer la validation embarquée au validateur officiel (#221).

Les exports de référence n'ont aucune violation : comparer des listes vides ne
prouverait rien. Ceux-ci partent d'un export complet et le dégradent. Pour les
régénérer après un changement voulu du mapping :

    uv run python -m tests.fixtures.non_conforming
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from rdflib import DCAT, DCTERMS, FOAF, RDF, Graph, Literal, URIRef
from rdflib.term import Node

from dh_healthdcat.mapping.namespaces import ADMS, DPV, HEALTHDCATAP
from tests.fixtures.full_dataset import export

EXPORT_DIR = Path(__file__).parents[1] / "integration" / "conformance" / "non-conformes"

EU_AUTHORITY = "https://hdeu-dcat.data.health.europa.eu/resource/authority/"
OLD_AUTHORITY = "http://healthdataportal.eu/resource/authority/"
_PUBLICATIONS = "http://publications.europa.eu/resource/authority/"
_UNKNOWN = URIRef("https://example.org/inconnu")
_SPDX = "http://spdx.org/rdf/terms#"
_KEPT = (RDF.type, DCTERMS.accessRights)


def _dataset(graph: Graph) -> Node:
    return next(iter(graph.subjects(RDF.type, DCAT.Dataset)))


def _old_uris(graph: Graph) -> Graph:
    """URI des vocabulaires de santé d'avant la Release 8."""

    turtle = graph.serialize(format="turtle").replace(EU_AUTHORITY, OLD_AUTHORITY)
    return Graph().parse(data=turtle, format="turtle")


def _unknown_codes(graph: Graph) -> Graph:
    """Une URI hors vocabulaire dans chaque propriété contrôlée."""

    dataset = _dataset(graph)
    codes = [
        (dataset, HEALTHDCATAP.healthCategory),
        (dataset, HEALTHDCATAP.healthTheme),
        (dataset, HEALTHDCATAP.hasCodingSystem),
        (dataset, DCTERMS.conformsTo),
        (dataset, DCTERMS.type),
        (dataset, DCTERMS.language),
        (dataset, DCTERMS.accrualPeriodicity),
        (dataset, DCTERMS.spatial),
        (dataset, DCAT.theme),
        (dataset, DPV.hasPersonalData),
        (graph.value(dataset, DCTERMS.publisher), DCTERMS.type),
    ]
    for distribution in graph.subjects(RDF.type, DCAT.Distribution):
        codes += [(distribution, p) for p in (DCTERMS.format, ADMS.status, DCAT.mediaType)]
    for subject, predicate in codes:
        assert subject is not None
        graph.set((subject, predicate, _UNKNOWN))
    return graph


def _literals(graph: Graph) -> Graph:
    """Texte à la place des IRI du jeu, et valeurs en trop."""

    dataset = _dataset(graph)
    for predicate, value in list(graph.predicate_objects(dataset)):
        if predicate in _KEPT:
            continue
        if isinstance(value, URIRef):
            graph.remove((dataset, predicate, value))
            graph.add((dataset, predicate, Literal(str(value))))
        else:
            graph.add((dataset, predicate, Literal("autre")))
    return graph


def _untyped(graph: Graph) -> Graph:
    """Ressources citées sans leur type RDF."""

    for subject, rdf_class in list(graph.subject_objects(RDF.type)):
        if rdf_class not in (DCAT.Dataset, DCAT.Distribution):
            graph.remove((subject, RDF.type, rdf_class))
    return graph


def _empty(graph: Graph) -> Graph:
    """Jeu réduit à son type et à son droit d'accès, distributions vides."""

    for subject in [_dataset(graph), *graph.subjects(RDF.type, DCAT.Distribution)]:
        for predicate in set(graph.predicates(subject)):
            if predicate not in _KEPT:
                graph.remove((subject, predicate, None))
    return graph


def _without_variables(graph: Graph) -> Graph:
    """`hasStructuredData` vrai sans `hasVariables` : la règle adaptée pour pyshacl."""

    graph.remove((_dataset(graph), HEALTHDCATAP.hasVariables, None))
    return graph


def _other_classes(graph: Graph) -> Graph:
    """Classes que l'exporteur n'émet pas, et codes de vocabulaires qu'il n'utilise pas."""

    dataset = _dataset(graph)
    catalog, series, service, checksum = (
        URIRef(f"https://example.org/{name}") for name in ("catalogue", "serie", "api", "somme")
    )
    distribution = next(iter(graph.subjects(RDF.type, DCAT.Distribution)))
    creator = URIRef("https://example.org/personne")
    for triple in (
        (catalog, RDF.type, DCAT.Catalog),
        (catalog, DCAT.dataset, dataset),
        (catalog, DCTERMS.publisher, URIRef(_PUBLICATIONS + "corporate-body/COM")),
        (catalog, DCTERMS.language, URIRef(_PUBLICATIONS + "language/ENG")),
        # Vocabulaires cités sans aucun de leurs concepts.
        (catalog, DCAT.themeTaxonomy, URIRef(EU_AUTHORITY + "health-activity")),
        (catalog, DCAT.themeTaxonomy, URIRef(_PUBLICATIONS + "language/0003")),
        (series, RDF.type, DCAT["DatasetSeries"]),
        (dataset, DCAT["inSeries"], series),
        (service, RDF.type, DCAT.DataService),
        (service, DCAT.servesDataset, dataset),
        (distribution, DCAT.accessService, service),
        (checksum, RDF.type, URIRef(_SPDX + "Checksum")),
        (checksum, URIRef(_SPDX + "algorithm"), URIRef(_SPDX + "checksumAlgorithm_sha256")),
        (distribution, URIRef(_SPDX + "checksum"), checksum),
        (dataset, DCTERMS.spatial, URIRef(_PUBLICATIONS + "place/FRA_PAR")),
        (dataset, DCTERMS.spatial, URIRef(_PUBLICATIONS + "continent/EUROPE")),
        (dataset, DCTERMS.creator, creator),
        (creator, RDF.type, FOAF.Person),  # sous-classe de foaf:Agent
        (creator, FOAF.name, Literal("Personne")),
    ):
        graph.add(triple)
    return graph


# Nom de fichier → (droit d'accès de l'export complet, dégradation).
CASES: dict[str, tuple[str, Callable[[Graph], Graph]]] = {
    "anciennes-uri": ("NON_PUBLIC", _old_uris),
    "codes-inconnus": ("NON_PUBLIC", _unknown_codes),
    "sans-types": ("NON_PUBLIC", _untyped),
    "sans-variables": ("RESTRICTED", _without_variables),
    "textes": ("RESTRICTED", _literals),
    "autres-classes": ("PUBLIC", _other_classes),
    "vide": ("PUBLIC", _empty),
}


def non_conforming(name: str) -> Graph:
    access_right, degrade = CASES[name]
    return degrade(export(access_right))


def non_conforming_path(name: str) -> Path:
    return EXPORT_DIR / f"{name}.ttl"


if __name__ == "__main__":
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    for case in CASES:
        turtle = non_conforming(case).serialize(format="turtle")
        non_conforming_path(case).write_text(turtle, encoding="utf-8")
