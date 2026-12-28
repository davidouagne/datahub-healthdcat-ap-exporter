"""Comparaison du Turtle envoyé à celui que rend le HDH (#309, REQ-506 et 507), sur des
relectures réelles : tests/fixtures/hdh_relectures/."""

from __future__ import annotations

from pathlib import Path

import pytest
from rdflib import DCTERMS, Graph, Literal, URIRef

from dh_healthdcat.emit.hdh_comparison import ComparisonError, Difference, compare
from dh_healthdcat.emit.hdh_known_changes import KNOWN_CHANGES, parse_known_changes

READBACKS = Path(__file__).parents[1] / "fixtures" / "hdh_relectures"
NAMES = ["complet", "minimal", "distributions", "textes", "cas_limites"]


def _pair(name: str) -> tuple[Graph, Graph]:
    sent, received = (Graph().parse(READBACKS / f"{name}.{k}.ttl") for k in ("envoye", "relu"))
    return sent, received


def _compare(sent: Graph, received: Graph) -> list[Difference]:
    [identifier] = [o for o in received.objects(None, DCTERMS.identifier) if "/datasets/" in o]
    return compare(sent, received, hdh_id=str(identifier).rpartition("/")[2])


def _unknown(sent: Graph, received: Graph) -> list[str]:
    return [str(d) for d in _compare(sent, received) if d.reason is None]


@pytest.mark.parametrize("name", NAMES)
def test_a_healthy_catalogue_only_makes_known_changes(name):
    differences = _compare(*_pair(name))

    assert [str(d) for d in differences if d.reason is None] == []
    assert differences


def test_known_losses_are_reported_with_their_reason():
    known = {d.path: d for d in _compare(*_pair("complet"))}

    assert known["dcat:landingPage"].reason
    assert "https://example.org/jeu" in str(known["dcat:landingPage"])
    assert known["dct:publisher/cv:contactPoint/cv:email"].reason
    assert known["dcat:distribution/dcat:downloadURL"].reason


def test_identical_graphs_have_no_difference():
    sent, _ = _pair("complet")

    assert compare(sent, sent, hdh_id="x") == []


def test_text_corrupted_by_the_catalogue_is_unknown():
    [difference] = _unknown(*_pair("texte_corrompu"))

    assert difference.startswith("dct:description ")
    assert "C:\\\\new" in difference


def _drop(graph: Graph, property_name: str) -> None:
    for triple in list(graph.triples((None, None, None))):
        if str(triple[1]).endswith(property_name):
            graph.remove(triple)


@pytest.mark.parametrize(
    ("lost", "path"),
    [
        ("numberOfRecords", "healthdcatap:numberOfRecords"),
        ("dcat#keyword", "dcat:keyword"),
        ("vcard/ns#hasEmail", "dcat:contactPoint/vcard:hasEmail"),
        ("byteSize", "dcat:distribution/dcat:byteSize"),
        ("dcat#distribution", "dcat:distribution"),
    ],
)
def test_any_other_loss_is_unknown(lost, path):
    sent, received = _pair("complet")
    _drop(received, lost)

    unknown = [d for d in _compare(sent, received) if d.reason is None]

    assert path in {d.path for d in unknown}


def test_a_value_changed_by_the_catalogue_is_unknown():
    sent, received = _pair("complet")
    records = URIRef("http://healthdataportal.eu/ns/health#numberOfRecords")
    dataset = next(received.subjects(records))
    received.set((dataset, records, Literal(7)))

    [difference] = _unknown(sent, received)

    assert difference.startswith("healthdcatap:numberOfRecords ")
    assert "1000" in difference
    assert "7" in difference


def test_an_added_value_is_unknown():
    sent, received = _pair("complet")
    dataset = next(received.subjects(URIRef("http://healthdataportal.eu/ns/health#hdab")))
    received.add((dataset, DCTERMS.isReferencedBy, URIRef("https://doi.org/10.9/ajout")))

    [difference] = _unknown(sent, received)

    assert "https://doi.org/10.9/ajout" in difference


