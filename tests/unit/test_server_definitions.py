"""SP remplie mais définie autrement sur le serveur DataHub (ADR-0008, #300) : ses valeurs
ne sont pas fiables, donc le DataProduct qui la remplit est exclu, et lui seul."""

from __future__ import annotations

import pytest

from dh_healthdcat import sp
from dh_healthdcat.model import Severity
from dh_healthdcat.pipeline import Prepared, Rejected, prepare
from tests.fixtures.fake_datahub import (
    ASSET_URN,
    BASE_URI,
    DATAPRODUCT_URN,
    SAMPLE_URN,
    build_context,
    redefine,
)

OTHER_URN = "urn:li:dataProduct:autre"
OTHER_ASSET_URN = "urn:li:dataset:(urn:li:dataPlatform:s3,autre.csv,PROD)"


def _prepare(ctx, *urns: str):
    return list(prepare(ctx, urns or [DATAPRODUCT_URN], base_uri=BASE_URI))


def _mismatches(outcome) -> list[tuple[Severity, str, str, str]]:
    return [
        (i.severity, i.dataset_urn, i.datahub_field, i.message)
        for i in outcome.issues
        if "définie autrement" in i.message
    ]


def test_only_the_data_product_whose_asset_fills_the_property_is_excluded():
    ctx = build_context()
    ctx.source.copy_asset(OTHER_ASSET_URN, title="Autre")
    ctx.source.copy_data_product(OTHER_URN, title="Autre").replace_asset(ASSET_URN, OTHER_ASSET_URN)
    ctx.source.asset(ASSET_URN).set_sp("downloadUrl", "https://x.fr/a")
    redefine(ctx, "downloadUrl", cardinality="MULTIPLE")

    filled, unfilled = _prepare(ctx, DATAPRODUCT_URN, OTHER_URN)

    assert isinstance(filled, Rejected)
    assert _mismatches(filled) == [
        (
            Severity.ERROR,
            ASSET_URN,
            sp.qualified("downloadUrl"),
            "définie autrement sur le serveur DataHub : cardinalité MULTIPLE au lieu de SINGLE",
        )
    ]
    assert isinstance(unfilled, Prepared)
    assert _mismatches(unfilled) == []


def test_property_read_twice_gives_one_error():
    """`datasetType` est lue en texte puis en URI."""

    ctx = build_context()
    redefine(ctx, "datasetType", cardinality="MULTIPLE", value_type="number")

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Rejected)
    [(severity, urn, field, message)] = _mismatches(outcome)
    assert (severity, urn, field) == (
        Severity.ERROR,
        DATAPRODUCT_URN,
        sp.qualified("datasetType"),
    )
    assert message.endswith("type number au lieu de string, cardinalité MULTIPLE au lieu de SINGLE")


def test_property_filled_by_several_assets_is_reported_for_each():
    ctx = build_context()
    redefine(ctx, "accessUrl", value_type="number")

    [outcome] = _prepare(ctx)

    assert [urn for _, urn, _, _ in _mismatches(outcome)] == [ASSET_URN, SAMPLE_URN]


@pytest.mark.parametrize(
    ("name", "server_type"), [("acronym", "rich_text"), ("provenance", "string")]
)
def test_string_and_rich_text_are_equivalent(name, server_type):
    ctx = build_context()
    ctx.source.data_product().set_sp(name, "Texte")
    redefine(ctx, name, value_type=server_type)

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    assert _mismatches(outcome) == []


@pytest.mark.parametrize("values", [(), ("  ",)])
def test_property_left_empty_never_excludes_the_dataset(values):
    ctx = build_context()
    ctx.source.data_product().set_sp("acronym", *values)
    redefine(ctx, "acronym", cardinality="MULTIPLE")

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    assert _mismatches(outcome) == []


def test_incomplete_sample_still_excludes_the_dataset():
    """D5 vaut pour tout asset lu, même un échantillon omis faute de `accessUrl`."""

    ctx = build_context()
    ctx.source.asset(SAMPLE_URN).set_sp("accessUrl")
    ctx.source.asset(SAMPLE_URN).set_sp("downloadUrl", "https://x.fr/a")
    redefine(ctx, "downloadUrl", cardinality="MULTIPLE")

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Rejected)
    assert [urn for _, urn, _, _ in _mismatches(outcome)] == [SAMPLE_URN]


def test_asset_outside_the_output_ports_is_not_checked():
    ctx = build_context()
    ctx.source.copy_asset(OTHER_ASSET_URN, title="Hors port").set_sp(
        "downloadUrl", "https://x.fr/a"
    )
    ctx.source.data_product().add_asset(OTHER_ASSET_URN)
    ctx.source.data_product().set_output_ports(ASSET_URN)
    redefine(ctx, "downloadUrl", cardinality="MULTIPLE")

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Prepared)


@pytest.mark.parametrize("urn", [DATAPRODUCT_URN, ASSET_URN])
def test_property_unknown_to_the_server_is_a_warning_only(urn):
    name = "acronym" if urn == DATAPRODUCT_URN else "downloadUrl"
    ctx = build_context()
    entity = ctx.source.data_product() if urn == DATAPRODUCT_URN else ctx.source.asset(urn)
    entity.set_sp(name, "https://x.fr/a")
    del ctx.property_definitions[sp.qualified(name)]

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    [issue] = [i for i in outcome.issues if i.datahub_field == sp.qualified(name)]
    assert (issue.severity, issue.dataset_urn) == (Severity.WARNING, urn)
    assert "absente du référentiel" in issue.message
