"""Bilan de conservation (ADR-0008, #302) : sur des entrées générées, aucune valeur lue ne
disparaît sans trace."""

from __future__ import annotations

import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from dh_healthdcat import sp, sp_definitions
from dh_healthdcat.mapping.dataset import map_dataset
from dh_healthdcat.mapping.namespaces import ADMS, DCAT, DCT, FOAF
from dh_healthdcat.model import Severity, ValidationIssue
from dh_healthdcat.pipeline import Prepared, Rejected, Unreadable, prepare
from dh_healthdcat.reader.dataproduct import read_data_product
from dh_healthdcat.reader.values import is_filled
from tests.fixtures.fake_datahub import ASSET_URN, BASE_URI, DATAPRODUCT_URN, SAMPLE_URN, declare
from tests.fixtures.generated import (
    NATIVE_CHANGES,
    NATIVE_TEXTS,
    Filled,
    altered_context,
    context,
    declaring,
    filled_sps,
    sp_values,
)


def _export(filled: Filled, *, complete: bool) -> tuple[set, list[ValidationIssue]]:
    """Triplets et anomalies du jeu, sans la validation SHACL."""

    dataset = read_data_product(
        context(filled, complete=complete), DATAPRODUCT_URN, base_uri=BASE_URI
    )
    mapped = map_dataset(dataset)
    return set(mapped.graph), [*dataset.reading_issues, *mapped.issues]


def _cited(name: str, urn: str, issues: list[ValidationIssue]) -> bool:
    """Une anomalie de `urn` dit ce qu'est devenue la SP. « manquant » ne suffit pas : ce
    serait faux d'une SP remplie."""

    field = re.compile(rf"{re.escape(sp.qualified(name))}(?!\w)")
    return any(
        field.search(f"{issue.datahub_field} {issue.message}")
        for issue in issues
        if issue.dataset_urn == urn and issue.message != "manquant"
    )


def _assert_exported_or_cited(filled: Filled, *, complete: bool) -> None:
    triples, issues = _export(filled, complete=complete)
    sample_exported = any(predicate == ADMS.sample for _, predicate, _ in triples)

    for (urn, name), values in filled.items():
        if not any(is_filled(value) for value in values):
            continue
        if urn == SAMPLE_URN and not sample_exported:
            continue  # échantillon omis en entier, avec son propre avertissement
        without, _ = _export({**filled, (urn, name): []}, complete=complete)
        assert triples != without or _cited(name, urn, issues), f"{name} perdue sur {urn}"


DEFINITIONS = sp_definitions.definitions()


@pytest.mark.parametrize("definition", DEFINITIONS, ids=lambda definition: definition.name)
@settings(max_examples=12)
@given(data=st.data(), complete=st.booleans())
def test_each_property_is_exported_or_cited(definition, data, complete):
    """Chaque SP, là où elle est déclarée : le tirage au hasard en oublierait."""

    urn = data.draw(st.sampled_from(declaring(definition)))
    values = data.draw(sp_values(definition))
    _assert_exported_or_cited({(urn, definition.name): values}, complete=complete)


@settings(max_examples=100)
@given(filled=filled_sps(), complete=st.booleans())
def test_properties_filled_together_are_exported_or_cited(filled, complete):
    _assert_exported_or_cited(filled, complete=complete)


@pytest.mark.parametrize(
    ("filled", "rdf_property"),
    [
        ({"publisherType": "Hospital or Healthcare System"}, "dct:publisher"),
        ({"publisherNote": "Entrepôt de données"}, "dct:publisher"),
        ({"publisherEmail": "a@x.fr", "publisherNote": "Entrepôt"}, "dct:publisher"),
        ({"creatorEmail": "a@x.fr", "creatorHomepage": "https://x.fr"}, "dct:creator"),
        ({"contactPointName": "Coordination"}, "dcat:contactPoint"),
    ],
)
def test_omitted_element_cites_the_values_lost_with_it(filled, rdf_property):
    """Jeu sans droit d'accès : aucun de ces éléments n'y est exigé."""

    _, issues = _export(
        {(DATAPRODUCT_URN, name): [value] for name, value in filled.items()}, complete=False
    )

    [issue] = [i for i in issues if i.rdf_property == rdf_property]
    assert issue.severity is Severity.WARNING
    assert "omis de l'export" in issue.message
    for name in filled:
        assert sp.qualified(name) in issue.message
        if name != "publisherType":  # citée par son URI, déjà traduite
            assert filled[name] in issue.message


