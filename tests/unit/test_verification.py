"""verification.verify() face au double du Catalogue HDH : la commande `verify-hdh`, avec de
vraies relectures, est testée dans test_cli_verify_hdh.py."""

from __future__ import annotations

import pytest

from dh_healthdcat.emit.push_registry import PushRegistry
from dh_healthdcat.hdh_catalog import HdhCatalogError
from dh_healthdcat.pipeline import push
from dh_healthdcat.verification import CheckFailed, Compared, verify
from tests.fixtures.fake_datahub import BASE_URI, DATAPRODUCT_URN, build_context
from tests.fixtures.fake_hdh import InMemoryHdhCatalog

OTHER_URN = "urn:li:dataProduct:autre"


@pytest.fixture
def hdh():
    return InMemoryHdhCatalog()


@pytest.fixture
def registry(tmp_path, hdh):
    """Deux jeux envoyés à `hdh`."""

    ctx = build_context()
    ctx.source.copy_data_product(OTHER_URN, title="Autre jeu")
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")
    list(push(ctx, [DATAPRODUCT_URN, OTHER_URN], target=hdh, registry=registry, base_uri=BASE_URI))
    return registry


def test_a_failed_reading_only_concerns_its_own_dataset(registry, hdh):
    hdh.fail("read_turtle", HdhCatalogError(500, "panne"))

    first, second = verify(registry, hdh)

    assert isinstance(first, CheckFailed)
    assert "panne" in first.error
    assert isinstance(second, Compared)


def test_an_error_that_is_not_from_the_hdh_stops_the_verification(registry, hdh):
    hdh.fail("read_turtle", RuntimeError("bug"))

    with pytest.raises(RuntimeError, match="bug"):
        list(verify(registry, hdh))
