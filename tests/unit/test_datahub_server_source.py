"""Adapter du serveur DataHub (`reader/graph.py::DataHubServerSource`) : ce qu'il demande au
client `acryl-datahub`, et ce qu'il retient de ses réponses. Les
tests du reste du code passent par le double de `DataHubSource`
(`tests/fixtures/fake_datahub.py`)."""

from __future__ import annotations

from typing import Any

import pytest
from datahub.metadata import schema_classes as dh

from dh_healthdcat.reader.graph import (
    ASPECTS_READ,
    DataHubServerSource,
    DataProductQuery,
    PropertyDefinition,
    ReadContext,
    ServerInfo,
)

PRODUCT = "urn:li:dataProduct:p"
ASSET = "urn:li:dataset:(urn:li:dataPlatform:s3,a,PROD)"


class FakeClient:
    """Les méthodes de `DataHubGraph` dont l'adapter a besoin, avec des réponses fixées."""

    def __init__(self) -> None:
        self.config: dict[str, Any] | Exception = {}
        self.search_results: dict[str, list[str]] = {}  # par type d'entité
        self.aspects: dict[str, Any] = {}  # par URN
        self.profiles: dict[str, dh.DatasetProfileClass] = {}
        self.searches: list[tuple[list[str], Any]] = []
        self.requested: dict[str, list[str]] = {}

    def get_entity_semityped(self, entity_urn, aspects=None):
        self.requested[entity_urn] = aspects
        return self.aspects.get(entity_urn, {})

    def get_aspect(self, entity_urn, aspect_type, version=0):
        return self.aspects.get(entity_urn)

    def get_latest_timeseries_value(self, entity_urn, aspect_type, filter_criteria_map):
        assert aspect_type is dh.DatasetProfileClass
        return self.profiles.get(entity_urn)

    def get_urns_by_filter(self, *, entity_types=None, extra_or_filters=None):
        self.searches.append((entity_types, extra_or_filters))
        return iter(self.search_results.get(entity_types[0], []))

    def get_config(self):
        if isinstance(self.config, Exception):
            raise self.config
        return self.config


@pytest.fixture
def client() -> FakeClient:
    return FakeClient()


@pytest.fixture
def source(client) -> DataHubServerSource:
    return DataHubServerSource(client)


@pytest.mark.parametrize(("urn", "entity_type"), [(PRODUCT, "dataProduct"), (ASSET, "dataset")])
def test_requests_only_the_aspects_read_for_the_entity_type(client, source, urn, entity_type):
    client.aspects[urn] = {"status": dh.StatusClass(removed=False)}

    assert source.get_entity(urn) == client.aspects[urn]
    assert client.requested[urn] == list(ASPECTS_READ[entity_type])


def test_reads_the_latest_dataset_profile(client, source):
    client.profiles[ASSET] = dh.DatasetProfileClass(timestampMillis=0, sizeInBytes=12)

    assert source.get_dataset_profile(ASSET) is client.profiles[ASSET]
    assert source.get_dataset_profile("urn:li:dataset:autre") is None


class TestFindDataProductUrns:
    def test_searches_data_products_once_with_the_translated_filter(self, client, source):
        client.search_results["dataProduct"] = [PRODUCT]

        found = source.find_data_product_urns(DataProductQuery(tags=("urn:li:tag:a",)))

        assert list(found) == [PRODUCT]
        translated = [
            {"and": [{"field": "tags", "condition": "EQUAL", "values": ["urn:li:tag:a"]}]}
        ]
        assert client.searches == [(["dataProduct"], translated)]

    def test_an_empty_query_searches_without_filter(self, client, source):
        source.find_data_product_urns(DataProductQuery())

        assert client.searches == [(["dataProduct"], None)]


class TestServerInfo:
    def test_reads_version_from_config(self, client, source):
        client.config = {
            "versions": {"acryldata/datahub": {"version": "v1.7.0.1"}},
            "datahub": {"serverEnv": "core"},
        }

        assert source.get_server_info() == ServerInfo(version="v1.7.0.1")

    def test_cloud_is_any_non_core_server_env(self, client, source):
        client.config = {
            "versions": {"acryldata/datahub": {"version": "v0.3.12"}},
            "datahub": {"serverEnv": "cloud"},
        }

        assert source.get_server_info() == ServerInfo(version="v0.3.12", is_cloud=True)

    def test_missing_version(self, client, source):
        client.config = {"datahub": {"serverEnv": "core"}}

        assert source.get_server_info() == ServerInfo(version=None)

    def test_unreachable_config_does_not_raise(self, client, source):
        client.config = ConnectionError("refused")

        assert source.get_server_info() == ServerInfo(version=None, unreachable=True)


class TestPropertyDefinitions:
    def _define(self, client, urn: str, qualified_name, **optional) -> None:
        client.search_results.setdefault("structuredProperty", []).append(urn)
        definition = dh.StructuredPropertyDefinitionClass(
            qualifiedName=qualified_name or "",
            valueType="urn:li:dataType:datahub.string",
            entityTypes=["urn:li:entityType:datahub.dataProduct"],
            **optional,
        )
        if qualified_name is None:
            definition.qualifiedName = None
        client.aspects[urn] = definition

    def test_are_indexed_by_qualified_name(self, client, source):
        urn = "urn:li:structuredProperty:x"
        self._define(client, urn, "healthdcatap.x", cardinality="MULTIPLE")

        assert source.get_property_definitions() == {
            "healthdcatap.x": PropertyDefinition(
                qualified_name="healthdcatap.x",
                urn=urn,
                value_type="urn:li:dataType:datahub.string",
                cardinality="MULTIPLE",
                entity_types=("urn:li:entityType:datahub.dataProduct",),
            )
        }

    def test_a_definition_without_cardinality_is_single(self, client, source):
        self._define(client, "urn:li:structuredProperty:x", "healthdcatap.x")
        client.aspects["urn:li:structuredProperty:x"].cardinality = None

        assert source.get_property_definitions()["healthdcatap.x"].cardinality == "SINGLE"

    def test_a_definition_without_qualified_name_is_ignored(self, client, source):
        self._define(client, "urn:li:structuredProperty:z", None)

        assert source.get_property_definitions() == {}

    def test_are_loaded_once_by_the_context(self, client, source):
        self._define(client, "urn:li:structuredProperty:x", "healthdcatap.x")
        ctx = ReadContext(source=source)

        assert ctx.property_definitions is ctx.property_definitions
        assert len(client.searches) == 1