@pytest.mark.parametrize(
    ("urn", "name", "entity"),
    [(ASSET_URN, "license", "dataProduct"), (DATAPRODUCT_URN, "downloadUrl", "dataset")],
)
def test_property_filled_on_the_wrong_entity_is_a_warning(urn, name, entity):
    _, issues = _export({(urn, name): ["https://x.fr/a"]}, complete=True)

    [issue] = [i for i in issues if i.datahub_field == sp.qualified(name) and i.dataset_urn == urn]
    assert issue.severity is Severity.WARNING
    assert "jamais lue" in issue.message
    assert "https://x.fr/a" in issue.message
    assert entity in issue.message


@pytest.mark.parametrize(("qualified", "cited"), [("healthdcatap.x", True), ("autre.x", False)])
def test_property_the_project_does_not_define_is_cited_only_with_its_prefix(qualified, cited):
    ctx = context({}, complete=True)
    declare(ctx, qualified)
    ctx.source.data_product().assign(qualified, "x")

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    issues = [i for i in dataset.reading_issues if i.datahub_field == qualified]
    assert [i.severity for i in issues] == ([Severity.WARNING] if cited else [])


MULTIPLE = [d for d in DEFINITIONS if d.cardinality == "MULTIPLE"]


@pytest.mark.parametrize("definition", MULTIPLE, ids=lambda definition: definition.name)
@settings(max_examples=40)
@given(data=st.data())
def test_every_value_of_a_multiple_property_is_exported_or_cited(definition, data):
    """Ce qu'une valeur donnerait seule se retrouve dans l'export ; si elle ne donne rien, une
    anomalie la cite."""

    key = (data.draw(st.sampled_from(declaring(definition))), definition.name)
    values = data.draw(sp_values(definition))
    triples, issues = _export({key: values}, complete=True)
    without, _ = _export({key: []}, complete=True)
    messages = [i.message for i in issues if i.datahub_field == sp.qualified(definition.name)]

    for value in filter(is_filled, values):
        alone, _ = _export({key: [value]}, complete=True)
        given_by_value = alone - without
        entered = str(value).strip()  # cité tel quel, ou sous sa forme échappée
        cited = any(entered in m or repr(entered)[1:-1] in m for m in messages)
        assert given_by_value <= triples, f"{value!r} perdue"
        assert given_by_value or cited, f"{value!r} ignorée sans trace"


def _comparable_outcome(outcome) -> tuple:
    graph = getattr(outcome, "graph", None)
    return (
        type(outcome),
        getattr(outcome, "reason", None),
        [str(issue) for issue in getattr(outcome, "issues", ())],
        graph and graph.serialize(format="turtle"),
    )


@settings(max_examples=50)
@given(
    filled=filled_sps(),
    changes=NATIVE_CHANGES,
    complete=st.booleans(),
    dataset_id=st.one_of(st.just("venues"), NATIVE_TEXTS),
)
def test_every_input_gives_the_same_typed_outcome_twice(filled, changes, complete, dataset_id):
    def outcomes() -> list:
        ctx = altered_context(filled, changes, complete=complete)
        urn = f"urn:li:dataProduct:{dataset_id}"
        ctx.source.rename_data_product(urn)
        return list(prepare(ctx, [urn], base_uri=BASE_URI))

    first, second = outcomes(), outcomes()

    [outcome] = first
    assert isinstance(outcome, (Prepared, Unreadable, Rejected))
    assert _comparable_outcome(outcome) == _comparable_outcome(second[0])


@settings(max_examples=100)
@given(filled=filled_sps(), complete=st.booleans(), data=st.data())
def test_order_of_the_values_of_a_single_property_does_not_matter(filled, complete, data):
    shuffled = {
        (urn, name): data.draw(st.permutations(values))
        if sp_definitions.by_name()[name].cardinality == "SINGLE"
        else values
        for (urn, name), values in filled.items()
    }

    triples, issues = _export(filled, complete=complete)
    other_triples, other_issues = _export(shuffled, complete=complete)

    assert other_triples == triples
    assert [str(i) for i in other_issues] == [str(i) for i in issues]


