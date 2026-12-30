"""Clé primaire d'une table (#343) : lue comme l'interface DataHub, émise sur le schéma de la
table, là où l'ontologie CSVW (W3C) la définit."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from rdflib import RDF

from dh_healthdcat.mapping.namespaces import CSVW, DCAT
from dh_healthdcat.model import Severity
from dh_healthdcat.pipeline import Prepared, prepare
from tests.fixtures.fake_datahub import ASSET_URN, BASE_URI, DATAPRODUCT_URN, build_context
from tests.fixtures.generated import PRIMARY_KEYS


def _export(*, columns=None, declared=(), edited=()):
    """Jeu dont la distribution a ces colonnes, `{chemin: fait partie de la clé}`."""

    ctx = build_context()
    asset = ctx.source.asset(ASSET_URN)
    if columns is not None:
        asset.set_columns(dict.fromkeys(columns, "Description"), keys=columns)
    if declared:
        asset.set_primary_key(*declared)
    if edited:
        asset.set_edited_primary_key(*edited)
    [outcome] = prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI)
    assert isinstance(outcome, Prepared), outcome
    return outcome


def _schema(outcome):
    """Table de la distribution, et son schéma."""

    graph = outcome.graph
    [distribution] = graph.objects(None, DCAT.distribution)
    [table] = graph.subjects(CSVW.url, graph.value(distribution, DCAT.accessURL))
    [schema] = graph.objects(table, CSVW.tableSchema)
    return table, schema


def _key(outcome) -> set[str]:
    _, schema = _schema(outcome)
    return {str(name) for name in outcome.graph.objects(schema, CSVW.primaryKey)}


def _warnings(outcome) -> list[tuple[str, str]]:
    return [
        (i.datahub_field, i.message)
        for i in outcome.issues
        if i.rdf_property == "csvw:primaryKey"
        and i.severity is Severity.WARNING
        and i.dataset_urn == ASSET_URN
    ]


def test_key_is_on_the_schema_of_the_table_with_the_same_columns():
    outcome = _export(columns={"id": True, "gender": False})

    graph = outcome.graph
    table, schema = _schema(outcome)
    assert (schema, RDF.type, CSVW.Schema) in graph
    assert set(graph.objects(schema, CSVW.column)) == set(graph.objects(table, CSVW.column))
    assert _key(outcome) == {"id"}
    assert list(graph.objects(table, CSVW.primaryKey)) == []
    assert _warnings(outcome) == []


def test_table_without_a_key_still_has_a_schema():
    assert _key(_export(columns={"id": False})) == set()


@pytest.mark.parametrize(
    ("columns", "declared", "expected"),
    [
        ({"id": False, "date": False, "x": False}, ("id", "date"), {"id", "date"}),
        ({"id": True, "date": False}, ("date",), {"id", "date"}),
        ({"id": True, "date": False}, ("id",), {"id"}),
    ],
)
def test_source_declares_its_key_on_the_schema_or_on_the_columns(columns, declared, expected):
    outcome = _export(columns=columns, declared=declared)

    assert _key(outcome) == expected
    assert _warnings(outcome) == []


V2 = "[version=2.0].[type=struct].[type=string].id"


@pytest.mark.parametrize(("path", "declared"), [(V2, "id"), ("id", V2), (V2, V2)])
def test_key_matches_a_column_by_its_readable_path_like_datahub(path, declared):
    outcome = _export(columns={path: False, "date": False}, declared=(declared,))

    assert _key(outcome) == {path}  # le `csvw:name` de la colonne
    assert _warnings(outcome) == []


@pytest.mark.parametrize("source", ["declared", "edited"])
def test_key_that_cites_a_missing_column_is_ignored_with_a_warning(source):
    outcome = _export(columns={"id": False}, **{source: ("id", "absente")})

    assert _key(outcome) == {"id"}
    [(field, message)] = _warnings(outcome)
    assert (
        field
        == {
            "declared": "schemaMetadata.primaryKeys",
            "edited": "editablePrimaryKeys.primaryKeys",
        }[source]
    )
    assert "'absente'" in message


def test_key_that_matches_two_columns_is_ignored_with_a_warning():
    """Deux chemins ont la même forme lisible : choisir serait décider pour le steward."""

    other = "[version=2.0].[type=union].[type=int].id"

    outcome = _export(columns={V2: False, other: False}, declared=("id",))

    assert _key(outcome) == set()
    [(_, message)] = _warnings(outcome)
    assert "'id'" in message


def test_ambiguous_path_is_settled_by_the_columns_that_carry_the_key():
    key_path = "[version=2.0].[key=True].[type=string].id"

    outcome = _export(columns={key_path: True, V2: False}, declared=("id",))

    assert _key(outcome) == {key_path}
    assert _warnings(outcome) == []


def test_key_carried_by_a_repeated_column_is_kept():
    """Seule la première colonne est exportée, mais c'est bien elle que la clé désigne."""

    ctx = build_context()
    asset = ctx.source.asset(ASSET_URN)
    asset.set_columns({"id": "Description", "x": "Description"})
    asset.add_column("id", key=True)
    asset.set_edited_primary_key("x")

    [outcome] = prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI)

    assert _key(outcome) == {"id"}
    [(field, _)] = _warnings(outcome)
    assert field == "editablePrimaryKeys.primaryKeys"


def test_edited_key_is_used_when_the_source_declares_none():
    outcome = _export(columns={"id": False, "date": False}, edited=("id", "date"))

    assert _key(outcome) == {"id", "date"}
    assert _warnings(outcome) == []


@pytest.mark.parametrize("on_columns", [True, False])
def test_edited_key_never_replaces_the_key_of_the_source(on_columns):
    outcome = _export(
        columns={"id": on_columns, "date": False},
        declared=() if on_columns else ("id",),
        edited=("date",),
    )

    assert _key(outcome) == {"id"}
    [(field, message)] = _warnings(outcome)
    assert field == "editablePrimaryKeys.primaryKeys"
    assert "'date'" in message


def test_blank_key_counts_as_absent():
    outcome = _export(columns={"id": False}, declared=(" ",), edited=("id",))

    assert _key(outcome) == {"id"}
    assert _warnings(outcome) == []


def test_key_of_an_asset_without_columns_is_reported():
    ctx = build_context()
    asset = ctx.source.asset(ASSET_URN)
    asset.set_columns({})
    asset.set_primary_key("id")

    [outcome] = prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI)

    [(_, message)] = _warnings(outcome)
    assert "'id'" in message


@settings(max_examples=60)
@given(on_columns=st.booleans(), declared=PRIMARY_KEYS, edited=PRIMARY_KEYS)
def test_every_declared_key_is_exported_or_cited(on_columns, declared, edited):
    """Bilan de conservation (ADR-0008) sur des clés générées."""

    outcome = _export(columns={"id": on_columns, "gender": False}, declared=declared, edited=edited)

    key, messages = _key(outcome), [message for _, message in _warnings(outcome)]
    for path in filter(str.strip, [*declared, *edited]):
        assert path in key or any(repr(path) in message for message in messages), path
