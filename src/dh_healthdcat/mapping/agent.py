"""foaf:Agent / vcard:Kind / dct:PeriodOfTime → triples RDF.

Règles de la Release 8 (`shapes/*-shapes.ttl`, publiées avec le validateur officiel) :

- tout foaf:Agent : foaf:name ≥1 littéral.
- `:HealthAgent_Shape` (healthdcatap:hdab) et `:HealthPublisherAgent_Shape`
  (dct:publisher) : + cv:contactPoint =1, un cv:ContactPoint avec au moins un
  cv:email (littéral) ou une cv:contactPage (IRI).
- dct:publisher : + dct:type (vocabulaire européen) et dct:description ≤1, facultatifs.
- `:Kind_Shape` (tout vcard:Kind, dcat:contactPoint) : vcard:hasURL et vcard:hasEmail
  en IRI (forme `<mailto:...>`, pas un littéral). La Release 8 exige l'un des deux ;
  l'exporteur exige encore les deux, comme le HDH.
- dct:PeriodOfTime : dcat:startDate / dcat:endDate ≤1, typés date/dateTime.

`dct:creator` n'a pas de contrainte au-delà du nom : son site et son email, s'ils
sont renseignés, restent en foaf:homepage et foaf:mbox.

Chaque fonction `add_*` accumule dans `issues` (en place) une `ValidationIssue`
de sévérité ERROR pour tout champ obligatoire absent, avec le nom de la
propriété DataHub à corriger — c'est le mécanisme derrière G4/P0-6.
"""

from __future__ import annotations

from rdflib import RDF, XSD, Graph, Literal, URIRef
from rdflib.namespace import RDFS

from dh_healthdcat import sp
from dh_healthdcat.mapping.namespaces import CV, DCAT, DCT, FOAF, HEALTHDCATAP, VCARD
from dh_healthdcat.mapping.nodes import node_uri
from dh_healthdcat.model import (
    Agent,
    ContactPoint,
    PeriodOfTime,
    Severity,
    ValidationIssue,
)


def _missing(
    issues: list[ValidationIssue],
    dataset_name: str,
    dataset_urn: str,
    rdf_property: str,
    datahub_field: str,
) -> None:
    issues.append(
        ValidationIssue(
            severity=Severity.ERROR,
            dataset_name=dataset_name,
            dataset_urn=dataset_urn,
            rdf_property=rdf_property,
            datahub_field=datahub_field,
            message="manquant",
        )
    )


def add_publisher(
    graph: Graph,
    dataset_uri: URIRef,
    agent: Agent,
    dataset_urn: str,
    dataset_name: str,
    issues: list[ValidationIssue],
) -> URIRef:
    """dct:publisher → :HealthPublisherAgent_Shape. Retourne le nœud créé."""

    node = node_uri("publisher", dataset_urn)
    graph.add((dataset_uri, DCT.publisher, node))
    _add_named_agent(graph, node, agent, dataset_urn, dataset_name, issues, role="publisher")
    _add_agent_contact(graph, node, agent, dataset_urn, dataset_name, issues, role="publisher")

    if agent.publisher_type:
        graph.add((node, DCT.type, URIRef(agent.publisher_type)))
    if agent.publisher_note:
        graph.add((node, DCT.description, Literal(agent.publisher_note, lang="fr")))

    return node


def add_creator(
    graph: Graph,
    dataset_uri: URIRef,
    agent: Agent,
    dataset_urn: str,
    dataset_name: str,
    issues: list[ValidationIssue],
) -> URIRef:
    """dct:creator → foaf:Agent (:Agent_Shape uniquement, pas de contrainte santé)."""

    node = node_uri("creator", dataset_urn)
    graph.add((dataset_uri, DCT.creator, node))
    _add_named_agent(graph, node, agent, dataset_urn, dataset_name, issues, role="creator")
    if agent.homepage:
        graph.add((node, FOAF.homepage, URIRef(agent.homepage)))
    if agent.mbox:
        graph.add((node, FOAF.mbox, URIRef(f"mailto:{agent.mbox}")))
    return node