# --- Champs natifs -----------------------------------------------------------


ADDRESSES = st.one_of(NATIVE_TEXTS, st.integers(0, 99).map("https://x.fr/{}".format))


@settings(max_examples=100)
@given(
    description=NATIVE_TEXTS,
    asset_title=NATIVE_TEXTS,
    asset_description=NATIVE_TEXTS,
    external_url=ADDRESSES,
    links=st.lists(ADDRESSES, max_size=3),
    tags=st.lists(NATIVE_TEXTS, max_size=3),
    columns=st.lists(st.tuples(st.sampled_from(["id", "autre"]), NATIVE_TEXTS), max_size=3),
)
def test_every_native_text_is_exported_or_cited(
    description, asset_title, asset_description, external_url, links, tags, columns
):
    """Chaque texte est émis sous sa propre propriété, ou cité par une anomalie de celle-ci."""

    ctx = context({}, complete=True)
    data_product, asset = ctx.source.data_product(), ctx.source.asset()
    data_product.set_description(description)
    data_product.set_documentation(external_url=external_url, links=links)
    data_product.set_tags(*(f"urn:li:tag:{tag}" for tag in tags))
    asset.set_title(asset_title)
    asset.set_descriptions(ingested=None, edited=asset_description)
    asset.set_edited_columns(columns)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)
    mapped = map_dataset(dataset)
    issues = [*dataset.reading_issues, *mapped.issues]

    entered = [
        (description, DCT.description, "dct:description"),
        (asset_title, DCT.title, "dct:title"),
        (asset_description, DCT.description, "dct:description"),
        (external_url, DCAT.landingPage, "dcat:landingPage"),
        *((link, FOAF.page, "foaf:page") for link in links),
        *((tag.rsplit(":", 1)[-1], DCAT.keyword, "dcat:keyword") for tag in tags),
        *((text, DCT.description, "csvw:column") for _, text in columns),
    ]
    for text, predicate, rdf_property in entered:
        if not text.strip():
            continue
        exported = {str(value).strip() for value in mapped.graph.objects(None, predicate)}
        cited = [i.message for i in issues if i.rdf_property == rdf_property]
        assert text.strip() in exported or any(
            text.strip() in m or repr(text.strip())[1:-1] in m for m in cited
        ), f"{text!r} perdu ({rdf_property})"


def test_two_columns_with_the_same_path_are_reported():
    ctx = context({}, complete=True)
    ctx.source.asset().add_column("id", "Autre identifiant")

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    [table] = [d.table for d in dataset.distributions]
    assert [column.name for column in table.columns] == ["id", "gender"]
    [issue] = [i for i in dataset.reading_issues if "schemaMetadata" in i.datahub_field]
    assert (issue.severity, issue.dataset_urn) == (Severity.WARNING, ASSET_URN)
    assert "'id'" in issue.message


@pytest.mark.parametrize("tag", ["urn:li:tag:", "urn:li:tag:aphp:", "urn:li:tag:  "])
def test_tag_without_a_name_is_ignored_with_a_warning(tag):
    ctx = context({}, complete=True)
    ctx.source.data_product().set_tags(tag, "urn:li:tag:cardiologie")

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.keywords == ("cardiologie",)
    [issue] = [i for i in dataset.reading_issues if i.rdf_property == "dcat:keyword"]
    assert issue.severity is Severity.WARNING
    assert repr(tag) in issue.message


@pytest.mark.parametrize("value", ["doi:", "https://", "https:"])
def test_address_reduced_to_its_scheme_is_ignored_with_a_warning(value):
    triples, issues = _export({(DATAPRODUCT_URN, "isReferencedBy"): [value]}, complete=True)

    assert not any(predicate == DCT.isReferencedBy for _, predicate, _ in triples)
    assert _cited("isReferencedBy", DATAPRODUCT_URN, issues)


def test_text_that_cannot_be_written_excludes_the_dataset():
    """Un demi-codet isolé n'a pas de forme UTF-8 : rdflib écrirait « ? » à sa place."""

    ctx = context({}, complete=True)
    ctx.source.asset().set_title("a\ud800")

    [outcome] = prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI, strict=False)

    assert isinstance(outcome, Rejected)
    assert not outcome.writable
