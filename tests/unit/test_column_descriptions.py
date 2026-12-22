"""Descriptions et titres des colonnes (#241) : une description saisie dans
l'interface DataHub (`editableSchemaMetadata`) prime sur celle de l'ingestion
(`schemaMetadata`), et une colonne imbriquée a un titre lisible."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from rdflib import Graph, Literal
from rdflib.namespace import DCTERMS, RDF

from dh_healthdcat.mapping.dataset import dataset_to_graph
from dh_healthdcat.mapping.namespaces import CSVW
from dh_healthdcat.model import Severity
from dh_healthdcat.reader.dataproduct import read_data_product
from tests.fixtures.fake_datahub import ASSET_URN, BASE_URI, DATAPRODUCT_URN, build_context

NESTED = "[version=2.0].[type=struct].[type=struct].adresse.[type=string].ville"


def _export(ingested: dict[str, str | None], edited: list[tuple[str, str | None]] | None):
    """Export du DataProduct de test, avec ces colonnes sur son asset :
    descriptions de l'ingestion, puis de l'interface (None : aspect absent)."""

    ctx = build_context()
    entity = ctx.graph._entities[ASSET_URN]
    entity["schemaMetadata"] = NS(
        fields=[
            NS(fieldPath=path, description=text, nativeDataType="string", isPartOfKey=False)
            for path, text in ingested.items()
        ]
    )
    if edited is not None:
        entity["editableSchemaMetadata"] = NS(
            editableSchemaFieldInfo=[NS(fieldPath=p, description=text) for p, text in edited]
        )
    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)
    return dataset, dataset_to_graph(dataset)


def _columns(graph: Graph) -> list[tuple[str, str, Literal]]:
    """(csvw:name, csvw:title, dct:description) de chaque nœud colonne."""

    return sorted(
        (
            str(graph.value(node, CSVW.name)),
            str(graph.value(node, CSVW["title"])),
            graph.value(node, DCTERMS.description),
        )
        for node in graph.subjects(RDF.type, CSVW.Column)
    )


def _warnings(dataset) -> list:
    return [i for i in dataset.issues if i.rdf_property == "csvw:column / dct:description"]


@pytest.mark.parametrize(
    ("ingested", "edited", "expected"),
    [
        pytest.param(None, [("c", "interface")], "interface", id="interface seule"),
        pytest.param("ingestion", [("autre", "x")], "ingestion", id="ingestion seule"),
        pytest.param("ingestion", [("c", "interface")], "interface", id="les deux"),
        pytest.param("ingestion", [("c", "")], "ingestion", id="interface vide"),
        pytest.param("ingestion", [("c", " \n")], "ingestion", id="interface blanche"),
        pytest.param("ingestion", [("c", None)], "ingestion", id="interface sans texte"),
        pytest.param("ingestion", None, "ingestion", id="aspect absent"),
        pytest.param("x", [("c", "1re"), ("c", "2e")], "1re", id="entrée en double"),
        pytest.param("ingestion", [("c", " "), ("c", "2e")], "ingestion", id="1re entrée vide"),
    ],
)
def test_description_comes_from_the_ui_then_from_ingestion(ingested, edited, expected):
    dataset, graph = _export({"c": ingested}, edited)

    assert _columns(graph) == [("c", "c", Literal(expected, lang="fr"))]
    assert _warnings(dataset) == []


@pytest.mark.parametrize("edited", [None, [("c", " ")]])
@pytest.mark.parametrize("ingested", [None, "", " "])
def test_undescribed_column_takes_its_name_with_a_warning(ingested, edited):
    dataset, graph = _export({"c": ingested}, edited)

    assert _columns(graph) == [("c", "c", Literal("c"))]
    assert len(_warnings(dataset)) == 1


def test_warning_counts_only_columns_described_nowhere_and_cites_both_places():
    dataset, _ = _export({"a": None, "b": None, "c": "ingestion"}, [("a", "interface")])

    [warning] = _warnings(dataset)
    assert warning.severity is Severity.WARNING
    assert warning.message.startswith("1 colonne(s) sur 3 ")
    assert "editableSchemaMetadata" in warning.datahub_field
    assert "schemaMetadata.fields[]" in warning.datahub_field


def test_nested_column_keeps_its_path_as_name_and_gets_a_readable_title():
    _, graph = _export({NESTED: None}, [(NESTED, "Ville de résidence")])

    assert _columns(graph) == [(NESTED, "adresse.ville", Literal("Ville de résidence", lang="fr"))]


def test_undescribed_nested_column_is_described_by_its_readable_title():
    _, graph = _export({NESTED: None}, None)

    assert _columns(graph) == [(NESTED, "adresse.ville", Literal("adresse.ville"))]


def test_columns_of_a_union_with_the_same_readable_path_stay_distinct():
    first = "[version=2.0].[type=union].[type=A].x.[type=string].v"
    second = "[version=2.0].[type=union].[type=B].x.[type=string].v"

    _, graph = _export({first: None, second: None}, [(first, "de A"), (second, "de B")])

    assert _columns(graph) == [
        (first, "x.v", Literal("de A", lang="fr")),
        (second, "x.v", Literal("de B", lang="fr")),
    ]


@pytest.mark.parametrize(
    ("path", "title"),
    [
        ("[version=2.0].[key=True].[type=string].id", "id"),
        ("[version=2.0].[type=R].[type=array].[type=string].tags", "tags"),
        ("[version=2.0].[type=com.acme.R].x.[type=string].v", "x.v"),
        ("[version=2.0].[type=R].[type=object].adresse.[type=string].codes[0]", "adresse.codes[0]"),
        ("[version=2.0].[type=R].[type=string].montant[EUR]", "montant[EUR]"),
        ("a[0].b", "a[0].b"),  # pas au format v2 : inchangé
        ("[version=2.0].[type=string]", "[version=2.0].[type=string]"),  # aucun champ nommé
    ],
)
def test_title_of_each_shape_of_path(path, title):
    _, graph = _export({path: None}, None)

    assert _columns(graph) == [(path, title, Literal(title))]
