"""foaf:Agent / vcard:Kind / dct:PeriodOfTime → triples RDF.

Règles de la Release 8 (`shapes/*-shapes.ttl`, publiées avec le validateur officiel) :

- tout foaf:Agent : foaf:name ≥1 littéral.
- `:HealthAgent_Shape` (healthdcatap:hdab) et `:HealthPublisherAgent_Shape`
  (dct:publisher) : + cv:contactPoint =1, un cv:ContactPoint avec au moins un
  cv:email (littéral) ou une cv:contactPage (IRI).
- dct:publisher : + dct:type (vocabulaire européen) et dct:description ≤1, facultatifs.
- `:Kind_Shape` (tout vcard:Kind, dcat:contactPoint) : vcard:hasURL et vcard:hasEmail
  en IRI (forme `<mailto:...>`, pas un littéral), au moins l'un des deux.
- dct:PeriodOfTime : dcat:startDate / dcat:endDate ≤1, typés date/dateTime.

`dct:creator` n'a pas de contrainte au-delà du nom : son site et son email, s'ils
sont renseignés, restent en foaf:homepage et foaf:mbox.

Un élément incomplet est une violation. S'il n'est pas exigé, il est donc omis avec un
WARNING ; s'il est exigé (hdab, ou contactPoint d'un jeu `NON_PUBLIC`), il est émis avec
une ERROR. Les deux nomment la propriété DataHub à corriger (#247, G4/P0-6).
"""

from __future__ import annotations

from rdflib import RDF, XSD, Graph, Literal, URIRef
from rdflib.namespace import RDFS

from dh_healthdcat import sp
from dh_healthdcat.mapping.namespaces import CV, DCAT, DCT, FOAF, HEALTHDCATAP, VCARD
from dh_healthdcat.mapping.nodes import node_uri
from dh_healthdcat.mapping.requirements import MappingReport
from dh_healthdcat.model import Agent, ContactPoint, PeriodOfTime

CONTACT_POINT_FIELDS = f"{sp.qualified('contactPointEmail')} ou {sp.qualified('contactPointUrl')}"


def _name_field(role: str) -> str:
    return sp.qualified(f"{role}Name")


def _contact_fields(role: str) -> str:
    return f"{sp.qualified(f'{role}Email')} ou {sp.qualified(f'{role}Homepage')}"


def _filled_fields(role: str, agent: Agent) -> dict[str, str]:
    values = {
        "Name": agent.name,
        "Homepage": agent.homepage,
        "Email": agent.mbox,
        "Type": agent.publisher_type,
        "Note": agent.publisher_note,
    }
    return {sp.qualified(f"{role}{suffix}"): value for suffix, value in values.items() if value}


def _has_contact(agent: Agent) -> bool:
    return bool(agent.mbox or agent.homepage)


def add_publisher(
    graph: Graph,
    dataset_uri: URIRef,
    agent: Agent,
    dataset_urn: str,
    report: MappingReport,
) -> URIRef | None:
    """dct:publisher → :HealthPublisherAgent_Shape. Retourne le nœud créé, ou None si
    le publisher est incomplet, donc omis."""

    to_fill = [] if agent.name else [_name_field("publisher")]
    if not _has_contact(agent):
        to_fill.append(_contact_fields("publisher"))
    if to_fill:
        report.omitted("dct:publisher", " et ".join(to_fill), _filled_fields("publisher", agent))
        return None

    node = node_uri("publisher", dataset_urn)
    graph.add((dataset_uri, DCT.publisher, node))
    _add_named_agent(graph, node, agent, report, role="publisher")
    _add_agent_contact(graph, node, agent, dataset_urn, report, role="publisher")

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
    report: MappingReport,
) -> URIRef | None:
    """dct:creator → foaf:Agent (:Agent_Shape uniquement, pas de contrainte santé).
    Retourne None si son nom manque : il est alors omis."""

    if not agent.name:
        report.omitted("dct:creator", _name_field("creator"), _filled_fields("creator", agent))
        return None

    node = node_uri("creator", dataset_urn)
    graph.add((dataset_uri, DCT.creator, node))
    _add_named_agent(graph, node, agent, report, role="creator")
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
    report: MappingReport,
) -> URIRef:
    """healthdcatap:hdab → :HealthAgent_Shape (cv:contactPoint exigé)."""

    node = node_uri("hdab", dataset_urn)
    graph.add((dataset_uri, HEALTHDCATAP.hdab, node))
    _add_named_agent(graph, node, agent, report, role="hdab")
    _add_agent_contact(graph, node, agent, dataset_urn, report, role="hdab")
    return node


def _add_named_agent(
    graph: Graph,
    node: URIRef,
    agent: Agent,
    report: MappingReport,
    *,
    role: str,
) -> None:
    graph.add((node, RDF.type, FOAF.Agent))
    if agent.name:
        graph.add((node, FOAF.name, Literal(agent.name)))
    else:
        report.missing("foaf:name", _name_field(role))


def _add_agent_contact(
    graph: Graph,
    node: URIRef,
    agent: Agent,
    dataset_urn: str,
    report: MappingReport,
    *,
    role: str,
) -> None:
    """cv:contactPoint → cv:ContactPoint : un email ou une page web suffit."""

    if not _has_contact(agent):
        report.missing("cv:contactPoint", _contact_fields(role))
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
    report: MappingReport,
) -> URIRef | None:
    """dcat:contactPoint → vcard:Kind, avec hasEmail, hasURL ou les deux, en IRI.
    Sans aucun des deux, il est omis (None), sauf s'il est exigé. Sans nom, il est émis avec
    un WARNING : la Release 8 ne le demande pas, mais vCard oui (#344)."""

    if not (cp.email or cp.url):
        if not report.requires("dcat:contactPoint"):
            report.omitted(
                "dcat:contactPoint",
                CONTACT_POINT_FIELDS,
                {sp.qualified("contactPointName"): cp.name} if cp.name else {},
            )
            return None
        report.missing("vcard:hasEmail ou vcard:hasURL", CONTACT_POINT_FIELDS)

    node = node_uri("contact", dataset_urn)
    graph.add((dataset_uri, DCAT.contactPoint, node))
    graph.add((node, RDF.type, VCARD.Kind))
    if cp.name:
        graph.add((node, VCARD.fn, Literal(cp.name)))
    else:
        report.warn(
            "vcard:fn", _name_field("contactPoint"), "manquant, l'ontologie vCard demande un nom"
        )
    if cp.email:
        graph.add((node, VCARD.hasEmail, URIRef(f"mailto:{cp.email}")))
    if cp.url:
        graph.add((node, VCARD.hasURL, URIRef(cp.url)))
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
