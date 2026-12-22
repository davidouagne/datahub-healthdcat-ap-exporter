"""Format d'un asset déduit de son nom, ou inconnu (#251) : sans format reconnu,
`dct:format` est absent et le jeu reste exporté."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from rdflib import URIRef

from dh_healthdcat import sp
from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.mapping.namespaces import ADMS, DCAT, DCT
from dh_healthdcat.model import Severity
from dh_healthdcat.pipeline import Prepared, prepare
from dh_healthdcat.validate.official import load_vocabularies
from tests.fixtures.fake_datahub import (
    ASSET_URN,
    BASE_URI,
    DATAPRODUCT_URN,
    SAMPLE_URN,
    build_context,
)

TABLE_URN = "urn:li:dataset:(urn:li:dataPlatform:postgres,db.public.patient,PROD)"
FILE_URN = "urn:li:dataset:(urn:li:dataPlatform:s3,patient.{},PROD)"


def _prepare(asset_urn: str, *, declared: str | None = None, new_urn: str = TABLE_URN):
    """Remplace un asset du jeu, par défaut par une table au nom sans extension."""

    ctx = build_context()
    entities = ctx.graph._entities
    entities[new_urn] = asset_entity = entities.pop(asset_urn)
    for asset in entities[DATAPRODUCT_URN]["dataProductProperties"].assets:
        if asset.destinationUrn == asset_urn:
            asset.destinationUrn = new_urn
    format_urn = f"urn:li:structuredProperty:{sp.qualified('distributionFormat')}"
    properties = asset_entity["structuredProperties"].properties
    properties[:] = [p for p in properties if p.propertyUrn != format_urn]
    if declared:
        properties.append(NS(propertyUrn=format_urn, values=[declared]))
    [outcome] = prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI)
    return outcome


def _format_warnings(outcome) -> list[str]:
    return [
        i.message
        for i in outcome.dataset.issues
        if i.severity is Severity.WARNING
        and i.dataset_urn == TABLE_URN
        and i.datahub_field.startswith(sp.qualified("distributionFormat"))
        and i.rdf_property != "(référentiel)"
    ]


def test_table_without_a_format_is_exported_with_a_warning():
    outcome = _prepare(ASSET_URN)

    assert isinstance(outcome, Prepared), outcome.shacl.report_text
    [distribution] = outcome.graph.objects(None, DCAT.distribution)
    assert (distribution, DCT["format"], None) not in outcome.graph
    assert _format_warnings(outcome) == ["manquant"]


def test_sample_without_a_format_is_exported():
    outcome = _prepare(SAMPLE_URN)

    assert isinstance(outcome, Prepared), outcome.shacl.report_text
    [sample] = outcome.graph.objects(None, ADMS.sample)
    assert (sample, DCT["format"], None) not in outcome.graph


@pytest.mark.parametrize("asset_urn", [ASSET_URN, SAMPLE_URN])
def test_other_is_ignored_with_a_warning(asset_urn):
    outcome = _prepare(asset_urn, declared="Other")

    assert isinstance(outcome, Prepared), outcome.shacl.report_text
    [warning] = [i for i in outcome.dataset.issues if 'valeur "Other" absente' in i.message]
    assert warning.dataset_urn == TABLE_URN
    assert "(Dataset " in warning.datahub_field  # le steward doit savoir quel asset corriger


@pytest.mark.parametrize(("extension", "warned"), [("json", False), ("ndjson", True)])
def test_only_ndjson_is_reported_as_replaced_by_json(extension, warned):
    urn = FILE_URN.format(extension)
    outcome = _prepare(ASSET_URN, new_urn=urn)

    [distribution] = outcome.graph.objects(None, DCAT.distribution)
    assert outcome.graph.value(distribution, DCT["format"]) == URIRef(
        "http://publications.europa.eu/resource/authority/file-type/JSON"
    )
    messages = [i.message for i in outcome.dataset.issues if i.dataset_urn == urn]
    assert any("ndjson" in message for message in messages) is warned


def test_declared_format_of_a_table_is_exported():
    outcome = _prepare(ASSET_URN, declared="CSV")

    [distribution] = outcome.graph.objects(None, DCAT.distribution)
    assert outcome.graph.value(distribution, DCT["format"]) == URIRef(
        "http://publications.europa.eu/resource/authority/file-type/CSV"
    )
    assert _format_warnings(outcome) == []


def test_every_format_offered_in_datahub_is_in_the_european_list():
    official = load_vocabularies().concepts

    assert [code for code, uri in v.FILE_TYPE.code_to_uri.items() if uri not in official] == []