def test_values_swapped_between_two_distributions_are_unknown():
    """Chaque valeur est encore là, mais plus sur la bonne distribution."""

    sent, received = _pair("distributions")
    size = URIRef("http://www.w3.org/ns/dcat#byteSize")
    title = Literal("fichier 2", lang="en")
    [node] = received.subjects(DCTERMS.title, title)
    [sent_node] = sent.subjects(DCTERMS.title, Literal("fichier 2"))
    [other] = sent.subjects(DCTERMS.title, Literal("fichier 3"))
    [received_other] = received.subjects(DCTERMS.title, Literal("fichier 3", lang="en"))
    for graph, a, b in ((sent, sent_node, other), (received, received_other, node)):
        datatype = graph.value(a, size).datatype
        graph.set((a, size, Literal("1", datatype=datatype)))
        graph.set((b, size, Literal("2", datatype=datatype)))

    unknown = [d for d in _compare(sent, received) if d.reason is None]

    assert {d.path for d in unknown} == {"dcat:distribution/dcat:byteSize"}
    assert len(unknown) == 2


def test_one_lost_distribution_out_of_three_is_named():
    sent, received = _pair("distributions")
    [node] = received.subjects(DCTERMS.title, Literal("fichier 2", lang="en"))
    received.remove((None, None, node))
    received.remove((node, None, None))

    [difference] = _unknown(sent, received)

    assert difference.startswith("dcat:distribution ")
    assert "fichier 2" in difference


DCAT_NS = "http://www.w3.org/ns/dcat#"
HEALTH_NS = "http://healthdataportal.eu/ns/health#"


@pytest.mark.parametrize("name", [DCTERMS.temporal, URIRef(f"{HEALTH_NS}retentionPeriod")])
def test_an_added_period_is_known_only_if_empty(name):
    """Des dates ont pu être saisies à la main dans le Catalogue."""

    sent, received = _pair("minimal")
    [period] = received.objects(None, name)
    received.add((period, URIRef(f"{DCAT_NS}startDate"), Literal("2020-01-01")))

    [difference] = _unknown(sent, received)

    assert "2020-01-01" in difference


def test_the_added_contact_of_the_creator_must_be_a_copy():
    sent, received = _pair("complet")
    email = URIRef("http://data.europa.eu/m8g/email")
    [contact] = received.subjects(email, Literal("equipe@example.org"))
    received.set((contact, email, Literal("autre@example.org")))

    [difference] = _unknown(sent, received)

    assert difference.startswith("dct:creator/cv:contactPoint ")
    assert "autre@example.org" in difference


def test_a_url_that_loses_its_user_is_another_address():
    sent, received = _pair("cas_limites")
    old = URIRef("https://utilisateur@x.org/a")
    [dataset] = received.subjects(DCTERMS.isReferencedBy, old)
    received.remove((dataset, DCTERMS.isReferencedBy, old))
    received.add((dataset, DCTERMS.isReferencedBy, URIRef("https://x.org/a")))

    assert len(_unknown(sent, received)) == 1


def test_the_identifier_must_be_the_one_of_this_dataset():
    sent, received = _pair("complet")

    unknown = [d for d in compare(sent, received, hdh_id="autre") if d.reason is None]

    assert [d.path for d in unknown] == ["dct:identifier"]


def test_a_graph_without_dataset_cannot_be_compared():
    sent, _ = _pair("complet")

    with pytest.raises(ComparisonError, match="dcat:Dataset"):
        compare(sent, Graph(), hdh_id="x")


def test_every_known_change_is_seen_in_a_real_readback():
    """Une entrée que le HDH ne fait plus, ou n'a jamais faite, masquerait une vraie perte."""

    differences = [d for name in NAMES for d in _compare(*_pair(name))]
    seen = {(d.kind, d.path) for d in differences}

    for kind in ("lost", "added", "changed"):
        assert [p for p in getattr(KNOWN_CHANGES, kind) if (kind, p) not in seen] == []
    assert {change.reason for change in KNOWN_CHANGES.everywhere} <= {d.reason for d in differences}


@pytest.mark.parametrize(
    "raw",
    [
        [],
        {"perdu": {}},
        {"lost": {"dcat:landingPage": ""}},
        {"lost": {"landingPage": "raison"}},
        {"lost": {"inconnu:landingPage": "raison"}},
        {"changed": {"dct:issued": "raison"}},
        {"changed": {"dct:issued": {"to": "inconnu", "reason": "raison"}}},
        {"changed": {"dct:issued": {"to": "same-day"}}},
        {"added": {"dct:temporal": {"when": "inconnu", "reason": "raison"}}},
        {"lost": {"dcat:byteSize": {"when": "zero"}}},
    ],
)
def test_a_badly_written_list_is_refused(raw):
    with pytest.raises(ValueError):
        parse_known_changes(raw)
