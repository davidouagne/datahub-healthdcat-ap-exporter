"""Valeurs saisies inutilisables (#279) : elles comptent comme absentes et n'arrêtent
jamais le lot. Les règles propres à une structured property sont dans test_sp_reader.py."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from dh_healthdcat.mapping.namespaces import DCT, HEALTHDCATAP
from dh_healthdcat.model import Severity
from dh_healthdcat.pipeline import Prepared, Rejected, Unreadable, prepare
from tests.fixtures.fake_datahub import ASSET_URN, BASE_URI, DATAPRODUCT_URN, build_context

SECOND_URN = "urn:li:dataProduct:second"
MICROSECONDS = 1_780_000_000_000_000  # au lieu de millisecondes


def _prepare(ctx, *urns: str):
    return list(prepare(ctx, urns or [DATAPRODUCT_URN], base_uri=BASE_URI))


def _about(outcome, field: str) -> list[tuple[Severity, str]]:
    return [(i.severity, i.message) for i in outcome.issues if field in i.datahub_field]


@pytest.mark.parametrize("name", ["hdabName", "accessRights"])
def test_blank_required_field_excludes_the_dataset_with_one_error(name):
    ctx = build_context()
    ctx.source.data_product().set_sp(name, "   ")

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Rejected)
    assert _about(outcome, name) == [(Severity.ERROR, "manquant")]


def test_blank_description_excludes_the_dataset():
    ctx = build_context()
    ctx.source.data_product().set_description("  ")

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Rejected)
    assert (Severity.ERROR, "manquant") in _about(outcome, "dataProductProperties.description")


def test_blank_title_makes_the_data_product_unreadable():
    ctx = build_context()
    ctx.source.data_product().set_title("  ")

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Unreadable)


def test_blank_provenance_is_not_exported():
    ctx = build_context()
    ctx.source.data_product().set_sp("provenance", "  ")

    [outcome] = _prepare(ctx)

    assert outcome.dataset.provenance is None


def test_blank_asset_texts_count_as_missing():
    ctx = build_context()
    asset = ctx.source.asset()
    asset.set_title(" ")
    asset.set_descriptions(ingested="Ressources FHIR", edited="  ")
    asset.set_sp("distributionFormat", " ")

    [outcome] = _prepare(ctx)

    [distribution] = outcome.dataset.distributions
    assert distribution.title == "sharing_layer_Patient.ndjson"
    assert distribution.description == "Ressources FHIR"
    assert distribution.format_uri is None


def test_invalid_timestamp_is_ignored_and_the_batch_goes_on():
    ctx = build_context()
    ctx.source.copy_data_product(SECOND_URN, title="Second")
    ctx.source.asset().set_last_modified(MICROSECONDS)
    ctx.source.asset().set_created(MICROSECONDS)

    outcomes = _prepare(ctx, DATAPRODUCT_URN, SECOND_URN)

    assert [type(o) for o in outcomes] == [Prepared, Prepared]
    [distribution] = outcomes[0].dataset.distributions
    assert (distribution.issued, distribution.modified) == (None, None)
    warnings = [i for i in outcomes[0].issues if "horodatage" in i.message]
    assert [(i.rdf_property, i.datahub_field) for i in warnings] == [
        ("dct:issued", "datasetProperties.created.time"),
        ("dct:modified", "datasetProperties.lastModified.time"),
    ]
    assert {(i.severity, i.dataset_urn) for i in warnings} == {(Severity.WARNING, ASSET_URN)}
    assert str(MICROSECONDS) in warnings[0].message


def test_valid_timestamp_keeps_its_milliseconds():
    ctx = build_context()
    ctx.source.asset().set_last_modified(1_780_000_000_123)

    [outcome] = _prepare(ctx)

    [distribution] = outcome.dataset.distributions
    assert distribution.modified == datetime(2026, 5, 28, 20, 26, 40, 123_000, tzinfo=UTC)


def test_negative_size_is_ignored_with_a_warning():
    ctx = build_context()
    ctx.source.set_size(-5)

    [outcome] = _prepare(ctx)

    [distribution] = outcome.dataset.distributions
    assert distribution.byte_size is None
    assert _about(outcome, "datasetProfile.sizeInBytes") == [
        (Severity.WARNING, "entier positif ou nul attendu, valeur ignorée (-5)")
    ]


@pytest.mark.parametrize("second", ["https://x.fr/b", "voir le wiki"])
def test_ambiguous_optional_field_is_absent_and_the_dataset_is_exported(second):
    ctx = build_context()
    ctx.source.asset().set_sp("downloadUrl", "https://x.fr/a", second)

    [outcome] = _prepare(ctx)

    assert isinstance(outcome, Prepared)
    assert outcome.dataset.distributions[0].download_url is None
    [warning] = [i for i in outcome.issues if "downloadUrl" in i.datahub_field]
    assert (warning.severity, warning.dataset_urn) == (Severity.WARNING, ASSET_URN)
    assert "https://x.fr/a" in warning.message
    assert second in warning.message


def test_ambiguous_required_field_excludes_the_dataset_whatever_the_order():
    def issues(*values: str) -> list[str]:
        ctx = build_context()
        ctx.source.data_product().set_sp("accessRights", *values)
        [outcome] = _prepare(ctx)
        assert isinstance(outcome, Rejected)
        assert [severity for severity, _ in _about(outcome, "accessRights")] == [
            Severity.WARNING,
            Severity.ERROR,
        ]
        return [str(issue) for issue in outcome.issues]

    assert issues("PUBLIC", "NON_PUBLIC") == issues("NON_PUBLIC", "PUBLIC")


BOUNDS = [
    ("minTypicalAge", "maxTypicalAge", 5.0, 90.0, HEALTHDCATAP.minTypicalAge),
    ("temporalCoverageStart", "temporalCoverageEnd", "2020-01-01", "2024-12-31", DCT.temporal),
    (
        "retentionPeriodStart",
        "retentionPeriodEnd",
        "2020-01-01",
        "2024-12-31",
        HEALTHDCATAP.retentionPeriod,
    ),
]


def _prepare_bounds(start: str, end: str, low, high):
    ctx = build_context()
    data_product = ctx.source.data_product()
    data_product.set_sp(start, *([] if low is None else [low]))
    data_product.set_sp(end, *([] if high is None else [high]))
    [outcome] = _prepare(ctx)
    assert isinstance(outcome, Prepared)
    return outcome


@pytest.mark.parametrize(("start", "end", "low", "high", "predicate"), BOUNDS)
def test_reversed_bounds_are_both_ignored_with_one_warning(start, end, low, high, predicate):
    outcome = _prepare_bounds(start, end, high, low)

    assert list(outcome.graph.objects(None, predicate)) == []
    assert list(outcome.graph.objects(None, HEALTHDCATAP.maxTypicalAge)) == []
    [(severity, message)] = _about(outcome, start)
    assert severity is Severity.WARNING
    assert message.startswith("bornes inversées, toutes deux ignorées")
    assert _about(outcome, end) == [(severity, message)]


@pytest.mark.parametrize(("start", "end", "low", "high", "predicate"), BOUNDS)
@pytest.mark.parametrize("kept", ["ordonnées", "égales", "début seul", "fin seule"])
def test_other_bounds_are_exported(start, end, low, high, predicate, kept):
    values = {
        "ordonnées": (low, high),
        "égales": (low, low),
        "début seul": (low, None),
        "fin seule": (None, high),
    }[kept]

    outcome = _prepare_bounds(start, end, *values)

    dataset = outcome.dataset
    period = {
        "temporalCoverageStart": dataset.temporal,
        "retentionPeriodStart": dataset.retention_period,
    }.get(start)
    if period is None:
        read = (dataset.min_typical_age, dataset.max_typical_age)
    else:
        read = tuple(day and day.isoformat() for day in (period.start_date, period.end_date))
    assert read == values
    assert _about(outcome, start) == []
    assert _about(outcome, end) == []
