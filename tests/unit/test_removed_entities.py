"""Éléments supprimés dans DataHub (`status.removed`, ADR-0008, #301)."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

import dh_healthdcat.cli as cli_module
from dh_healthdcat.mapping.namespaces import DCT
from dh_healthdcat.model import Severity
from dh_healthdcat.pipeline import Prepared, Rejected, Unreadable, prepare
from tests.fixtures.fake_datahub import (
    ASSET_URN,
    BASE_URI,
    DATAPRODUCT_URN,
    SAMPLE_URN,
    build_context,
)

PARENT_URN = "urn:li:dataProduct:parent"
OTHER_URN = "urn:li:dataProduct:autre"
OTHER_ASSET_URN = "urn:li:dataset:(urn:li:dataPlatform:s3,autre.csv,PROD)"


def _prepare(ctx, *urns: str):
    return list(prepare(ctx, urns or [DATAPRODUCT_URN], base_uri=BASE_URI))


def test_removed_data_product_is_unreadable_until_it_is_restored():
    ctx = build_context()
    ctx.source.data_product().set_removed(True)

    [removed] = _prepare(ctx)

    assert isinstance(removed, Unreadable)
    assert "supprimé dans DataHub" in removed.reason

    ctx = build_context()
    ctx.source.data_product().set_removed(False)
    [restored] = _prepare(ctx)
    assert isinstance(restored, Prepared)


@pytest.mark.parametrize("asset_urn", [ASSET_URN, SAMPLE_URN])
def test_removed_asset_still_cited_excludes_only_its_data_product(asset_urn):
    ctx = build_context()
    ctx.source.copy_asset(OTHER_ASSET_URN, title="Autre")
    ctx.source.copy_data_product(OTHER_URN, title="Autre").replace_asset(asset_urn, OTHER_ASSET_URN)
    ctx.source.asset(asset_urn).set_removed(True)

    citing, other = _prepare(ctx, DATAPRODUCT_URN, OTHER_URN)

    assert isinstance(citing, Rejected)
    [error] = [i for i in citing.issues if i.severity is Severity.ERROR]
    assert error.dataset_urn == asset_urn
    assert "supprimé dans DataHub" in error.message
    assert "retirer" in error.message
    assert "restaurer" in error.message
    assert isinstance(other, Prepared)


def test_restored_asset_is_exported():
    ctx = build_context()
    ctx.source.asset().set_removed(False)

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    assert [d.source_urn for d in outcome.dataset.distributions] == [ASSET_URN]


def test_removed_asset_outside_the_output_ports_is_not_an_issue():
    ctx = build_context()
    ctx.source.copy_asset(OTHER_ASSET_URN, title="Hors port").set_removed(True)
    ctx.source.data_product().add_asset(OTHER_ASSET_URN)
    ctx.source.data_product().set_output_ports(ASSET_URN)

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    assert [i for i in outcome.issues if i.dataset_urn == OTHER_ASSET_URN] == []


def test_removed_data_product_named_by_urn_is_ignored_with_exit_code_1(tmp_path, monkeypatch):
    ctx = build_context()
    ctx.source.data_product().set_removed(True)
    monkeypatch.setattr(cli_module, "from_env", lambda: ctx)
    output = tmp_path / "out.ttl"

    result = CliRunner().invoke(
        cli_module.app,
        ["export-file", "--base-uri", BASE_URI, "--output", str(output), "--urn", DATAPRODUCT_URN],
    )

    assert result.exit_code == 1
    assert f"IGNORÉ {DATAPRODUCT_URN}" in result.output


@pytest.mark.parametrize("removed", [True, False])
def test_removed_parent_is_not_cited_and_the_dataset_is_exported(removed):
    ctx = build_context()
    ctx.source.copy_data_product(PARENT_URN, title="Parent").set_removed(removed)
    ctx.source.data_product().set_parent(PARENT_URN)

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    relations = [str(o) for o in outcome.graph.objects(None, DCT.relation)]
    issues = [
        (i.severity, i.dataset_urn, i.rdf_property)
        for i in outcome.issues
        if "parentDataProduct" in i.datahub_field
    ]
    if removed:
        assert relations == []
        assert issues == [(Severity.WARNING, DATAPRODUCT_URN, "dct:relation")]
    else:
        assert relations == [f"{BASE_URI}/dataset/parent"]
        assert issues == []


def test_parent_that_no_longer_exists_is_not_cited():
    """Effacé définitivement : DataHub répond, mais sans aucune propriété."""

    ctx = build_context()
    ctx.source.data_product().set_parent(PARENT_URN)

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    assert list(outcome.graph.objects(None, DCT.relation)) == []
    [issue] = [i for i in outcome.issues if "parentDataProduct" in i.datahub_field]
    assert (issue.severity, issue.dataset_urn) == (Severity.WARNING, DATAPRODUCT_URN)
    assert "introuvable" in issue.message
