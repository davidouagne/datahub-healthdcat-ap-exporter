"""Ce qu'affiche une anomalie (#262) : la propriété RDF, le DataProduct et l'asset à
corriger, puis le champ DataHub."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from rdflib import URIRef

from dh_healthdcat import sp_definitions
from dh_healthdcat.mapping.dataset import dataset_to_graph
from dh_healthdcat.model import HealthDataset
from dh_healthdcat.reader.dataproduct import read_data_product
from tests.fixtures.fake_datahub import (
    ASSET_URN,
    BASE_URI,
    DATAPRODUCT_URN,
    SAMPLE_URN,
    build_context,
)
from tests.fixtures.full_dataset import export, full_dataset

DATA_PRODUCT = 'DataProduct "Venues et sejours des patients"'
ASSET = f'{DATA_PRODUCT}, asset "Patient.ndjson"'


def _messages(change: Callable) -> list[str]:
    """Anomalies affichées, lecture puis mapping, pour le catalogue de test modifié."""

    ctx = build_context()
    change(ctx.graph)
    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)
    dataset_to_graph(dataset)
    return [str(issue) for issue in dataset.issues]


def _about(field: str, messages: list[str]) -> list[str]:
    return [m for m in messages if m.endswith(f"→ champ DataHub : {field}")]


@pytest.mark.parametrize(
    ("name", "value", "start"),
    [
        ("healthTheme", "x", 'healthdcatap:healthTheme valeur "x" absente'),
        ("minTypicalAge", "18", "healthdcatap:minTypicalAge attendu nombre, reçu texte"),
        ("issued", "hier", "dct:issued date non ISO-8601"),
        ("acronym", 1.5, "dct:alternative attendu texte, reçu nombre"),
        ("license", "libre", "dct:license IRI absolue attendue"),
        ("publisherEmail", "x", "cv:email adresse email attendue"),
        ("coding", "x", 'healthdcatap:hasCodingSystem valeur "x" absente'),
        ("spatialCoverage", "FR-75", "dct:spatial URI absolue ou code pays attendu"),
        ("isReferencedBy", "x", "dct:isReferencedBy IRI absolue attendue"),
    ],
)
def test_dataproduct_warning_cites_the_rdf_property_and_no_asset(name, value, start):
    messages = _messages(lambda graph: graph.data_product().set_sp(name, value))

    message = _about(f"healthdcatap.{name}", messages)[0]
    assert message.startswith(f"avertissement: {DATA_PRODUCT} : {start}")


@pytest.mark.parametrize(
    ("name", "value", "start"),
    [
        ("accessUrl", "www.x.fr", "dcat:accessURL IRI absolue attendue"),
        ("downloadUrl", "www.x.fr", "dcat:downloadURL IRI absolue attendue"),
        ("distributionFormat", "Other", 'dct:format valeur "Other" absente'),
        ("distributionStatus", "FINI", 'adms:status valeur "FINI" absente'),
        ("distributionStatus", 1.5, "adms:status attendu texte, reçu nombre"),
    ],
)
def test_asset_warning_cites_the_rdf_property_and_names_the_asset(name, value, start):
    messages = _messages(lambda graph: graph.asset(ASSET_URN).set_sp(name, value))

    message = _about(f"healthdcatap.{name}", messages)[0]
    assert message.startswith(f"avertissement: {ASSET} : {start}")


def test_invalid_external_url_names_the_asset():
    def change(graph) -> None:
        graph.asset(ASSET_URN).set_sp("accessUrl")
        graph.asset(ASSET_URN).set_external_url("www.x.fr")

    [message] = _about("datasetProperties.externalUrl", _messages(change))
    assert message.startswith(f"avertissement: {ASSET} : dcat:accessURL IRI absolue attendue")


def test_two_ndjson_assets_give_two_different_messages():
    messages = [m for m in _messages(lambda graph: None) if '".ndjson" absent' in m]

    assert [m.split(" : ")[0] for m in messages] == [
        f"avertissement: {ASSET}",
        f'avertissement: {DATA_PRODUCT}, asset "Patient_sample.ndjson"',
    ]


def test_asset_that_is_not_a_dataset_is_named_by_its_urn():
    urn = "urn:li:dashboard:(looker,parcours)"

    [message] = [
        m
        for m in _messages(lambda graph: graph.data_product().add_asset(urn))
        if "n'est pas un Dataset" in m
    ]
    assert message.startswith(f'avertissement: {DATA_PRODUCT}, asset "{urn}" : dcat:distribution')


def _mapped(kind: str, **values: object) -> list[str]:
    dataset: HealthDataset = full_dataset("PUBLIC")
    assets = tuple(replace(asset, **values) for asset in getattr(dataset, kind))
    dataset = replace(dataset, issues=[], **{kind: assets})
    dataset_to_graph(dataset)
    return [str(issue) for issue in dataset.issues]


@pytest.mark.parametrize(
    ("kind", "values", "start", "field"),
    [
        (
            "distributions",
            {"access_url": None},
            "ERREUR: {} : dcat:accessURL manquant",
            "healthdcatap.accessUrl",
        ),
        (
            "distributions",
            {"format_uri": None},
            "avertissement: {} : dct:format manquant",
            "healthdcatap.distributionFormat",
        ),
        (
            "distributions",
            {"applicable_legislation": ()},
            "ERREUR: {} : dcatap:applicableLegislation manquant",
            "healthdcatap.applicableLegislation (héritée du DataProduct)",
        ),
        (
            "samples",
            {"access_url": None},
            "avertissement: {} : adms:sample incomplet, omis de l'export",
            "healthdcatap.accessUrl",
        ),
    ],
)
def test_mapping_issue_names_the_asset(kind, values, start, field):
    [asset] = getattr(full_dataset("PUBLIC"), kind)

    [message] = _about(field, _mapped(kind, **values))
    assert message.startswith(start.format(f'DataProduct "Jeu complet", asset "{asset.title}"'))


def test_undescribed_columns_name_the_asset():
    messages = _messages(lambda graph: graph.asset(ASSET_URN).set_columns({"c": None}))

    [message] = [m for m in messages if "sans description" in m]
    assert message.startswith(f"avertissement: {ASSET} : csvw:column / dct:description")


def test_no_message_keeps_the_former_wording():
    def change(graph) -> None:
        for definition in sp_definitions.definitions():
            on_asset = definition.entity_types == ("dataset",)
            for entity in (
                [graph.asset(ASSET_URN), graph.asset(SAMPLE_URN)]
                if on_asset
                else [graph.data_product()]
            ):
                entity.set_sp(definition.name, "x y", 1.5)

    messages = _messages(change)

    assert len(messages) > len(sp_definitions.definitions())
    former = ("→ renseigner", "(Dataset", "(vocabulaire)", "(coercition)")
    assert [m for m in messages if any(text in m for text in former)] == []


@pytest.mark.parametrize("definition", sp_definitions.definitions(), ids=lambda d: d.name)
def test_rdf_property_is_the_one_described_and_exported(definition):
    graph = export("PUBLIC")
    prefix, _, local = definition.rdf_property.partition(":")
    namespace = dict(graph.namespaces())[prefix]

    assert definition.rdf_property in definition.description
    assert (None, URIRef(f"{namespace}{local}"), None) in graph


def test_rdf_property_is_not_sent_to_datahub():
    definition = sp_definitions.definitions()[0]

    assert "rdf_property" not in sp_definitions.to_upsert(definition)
