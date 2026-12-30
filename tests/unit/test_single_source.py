"""Une seule source DataHub par information (ADR-0008, #297) : une autre source, même
remplie, ne remplace jamais une valeur absente ou invalide."""

from __future__ import annotations

import pytest
from rdflib import URIRef

from dh_healthdcat.mapping.namespaces import ADMS, DCAT, DCT, VCARD
from dh_healthdcat.model import Severity
from dh_healthdcat.pipeline import Prepared, Rejected, prepare
from dh_healthdcat.reader.graph import ASPECTS_READ
from tests.fixtures.fake_datahub import (
    ASSET_URN,
    BASE_URI,
    DATAPRODUCT_URN,
    SAMPLE_URN,
    build_context,
)

STATUS = "http://publications.europa.eu/resource/authority/distribution-status"


def _prepare(ctx):
    [outcome] = prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI)
    return outcome


def _errors(outcome) -> list[tuple[str, str]]:
    return [(i.rdf_property, i.dataset_urn) for i in outcome.issues if i.severity is Severity.ERROR]


@pytest.mark.parametrize("access_url", [(), ("www.x.fr",)])
def test_external_url_never_replaces_the_access_url_of_a_distribution(access_url):
    ctx = build_context()
    asset = ctx.source.asset(ASSET_URN)
    asset.set_sp("accessUrl", *access_url)
    asset.set_external_url("https://x.fr/a")

    outcome = _prepare(ctx)

    assert isinstance(outcome, Rejected)
    assert _errors(outcome) == [("dcat:accessURL", ASSET_URN)]


def test_external_url_never_replaces_the_access_url_of_a_sample():
    ctx = build_context()
    sample = ctx.source.asset(SAMPLE_URN)
    sample.set_sp("accessUrl")
    sample.set_external_url("https://x.fr/a")

    outcome = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    assert list(outcome.graph.objects(None, ADMS.sample)) == []


@pytest.mark.parametrize(
    ("entered", "expected"), [(["COMPLETED"], [URIRef(f"{STATUS}/COMPLETED")]), ([], [])]
)
def test_deprecation_never_changes_the_status(entered, expected):
    ctx = build_context()
    asset = ctx.source.asset()
    asset.set_sp("distributionStatus", *entered)
    asset.set_deprecated(True)

    outcome = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    assert list(outcome.graph.objects(None, ADMS.status)) == expected


@pytest.mark.parametrize("extension", ["csv", "json", "ndjson", "parquet", "xml"])
def test_format_is_never_deduced_from_the_technical_name(extension):
    urn = f"urn:li:dataset:(urn:li:dataPlatform:s3,Patient.{extension},PROD)"
    ctx = build_context()
    ctx.source.rename_asset(ASSET_URN, urn).set_sp("distributionFormat")

    outcome = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    [distribution] = outcome.graph.objects(None, DCAT.distribution)
    assert outcome.graph.value(distribution, DCT["format"]) is None
    assert [
        (i.severity, i.message)
        for i in outcome.issues
        if (i.rdf_property, i.dataset_urn) == ("dct:format", urn)
    ] == [(Severity.WARNING, "manquant")]


def _about_the_contact_name(outcome) -> list[tuple[Severity, str]]:
    return [
        (i.severity, i.dataset_urn)
        for i in outcome.issues
        if i.datahub_field == "healthdcatap.contactPointName"
    ]


@pytest.mark.parametrize("access_rights", ["PUBLIC", "NON_PUBLIC"])
@pytest.mark.parametrize("name", [(), ("  ",)])
@pytest.mark.parametrize("missing", ["contactPointEmail", "contactPointUrl"])
def test_contact_point_without_a_name_is_exported_with_a_warning(access_rights, name, missing):
    """Un email ou une URL suffit à la Release 8, mais vCard demande un nom (#344)."""

    ctx = build_context()
    data_product = ctx.source.data_product()
    data_product.set_sp("accessRights", access_rights)
    data_product.set_sp("contactPointName", *name)
    data_product.set_sp(missing)

    outcome = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    [contact] = outcome.graph.objects(None, DCAT.contactPoint)
    assert outcome.graph.value(contact, VCARD.fn) is None
    assert _about_the_contact_name(outcome) == [(Severity.WARNING, DATAPRODUCT_URN)]


def test_named_contact_point_gives_no_warning():
    assert _about_the_contact_name(_prepare(build_context())) == []


def test_omitted_contact_point_does_not_ask_for_its_name():
    """Sans email ni URL, son propre avertissement dit déjà quoi remplir."""

    ctx = build_context()
    data_product = ctx.source.data_product()
    data_product.set_sp("accessRights", "PUBLIC")
    for name in ("contactPointName", "contactPointEmail", "contactPointUrl"):
        data_product.set_sp(name)

    assert _about_the_contact_name(_prepare(ctx)) == []


def test_glossary_terms_never_replace_the_tags():
    """Jeu NON_PUBLIC : `dcat:keyword` y est exigé."""

    ctx = build_context()
    ctx.source.data_product().set_tags()
    ctx.source.data_product().set_glossary_terms("urn:li:glossaryTerm:sejour")

    outcome = _prepare(ctx)

    assert isinstance(outcome, Rejected)
    assert _errors(outcome) == [("dcat:keyword", DATAPRODUCT_URN)]


def test_unused_aspects_are_not_requested():
    requested = {aspect for aspects in ASPECTS_READ.values() for aspect in aspects}

    assert requested.isdisjoint({"deprecation", "glossaryTerms", "glossaryTermInfo"})
