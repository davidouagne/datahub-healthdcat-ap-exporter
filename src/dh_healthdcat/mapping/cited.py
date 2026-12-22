"""Ressources citées par leur URI, avec le type RDF qu'exige la Release 8 (#231).

Le validateur officiel refuse une URI dont la classe n'est déclarée ni dans
l'export, ni dans les vocabulaires qu'il charge. Source des classes, lue le
2026-12-22 : `ranges/range.ttl` et les règles DCAT-AP 3.0 qu'il importe,
publiés avec le validateur officiel.

Absents d'ici, volontairement :

- `healthCategory`, `healthTheme`, `dcat:theme` et `adms:status` : leurs
  vocabulaires sont chargés par le validateur, et un `skos:Concept` déclaré sans
  `skos:prefLabel` serait lui-même une violation ;
- `dct:type`, déclaré avec son libellé dans `dataset.py`.
"""

from __future__ import annotations

from rdflib import RDF, Graph, URIRef

from dh_healthdcat.mapping.namespaces import DCAT, DCATAP, DCT, DPV, FOAF, HEALTHDCATAP, ONT

_CITED_CLASSES: dict[URIRef, URIRef] = {
    DCATAP.applicableLegislation: ONT.LegalResource,
    DCT.accessRights: DCT.RightsStatement,
    DCT.accrualPeriodicity: DCT.Frequency,
    DCT.conformsTo: DCT.Standard,
    HEALTHDCATAP.hasCodingSystem: DCT.Standard,
    DCT.language: DCT.LinguisticSystem,
    DCT.license: DCT.LicenseDocument,
    DCT.spatial: DCT.Location,
    DCT.format: DCT.MediaTypeOrExtent,
    DCAT.mediaType: DCT.MediaType,
    DCAT.landingPage: FOAF.Document,
    FOAF.page: FOAF.Document,
    DPV.hasLegalBasis: DPV.LegalBasis,
    DPV.hasPersonalData: DPV.PersonalData,
}


def cite(graph: Graph, subject: URIRef, predicate: URIRef, uri: str) -> None:
    """Ajoute `subject predicate <uri>`, et la classe de `<uri>` si elle est exigée."""

    cited = URIRef(uri)
    graph.add((subject, predicate, cited))
    if (rdf_class := _CITED_CLASSES.get(predicate)) is not None:
        graph.add((cited, RDF.type, rdf_class))
