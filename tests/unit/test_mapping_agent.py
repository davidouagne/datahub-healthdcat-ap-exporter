"""mapping/agent.py : branches "champ obligatoire absent" (`_missing`) pour
publisher/creator/hdab/contactPoint, et les champs optionnels de
`add_period_of_time` (end_date, note) — jusqu'ici jamais exercés isolément
par la suite (issue #79). `test_mapping_dataset.py` ne construit que des
`Agent`/`ContactPoint`/`PeriodOfTime` entièrement renseignés."""

from __future__ import annotations

from datetime import date

import pytest
from rdflib import RDF, XSD, Graph, Literal, URIRef
from rdflib.namespace import RDFS

from dh_healthdcat.mapping.agent import (
    add_contact_point,
    add_creator,
    add_hdab,
    add_period_of_time,
    add_publisher,
)
from dh_healthdcat.mapping.namespaces import CV, DCAT, DCT, FOAF, HEALTHDCATAP, VCARD
from dh_healthdcat.model import Agent, ContactPoint, PeriodOfTime, Severity, ValidationIssue

DATASET_URI = URIRef("urn:test:dataset")
DATASET_URN = "urn:li:dataProduct:test"
DATASET_NAME = "Jeu de test"


def _rdf_properties(issues: list[ValidationIssue]) -> set[str]:
    return {i.rdf_property for i in issues}


def _contact(graph: Graph, agent: URIRef) -> dict[URIRef, list]:
    """Propriétés de l'unique cv:ContactPoint de `agent`."""

    (contact,) = graph.objects(agent, CV.contactPoint)
    assert (contact, RDF.type, CV.ContactPoint) in graph
    return {p: list(graph.objects(contact, p)) for p in (CV.email, CV.contactPage)}


@pytest.mark.parametrize("add_agent", [add_publisher, add_hdab])
@pytest.mark.parametrize(
    ("email", "homepage"),
    [("e@x.test", "https://x.test"), ("e@x.test", ""), ("", "https://x.test")],
)
def test_publisher_and_hdab_have_one_contact_point(add_agent, email, homepage):
    """Release 8 : un cv:contactPoint, avec un email, une page web ou les deux (#222)."""

    issues: list[ValidationIssue] = []
    graph = Graph()

    agent = Agent(name="Agent", homepage=homepage, mbox=email)
    node = add_agent(graph, DATASET_URI, agent, DATASET_URN, DATASET_NAME, issues)

    assert issues == []
    assert _contact(graph, node) == {
        CV.email: [Literal(email)] if email else [],
        CV.contactPage: [URIRef(homepage)] if homepage else [],
    }
    assert (node, FOAF.mbox, None) not in graph
    assert (node, FOAF.homepage, None) not in graph


@pytest.mark.parametrize(("add_agent", "role"), [(add_publisher, "publisher"), (add_hdab, "hdab")])
def test_publisher_and_hdab_without_any_contact_are_an_error(add_agent, role):
    issues: list[ValidationIssue] = []
    graph = Graph()

    agent = Agent(name="Agent", homepage="", mbox="")
    node = add_agent(graph, DATASET_URI, agent, DATASET_URN, DATASET_NAME, issues)

    (issue,) = issues
    assert issue.severity is Severity.ERROR
    assert issue.rdf_property == "cv:contactPoint"
    assert f"healthdcatap.{role}Email" in issue.datahub_field
    assert f"healthdcatap.{role}Homepage" in issue.datahub_field
    assert (node, CV.contactPoint, None) not in graph


def test_publisher_and_hdab_contacts_are_distinct_nodes():
    """Même adresse des deux côtés : fusionnés, ils partageraient leurs propriétés."""

    graph = Graph()
    agent = Agent(name="Agent", homepage="https://x.test", mbox="e@x.test")
    publisher = add_publisher(graph, DATASET_URI, agent, DATASET_URN, DATASET_NAME, [])
    hdab = add_hdab(graph, DATASET_URI, agent, DATASET_URN, DATASET_NAME, [])

    assert graph.value(publisher, CV.contactPoint) != graph.value(hdab, CV.contactPoint)


