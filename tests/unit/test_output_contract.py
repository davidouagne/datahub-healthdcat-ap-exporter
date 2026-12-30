"""Contrat de sortie (ADR-0008, #303, #304) : un triplet qu'il ne décrit pas est un bug de
l'exporteur, donc une exception, jamais une anomalie adressée au steward."""

from __future__ import annotations

from pathlib import Path

import pytest
from rdflib import RDF, XSD, BNode, Graph, Literal, URIRef

from dh_healthdcat import pipeline
from dh_healthdcat.mapping.dataset import map_dataset
from dh_healthdcat.mapping.namespaces import DCAT, DCT, FOAF, VCARD
from dh_healthdcat.mapping.output_contract import (
    CONTRACT,
    OutputContractError,
    check_output,
    parse_contract,
    read_contract,
)
from dh_healthdcat.validate.official import PROFILES, load_rules
from tests.fixtures.fake_datahub import (
    ASSET_URN,
    BASE_URI,
    DATAPRODUCT_URN,
    SAMPLE_URN,
    build_context,
)


def test_foreign_property_stops_the_command_before_shacl(monkeypatch):
    def map_with_foreign_property(dataset):
        mapped = map_dataset(dataset)
        mapped.graph.add((URIRef(f"dataset:{dataset.dataset_id}"), URIRef(f"{DCT}foo"), DCT.title))
        return mapped

    def no_shacl(graph):
        pytest.fail("SHACL appliqué à un graphe hors contrat")

    monkeypatch.setattr(pipeline, "map_dataset", map_with_foreign_property)
    monkeypatch.setattr(pipeline, "validate_graph", no_shacl)

    with pytest.raises(OutputContractError) as error:
        list(pipeline.prepare(build_context(), [DATAPRODUCT_URN], base_uri=BASE_URI))

    assert not isinstance(error.value, ValueError)  # `prepare()` y verrait un jeu illisible
    for named in ("dcat:Dataset", "dct:foo", DATAPRODUCT_URN):
        assert named in str(error.value)


URN = "urn:li:dataProduct:venues"
DATASET = URIRef("dataset:venues")
AGENT = URIRef("publisher:1")


def _graph(*triples) -> Graph:
    """Un `dcat:Dataset` et ces triplets."""

    graph = Graph()
    for triple in ((DATASET, RDF.type, DCAT.Dataset), *triples):
        graph.add(triple)
    return graph


@pytest.mark.parametrize(
    ("triples", "named"),
    [
        pytest.param(
            [(DATASET, DCT.title, Literal(t, lang="fr")) for t in "ab"],
            ["dcat:Dataset", "dct:title", "2", "1"],
            id="maximum dépassé",
        ),
        pytest.param(
            [(DATASET, DCT.license, Literal("https://x.fr"))],
            ["dct:license", "iri"],
            id="littéral au lieu d'une IRI",
        ),
        pytest.param(
            [(DATASET, DCAT.theme, BNode())], ["dcat:theme", "iri"], id="nœud anonyme cité"
        ),
        pytest.param(
            [(DATASET, DCT.title, URIRef("https://x.fr"))],
            ["dct:title", "@fr"],
            id="IRI au lieu d'un littéral",
        ),
        pytest.param(
            [(DATASET, DCT.publisher, AGENT)],
            ["dct:publisher", "foaf:Agent"],
            id="nœud non décrit",
        ),
        pytest.param(
            [(DATASET, DCT.publisher, AGENT), (AGENT, RDF.type, VCARD.Kind)],
            ["dct:publisher", "foaf:Agent"],
            id="nœud d'une autre classe",
        ),
        pytest.param(
            [(DATASET, DCT.issued, Literal("2024-01-15"))],
            ["dct:issued", "xsd:date"],
            id="type absent",
        ),
        pytest.param(
            [(DATASET, DCT.modified, Literal("2024-01-15", datatype=XSD.date))],
            ["dct:modified", "xsd:dateTime", "xsd:date"],
            id="autre type",
        ),
        pytest.param([(DATASET, DCT.title, Literal("a"))], ["dct:title", "@fr"], id="sans langue"),
        pytest.param(
            [(DATASET, DCT.title, Literal("a", lang="en"))],
            ["dct:title", "@fr", "@en"],
            id="autre langue",
        ),
        pytest.param(
            [(DATASET, DCAT.keyword, Literal("a", lang="fr"))],
            ["dcat:keyword", "text", "@fr"],
            id="langue en trop",
        ),
        pytest.param(
            [(DATASET, RDF.type, URIRef("https://x.fr/Classe"))],
            ["<https://x.fr/Classe>"],
            id="classe inconnue",
        ),
        pytest.param(
            [(AGENT, FOAF.name, Literal("a"))],
            ["publisher:1", "foaf:name"],
            id="nœud sans classe",
        ),
    ],
)
def test_deviation_names_what_is_wrong(triples, named):
    with pytest.raises(OutputContractError) as error:
        check_output(_graph(*triples), URN)

    for text in (URN, *named):
        assert text in str(error.value)


def test_every_deviation_is_reported_at_once():
    with pytest.raises(OutputContractError) as error:
        check_output(
            _graph((DATASET, DCT.title, Literal("a")), (DATASET, DCT.issued, Literal("b"))), URN
        )

    assert "dct:title" in str(error.value)
    assert "dct:issued" in str(error.value)


def test_missing_properties_are_left_to_shacl():
    check_output(_graph(), URN)