def add_hdab(
    graph: Graph,
    dataset_uri: URIRef,
    agent: Agent,
    dataset_urn: str,
    dataset_name: str,
    issues: list[ValidationIssue],
) -> URIRef:
    """healthdcatap:hdab → :HealthAgent_Shape (cv:contactPoint obligatoire)."""

    node = node_uri("hdab", dataset_urn)
    graph.add((dataset_uri, HEALTHDCATAP.hdab, node))
    _add_named_agent(graph, node, agent, dataset_urn, dataset_name, issues, role="hdab")
    _add_agent_contact(graph, node, agent, dataset_urn, dataset_name, issues, role="hdab")
    return node


def _add_named_agent(
    graph: Graph,
    node: URIRef,
    agent: Agent,
    dataset_urn: str,
    dataset_name: str,
    issues: list[ValidationIssue],
    *,
    role: str,
) -> None:
    graph.add((node, RDF.type, FOAF.Agent))
    if agent.name:
        graph.add((node, FOAF.name, Literal(agent.name)))
    else:
        _missing(issues, dataset_name, dataset_urn, "foaf:name", sp.qualified(f"{role}Name"))


def _add_agent_contact(
    graph: Graph,
    node: URIRef,
    agent: Agent,
    dataset_urn: str,
    dataset_name: str,
    issues: list[ValidationIssue],
    *,
    role: str,
) -> None:
    """cv:contactPoint → cv:ContactPoint : un email ou une page web suffit."""

    if not (agent.mbox or agent.homepage):
        _missing(
            issues,
            dataset_name,
            dataset_urn,
            "cv:contactPoint",
            f"{sp.qualified(f'{role}Email')} ou {sp.qualified(f'{role}Homepage')}",
        )
        return
    contact = node_uri("contactPoint", dataset_urn, role)
    graph.add((node, CV.contactPoint, contact))
    graph.add((contact, RDF.type, CV.ContactPoint))
    if agent.mbox:
        graph.add((contact, CV.email, Literal(agent.mbox)))
    if agent.homepage:
        graph.add((contact, CV.contactPage, URIRef(agent.homepage)))


def add_contact_point(
    graph: Graph,
    dataset_uri: URIRef,
    cp: ContactPoint,
    dataset_urn: str,
    dataset_name: str,
    issues: list[ValidationIssue],
) -> URIRef:
    """dcat:contactPoint → vcard:Kind (hasURL et hasEmail, en IRI, exigés ici)."""

    node = node_uri("contact", dataset_urn)
    graph.add((dataset_uri, DCAT.contactPoint, node))
    graph.add((node, RDF.type, VCARD.Kind))
    graph.add((node, VCARD.fn, Literal(cp.name)))
    if cp.email:
        graph.add((node, VCARD.hasEmail, URIRef(f"mailto:{cp.email}")))
    else:
        _missing(
            issues, dataset_name, dataset_urn, "vcard:hasEmail", sp.qualified("contactPointEmail")
        )
    if cp.url:
        graph.add((node, VCARD.hasURL, URIRef(cp.url)))
    else:
        _missing(issues, dataset_name, dataset_urn, "vcard:hasURL", sp.qualified("contactPointUrl"))
    return node


def add_period_of_time(
    graph: Graph, subject: URIRef, predicate: URIRef, period: PeriodOfTime, seed: str
) -> URIRef:
    """dct:temporal / healthdcatap:retentionPeriod → dct:PeriodOfTime."""

    node = node_uri("periodOfTime", seed)
    graph.add((subject, predicate, node))
    graph.add((node, RDF.type, DCT.PeriodOfTime))
    if period.start_date:
        graph.add((node, DCAT.startDate, Literal(period.start_date, datatype=XSD.date)))
    if period.end_date:
        graph.add((node, DCAT.endDate, Literal(period.end_date, datatype=XSD.date)))
    if period.note:
        graph.add((node, RDFS.comment, Literal(period.note, lang="fr")))
    return node