def test_publisher_type_and_note_take_the_release_8_properties():
    agent = Agent(
        name="Editeur",
        homepage="https://x.test",
        mbox="e@x.test",
        publisher_type="https://x.test/vocab/hospital",
        publisher_note="Note publisher",
    )
    issues: list[ValidationIssue] = []
    graph = Graph()

    node = add_publisher(graph, DATASET_URI, agent, DATASET_URN, DATASET_NAME, issues)

    assert issues == []
    assert (node, DCT.type, URIRef("https://x.test/vocab/hospital")) in graph
    assert (node, DCT.description, Literal("Note publisher", lang="fr")) in graph
    assert not [p for p in graph.predicates(node) if p.startswith(str(HEALTHDCATAP))]


def test_publisher_type_and_note_are_optional():
    agent = Agent(name="Editeur", homepage="https://x.test", mbox="e@x.test")
    issues: list[ValidationIssue] = []
    graph = Graph()

    node = add_publisher(graph, DATASET_URI, agent, DATASET_URN, DATASET_NAME, issues)

    assert issues == []
    assert (node, DCT.type, None) not in graph
    assert (node, DCT.description, None) not in graph


def test_add_creator_does_not_require_contact_fields():
    agent = Agent(name="Créateur", homepage="", mbox="")
    issues: list[ValidationIssue] = []
    graph = Graph()

    node = add_creator(graph, DATASET_URI, agent, DATASET_URN, DATASET_NAME, issues)

    assert (DATASET_URI, DCT.creator, node) in graph
    assert (node, RDF.type, FOAF.Agent) in graph
    assert issues == []  # homepage/mbox absents mais require_contact=False


def test_add_creator_still_reports_a_missing_name():
    agent = Agent(name="", homepage="https://x.test", mbox="e@x.test")
    issues: list[ValidationIssue] = []

    add_creator(Graph(), DATASET_URI, agent, DATASET_URN, DATASET_NAME, issues)

    assert _rdf_properties(issues) == {"foaf:name"}


def test_add_contact_point_reports_missing_url():
    cp = ContactPoint(name="Contact", email="c@x.test", url=None)
    issues: list[ValidationIssue] = []
    graph = Graph()

    node = add_contact_point(graph, DATASET_URI, cp, DATASET_URN, DATASET_NAME, issues)

    assert _rdf_properties(issues) == {"vcard:hasURL"}
    assert (node, VCARD.hasURL, None) not in graph


def test_add_contact_point_with_url_reports_nothing():
    cp = ContactPoint(name="Contact", email="c@x.test", url="https://x.test/contact")
    issues: list[ValidationIssue] = []
    graph = Graph()

    node = add_contact_point(graph, DATASET_URI, cp, DATASET_URN, DATASET_NAME, issues)

    assert issues == []
    assert (node, VCARD.hasURL, URIRef("https://x.test/contact")) in graph
    assert (node, VCARD.hasEmail, URIRef("mailto:c@x.test")) in graph


def test_add_period_of_time_with_end_date_and_note():
    graph = Graph()
    period = PeriodOfTime(
        start_date=date(2024, 1, 1), end_date=date(2024, 12, 31), note="Durée légale"
    )

    node = add_period_of_time(graph, DATASET_URI, DCT.temporal, period, "seed-1")

    assert (node, RDF.type, DCT.PeriodOfTime) in graph
    assert (node, DCAT.startDate, Literal(date(2024, 1, 1), datatype=XSD.date)) in graph
    assert (node, DCAT.endDate, Literal(date(2024, 12, 31), datatype=XSD.date)) in graph
    assert (node, RDFS.comment, Literal("Durée légale", lang="fr")) in graph