def test_node_with_several_classes_may_carry_the_properties_of_each():
    node = URIRef("https://x.fr/a")

    check_output(
        _graph(
            (node, RDF.type, FOAF.Agent),
            (node, RDF.type, VCARD.Kind),
            (node, FOAF.name, Literal("a")),
            (node, VCARD.fn, Literal("a")),
        ),
        URN,
    )


@pytest.mark.parametrize(
    ("contract", "reason"),
    [
        ({"dcat:Dataset": {"dct:title": {"kind": "literal"}}}, "type"),
        ({"dcat:Dataset": {"dct:title": {"kind": "texte", "type": "text"}}}, "texte"),
        ({"dcat:Dataset": {"dct:title": {"kind": "literal", "type": "string"}}}, "string"),
        ({"dcat:Dataset": {"dct:publisher": {"kind": "node"}}}, "class"),
        ({"dcat:Dataset": {"dct:publisher": {"kind": "node", "class": "foaf:Agent"}}}, "Agent"),
        ({"dcat:Dataset": {"dcat:theme": {"kind": "iri", "max": 0}}}, "max"),
        ({"dcat:Dataset": {"dcat:theme": {"kind": "iri", "maximum": 1}}}, "maximum"),
        ({"dcat:Dataset": {"dcat:theme": {"kind": "iri", "type": "text"}}}, "type"),
        ({"dcat:Dataset": {"xx:theme": {"kind": "iri"}}}, "xx:theme"),
        ({"xx:Dataset": {}}, "xx:Dataset"),
        ({"dcat:Dataset": None}, "dcat:Dataset"),
        ([], "classe"),
        ({"dcat:Dataset": {"dct:title": {"kind": "literal", "type": []}}}, "type"),
        ({"dcat:Dataset": {"dct:title": {"kind": "literal", "type": "@"}}}, "@"),
        ({"dcat:Dataset": {"dcat:theme": {"kind": "iri", "justification": " "}}}, "justification"),
        ({"dcat:Dataset": {"justification": None}}, "justification"),
    ],
)
def test_badly_written_contract_is_refused(contract, reason):
    with pytest.raises(OutputContractError, match=reason):
        parse_contract(contract)


@pytest.mark.parametrize(
    "text",
    [
        "dcat:Dataset:\n  dcat:theme: { kind: iri }\n  dcat:theme: { kind: iri, max: 1 }\n",
        "dcat:Resource: {}\ndcat:Resource: {}\n",
    ],
)
def test_entry_written_twice_is_refused(text):
    """YAML garderait la dernière sans rien dire."""

    with pytest.raises(OutputContractError, match="deux fois"):
        read_contract(text)


def test_two_column_names_that_differ_only_by_an_invalid_character_keep_two_nodes():
    """Un même nœud porterait deux `csvw:name` : une saisie arrêterait tout le lot."""

    ctx = build_context()
    ctx.source.asset().add_column("a\ud800")
    ctx.source.asset().add_column("a\\ud800")
    ctx.source.copy_data_product("urn:li:dataProduct:autre", title="Autre")
    ctx.source.data_product("urn:li:dataProduct:autre").replace_asset(ASSET_URN, SAMPLE_URN)

    outcomes = list(
        pipeline.prepare(ctx, [DATAPRODUCT_URN, "urn:li:dataProduct:autre"], base_uri=BASE_URI)
    )

    assert isinstance(outcomes[0], pipeline.Rejected)
    assert not outcomes[0].writable
    assert len(outcomes) == 2


INTEGRATION = Path(__file__).parents[1] / "integration"
EXPORTS = [
    pytest.param(path, id=path.stem)
    for folder in ("expected", "conformance/exports")
    for path in sorted((INTEGRATION / folder).glob("*.ttl"))
]


@pytest.mark.parametrize("path", EXPORTS)
def test_reference_export_respects_the_contract(path):
    check_output(Graph().parse(path), URN)


@pytest.mark.parametrize("folder", ["expected", "conformance/exports"])
def test_there_are_reference_exports(folder):
    assert list((INTEGRATION / folder).glob("*.ttl"))


# --- Contrat justifié et sans entrée morte (#304) ----------------------------


def _named_by_release_8() -> set:
    """URI qu'une règle embarquée emploie comme valeur, dans un profil au moins : classe visée,
    chemin, élément d'une liste… Une propriété qui sert seulement à annoter les fichiers de
    règles, comme `rdfs:comment`, n'y est pas nommée."""

    return {value for profile in PROFILES.values() for value in load_rules(profile).objects()}


def _justifications() -> dict[tuple, str | None]:
    """(classe,) ou (classe, propriété) → sa justification."""

    entries: dict[tuple, str | None] = {}
    for rdf_class, described in CONTRACT.items():
        entries[(rdf_class,)] = described.justification
        for name, expected in described.properties.items():
            entries[(rdf_class, name)] = expected.justification
    return entries


def test_entry_that_release_8_does_not_name_is_justified():
    named = _named_by_release_8()

    missing = [e for e, why in _justifications().items() if e[-1] not in named and not why]

    assert missing == []


def test_entry_that_release_8_names_has_no_justification():
    """Devenue inutile, par exemple après une mise à jour des règles : à retirer."""

    named = _named_by_release_8()

    useless = [e for e, why in _justifications().items() if e[-1] in named and why]

    assert useless == []


def test_every_entry_is_emitted_by_a_reference_export():
    emitted: set[tuple] = set()
    for export in EXPORTS:
        graph = Graph().parse(export.values[0])
        for node, rdf_class in graph.subject_objects(RDF.type):
            emitted.add((rdf_class,))
            emitted.update((rdf_class, predicate) for predicate in graph.predicates(node))

    assert [entry for entry in _justifications() if entry not in emitted] == []
