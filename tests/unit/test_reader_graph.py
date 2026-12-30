"""reader/graph.py : caches de `ReadContext`, fabriques de connexion `from_env`/`from_config`
et traduction des filtres. L'adapter du serveur est testé dans
`test_datahub_server_source.py`."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from dh_healthdcat.reader.graph import (
    DataProductQuery,
    ServerInfo,
    from_config,
    from_env,
    to_datahub_filter,
)
from tests.fixtures.fake_datahub import ALL_DATAPRODUCT_URNS, DATAPRODUCT_URN, build_context


def _client(**attributes):
    """Client DataHub reconnaissable à la version de serveur qu'il lit."""

    config = {"versions": {"acryldata/datahub": {"version": "v1.9.9"}}}
    return NS(get_config=lambda: config, **attributes)


def test_from_env_reads_through_the_default_graph(monkeypatch):
    monkeypatch.setattr("datahub.ingestion.graph.client.get_default_graph", _client)

    assert from_env().server_info() == ServerInfo(version="v1.9.9")


def test_from_config_connects_to_the_server_with_the_token(monkeypatch):
    configs = []

    def connect(config):
        configs.append(config)
        return _client()

    monkeypatch.setattr("datahub.ingestion.graph.client.DataHubGraph", connect)

    ctx = from_config("https://gms.test", token="tok")

    assert ctx.server_info() == ServerInfo(version="v1.9.9")
    assert [(c.server, c.token) for c in configs] == [("https://gms.test", "tok")]


class TestToDatahubFilter:
    """Forme brute `extra_or_filters` produite via `FilterDsl` — la zone la plus
    fragile d'une version d'acryl-datahub à l'autre, d'où des attentes exactes."""

    def test_empty_query_returns_none(self):
        assert to_datahub_filter(DataProductQuery()) is None

    def test_domain_only(self):
        assert to_datahub_filter(DataProductQuery(domains=("urn:li:domain:d1",))) == [
            {"and": [{"field": "domains", "condition": "EQUAL", "values": ["urn:li:domain:d1"]}]}
        ]

    def test_tags_any_is_a_single_or_rule(self):
        # tag_mode="any" (défaut) : une seule règle multi-valeurs, OU implicite
        # au niveau de la recherche — reproduit exactement le comportement v0.
        query = DataProductQuery(tags=("urn:li:tag:a", "urn:li:tag:b"))
        assert to_datahub_filter(query) == [
            {
                "and": [
                    {
                        "field": "tags",
                        "condition": "EQUAL",
                        "values": ["urn:li:tag:a", "urn:li:tag:b"],
                    }
                ]
            }
        ]

    def test_tags_all_is_one_rule_per_tag_anded(self):
        query = DataProductQuery(tags=("urn:li:tag:a", "urn:li:tag:b"), tag_mode="all")
        assert to_datahub_filter(query) == [
            {
                "and": [
                    {"field": "tags", "condition": "EQUAL", "values": ["urn:li:tag:a"]},
                    {"field": "tags", "condition": "EQUAL", "values": ["urn:li:tag:b"]},
                ]
            }
        ]

    def test_exclude_tags_is_a_single_negated_rule(self):
        assert to_datahub_filter(DataProductQuery(exclude_tags=("urn:li:tag:x",))) == [
            {
                "and": [
                    {
                        "field": "tags",
                        "condition": "EQUAL",
                        "values": ["urn:li:tag:x"],
                        "negated": True,
                    }
                ]
            }
        ]

    def test_domain_and_tag_combine_with_and(self):
        query = DataProductQuery(domains=("urn:li:domain:d1",), tags=("urn:li:tag:a",))
        assert to_datahub_filter(query) == [
            {
                "and": [
                    {"field": "domains", "condition": "EQUAL", "values": ["urn:li:domain:d1"]},
                    {"field": "tags", "condition": "EQUAL", "values": ["urn:li:tag:a"]},
                ]
            }
        ]


class TestFindDataProductUrns:
    def test_searches_once_and_sorts_the_result(self):
        ctx = build_context()
        result = ctx.find_data_product_urns(DataProductQuery(tags=("urn:li:tag:a",)))

        assert result == sorted(ALL_DATAPRODUCT_URNS)
        assert ctx.source.queries == [DataProductQuery(tags=("urn:li:tag:a",))]
        assert ctx.source.entities_requested == []


class TestGetEntity:
    def test_reading_an_aspect_absent_from_aspects_read_fails(self):
        """Garde-fou du double de test (#142) : DataHub ne rendrait pas cet aspect."""

        with pytest.raises(AssertionError, match="ASPECTS_READ"):
            build_context().get_entity(DATAPRODUCT_URN).get("ownership")

    def test_entity_is_fetched_once(self):
        ctx = build_context()
        ctx.get_entity(DATAPRODUCT_URN)
        ctx.get_entity(DATAPRODUCT_URN)

        assert ctx.source.entities_requested == [DATAPRODUCT_URN]

    def test_undeclared_entity_type_fails_loudly(self):
        with pytest.raises(ValueError, match="ASPECTS_READ"):
            build_context().get_entity("urn:li:corpuser:jdoe")

    def test_invalid_urn_is_rejected(self):
        with pytest.raises(ValueError, match="URN DataHub invalide"):
            build_context().get_entity("pas-une-urn")
