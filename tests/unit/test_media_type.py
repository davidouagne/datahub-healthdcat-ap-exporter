"""`dcat:mediaType` déduit du format d'un asset (#345)."""

from __future__ import annotations

import pytest
from rdflib import URIRef

from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.mapping.namespaces import ADMS, DCAT, DCT
from dh_healthdcat.pipeline import Prepared, prepare
from tests.fixtures.fake_datahub import (
    ASSET_URN,
    BASE_URI,
    DATAPRODUCT_URN,
    SAMPLE_URN,
    build_context,
)

FILE_TYPE = "http://publications.europa.eu/resource/authority/file-type/"
IANA = "http://www.iana.org/assignments/media-types/"


def _exported(asset_urn: str, declared: str | None) -> tuple[set, set]:
    """(`dct:format`, `dcat:mediaType`) de l'asset exporté avec ce format."""

    ctx = build_context()
    ctx.source.asset(asset_urn).set_sp("distributionFormat", *([declared] if declared else []))
    [outcome] = prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI)
    assert isinstance(outcome, Prepared), outcome.shacl.report_text
    predicate = ADMS.sample if asset_urn == SAMPLE_URN else DCAT.distribution
    [node] = outcome.graph.objects(None, predicate)
    return (
        set(outcome.graph.objects(node, DCT["format"])),
        set(outcome.graph.objects(node, DCAT.mediaType)),
    )


@pytest.mark.parametrize("asset_urn", [ASSET_URN, SAMPLE_URN])
@pytest.mark.parametrize(
    ("code", "media_type"),
    [
        ("CSV", "text/csv"),
        ("JSON", "application/json"),
        ("PARQUET", "application/vnd.apache.parquet"),
        # La table donne aussi `application/x-gzip`, qui n'est pas enregistré à l'IANA.
        ("GZIP", "application/gzip"),
    ],
)
def test_format_gives_its_media_type(asset_urn, code, media_type):
    assert _exported(asset_urn, code) == ({URIRef(FILE_TYPE + code)}, {URIRef(IANA + media_type)})


@pytest.mark.parametrize(
    "code",
    [
        "REST",  # `arcgis_rest`, qui n'est pas un type de média
        "SHP",  # `application/x-shapefile`, non enregistré
        "MPEG4",  # plusieurs types : `application/mp4`, `audio/mp4`, `video/mp4`
    ],
)
def test_format_without_a_single_iana_type_has_no_media_type(code):
    assert _exported(ASSET_URN, code) == ({URIRef(FILE_TYPE + code)}, set())


def test_asset_without_a_format_has_no_media_type():
    assert _exported(ASSET_URN, None) == (set(), set())


def test_every_media_type_belongs_to_a_format_offered_in_datahub():
    assert set(v.load("MediaType").codes) <= set(v.load("FileType").codes)
