"""pipeline.prepare — docs/specs/feature-export-pipeline.md.

`prepare()` est le seam unique traversé par `export-file`, `push-hdh` et les
tests : lecture -> mapping -> validation SHACL -> décision, produisant une
séquence d'outcomes typés (Prepared / Unreadable / Rejected) plutôt que
d'écrire directement sur le terminal. La politique d'exclusion (strict/non
strict) est un paramètre de `prepare()`, pas une divergence entre deux
boucles."""

from __future__ import annotations

from dataclasses import replace

from rdflib import RDF, Graph, URIRef

from dh_healthdcat import pipeline
from dh_healthdcat.mapping.namespaces import ADMS, DCAT, DCT
from dh_healthdcat.model import Severity, has_errors
from dh_healthdcat.pipeline import Prepared, Rejected, Unreadable, prepare
from dh_healthdcat.reader.dataproduct import read_data_product
from dh_healthdcat.validate.shacl import validate_graph
from tests.fixtures.fake_datahub import (
    ALL_DATAPRODUCT_URNS,
    ASSET_URN,
    BASE_URI,
    DATAPRODUCT_URN,
    NONCONFORMING_DATAPRODUCT_URN,
    SAMPLE_URN,
    UNREADABLE_DATAPRODUCT_URN,
    build_context,
)


def test_mixed_batch_yields_one_typed_outcome_per_dataproduct_in_order():
    ctx = build_context()

    outcomes = list(prepare(ctx, ALL_DATAPRODUCT_URNS, base_uri=BASE_URI))

    assert [type(o) for o in outcomes] == [Prepared, Unreadable, Rejected]
    assert [o.urn for o in outcomes] == ALL_DATAPRODUCT_URNS


def test_valid_dataproduct_is_prepared_with_a_conforming_graph():
    ctx = build_context()

    [outcome] = list(prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI))

    assert isinstance(outcome, Prepared)
    assert outcome.shacl.conforms is True
    assert has_errors(outcome.issues) is False
    assert len(outcome.graph) > 0


def test_unreadable_dataproduct_carries_the_reader_reason():
    ctx = build_context()

    [outcome] = list(prepare(ctx, [UNREADABLE_DATAPRODUCT_URN], base_uri=BASE_URI))

    assert isinstance(outcome, Unreadable)
    assert UNREADABLE_DATAPRODUCT_URN in outcome.reason


def test_strict_nonconforming_dataproduct_is_rejected_with_its_shacl_report():
    ctx = build_context()

    [outcome] = list(prepare(ctx, [NONCONFORMING_DATAPRODUCT_URN], base_uri=BASE_URI, strict=True))

    assert isinstance(outcome, Rejected)
    assert outcome.shacl.conforms is False
    assert has_errors(outcome.issues) is True


def test_non_strict_nonconforming_dataproduct_is_prepared_but_keeps_its_report():
    """story 4 : --no-strict force l'inclusion sans perdre le rapport
    d'issues ni le résultat SHACL — utile pour un export exploratoire."""

    ctx = build_context()

    [outcome] = list(prepare(ctx, [NONCONFORMING_DATAPRODUCT_URN], base_uri=BASE_URI, strict=False))

    assert isinstance(outcome, Prepared)
    assert outcome.shacl.conforms is False
    assert has_errors(outcome.issues) is True
    assert any(i.severity is Severity.ERROR for i in outcome.issues)


def test_regression_one_invalid_dataproduct_does_not_exclude_the_others():
    """Non-régression du correctif c244eff : un DataProduct invalide est
    exclu, pas le lot entier — les autres jeux sélectionnés restent Prepared."""

    ctx = build_context()

    outcomes = list(
        prepare(
            ctx,
            [NONCONFORMING_DATAPRODUCT_URN, DATAPRODUCT_URN, UNREADABLE_DATAPRODUCT_URN],
            base_uri=BASE_URI,
        )
    )

    by_urn = {o.urn: o for o in outcomes}
    assert isinstance(by_urn[DATAPRODUCT_URN], Prepared)
    assert isinstance(by_urn[NONCONFORMING_DATAPRODUCT_URN], Rejected)
    assert isinstance(by_urn[UNREADABLE_DATAPRODUCT_URN], Unreadable)


def test_outcome_gathers_the_issues_of_every_step_once_and_in_order():
    """Lecture, assets partagés, mapping, puis écriture (#270)."""

    ctx = build_context()
    other_urn = "urn:li:dataProduct:mon jeu"  # une espace : impossible à écrire
    ctx.source.copy_data_product(other_urn, title="Copie").set_sp("healthTheme", "inconnu")

    _, outcome = prepare(ctx, [DATAPRODUCT_URN, other_urn], base_uri=BASE_URI)

    assert len(outcome.issues) == len(set(outcome.issues))
    steps = {
        "lecture": 'valeur "inconnu" absente',
        "partage": f"asset {ASSET_URN} partagé avec le DataProduct",
        "mapping": "manquant",
        "écriture": "impossible à écrire",
    }
    messages = [i.message for i in outcome.issues]
    first = [next(k for k, m in enumerate(messages) if text in m) for text in steps.values()]
    assert first == sorted(first)
    assert "impossible à écrire" in messages[-1]


def test_non_finite_number_does_not_stop_the_batch():
    """#255 : une valeur infinie ne coûte que son champ, ni le jeu ni le lot."""

    ctx = build_context()
    ctx.source.data_product().set_sp("minTypicalAge", "inf")

    outcomes = list(prepare(ctx, ALL_DATAPRODUCT_URNS, base_uri=BASE_URI))

    assert [type(o) for o in outcomes] == [Prepared, Unreadable, Rejected]


def test_distributions_and_samples_carry_the_dataproduct_license():
    """#261 : la Release 8 recommande dct:license sur une distribution, avec sa classe."""

    [outcome] = list(prepare(build_context(), [DATAPRODUCT_URN], base_uri=BASE_URI))

    assert isinstance(outcome, Prepared)
    graph = outcome.graph
    license_ = URIRef("https://eds.aphp.fr/licence")
    [distribution] = graph.objects(None, DCAT.distribution)
    [sample] = graph.objects(None, ADMS.sample)
    assert list(graph.objects(distribution, DCT.license)) == [license_]
    assert list(graph.objects(sample, DCT.license)) == [license_]
    assert (license_, RDF.type, DCT.LicenseDocument) in graph


def test_missing_license_gives_one_warning_per_dataproduct():
    """#261 : héritée, elle manque à la distribution et à l'échantillon à la fois."""

    ctx = build_context()
    ctx.source.data_product().set_sp("license")

    [outcome] = list(prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI))

    assert isinstance(outcome, Prepared)
    [warning] = [i for i in outcome.issues if i.rdf_property == "dct:license"]
    assert warning.severity is Severity.WARNING
    assert warning.datahub_field == "healthdcatap.license"
    assert warning.dataset_urn == DATAPRODUCT_URN


TWIN_DATAPRODUCT_URN = "urn:li:dataProduct:twin"


def _add_twin_sharing_assets(ctx) -> None:
    """Second DataProduct membre des mêmes assets, sous une autre licence."""

    twin = ctx.source.copy_data_product(TWIN_DATAPRODUCT_URN, title="Jumeau")
    twin.set_sp("license", "https://eds.aphp.fr/autre-licence")


def test_shared_asset_gets_one_distribution_node_per_dataproduct():
    """#144 : un asset partagé ne fusionne plus deux distributions en un seul
    nœud — le graphe commun reste conforme malgré deux licences héritées."""

    ctx = build_context()
    _add_twin_sharing_assets(ctx)

    outcomes = list(prepare(ctx, [DATAPRODUCT_URN, TWIN_DATAPRODUCT_URN], base_uri=BASE_URI))

    assert all(isinstance(o, Prepared) for o in outcomes)
    merged = Graph()
    for outcome in outcomes:
        merged += outcome.graph
    distributions = set(merged.objects(None, DCAT.distribution))
    assert len(distributions) == 2
    licenses = [list(merged.objects(d, DCT.license)) for d in distributions]
    assert sorted(licenses) == [
        [URIRef("https://eds.aphp.fr/autre-licence")],
        [URIRef("https://eds.aphp.fr/licence")],
    ]
    assert validate_graph(merged).conforms is True


def _shared(outcome) -> list:
    return [i for i in outcome.issues if "partagé avec" in i.message]


def test_shared_asset_is_reported_on_the_later_dataproduct_only():
    ctx = build_context()
    _add_twin_sharing_assets(ctx)

    first, second = list(prepare(ctx, [DATAPRODUCT_URN, TWIN_DATAPRODUCT_URN], base_uri=BASE_URI))

    assert _shared(first) == []
    # Distribution et échantillon sont tous deux partagés.
    assert len(_shared(second)) == 2
    assert all(i.severity is Severity.WARNING for i in _shared(second))
    assert all('"Venues et sejours des patients"' in i.message for i in _shared(second))


def test_rejected_dataproduct_is_not_cited_as_sharing_an_asset():
    """#286 : un DataProduct non conforme n'exporte pas ses assets."""

    ctx = build_context()
    ctx.source.data_product(NONCONFORMING_DATAPRODUCT_URN).add_asset(ASSET_URN)

    rejected, kept = prepare(
        ctx, [NONCONFORMING_DATAPRODUCT_URN, DATAPRODUCT_URN], base_uri=BASE_URI
    )

    assert isinstance(rejected, Rejected)
    assert isinstance(kept, Prepared)
    assert _shared(kept) == []


def test_unwritable_dataproduct_is_not_cited_even_without_strict():
    ctx = build_context()
    unwritable_urn = "urn:li:dataProduct:mon jeu"  # une espace : impossible à écrire
    ctx.source.copy_data_product(unwritable_urn, title="Copie")

    rejected, kept = prepare(
        ctx, [unwritable_urn, DATAPRODUCT_URN], base_uri=BASE_URI, strict=False
    )

    assert isinstance(rejected, Rejected)
    assert _shared(kept) == []


def test_shared_asset_cites_the_first_dataproduct_kept():
    """Le premier est exclu : le troisième partage l'asset avec le deuxième."""

    ctx = build_context()
    ctx.source.data_product(NONCONFORMING_DATAPRODUCT_URN).add_asset(ASSET_URN)
    _add_twin_sharing_assets(ctx)
    urns = [NONCONFORMING_DATAPRODUCT_URN, DATAPRODUCT_URN, TWIN_DATAPRODUCT_URN]

    _, second, third = prepare(ctx, urns, base_uri=BASE_URI)

    assert _shared(second) == []
    assert len(_shared(third)) == 2  # distribution et échantillon
    assert all('"Venues et sejours des patients"' in i.message for i in _shared(third))


def test_nonconforming_dataproduct_kept_without_strict_is_cited():
    ctx = build_context()
    ctx.source.data_product(NONCONFORMING_DATAPRODUCT_URN).add_asset(ASSET_URN)

    first, second = prepare(
        ctx, [NONCONFORMING_DATAPRODUCT_URN, DATAPRODUCT_URN], base_uri=BASE_URI, strict=False
    )

    assert isinstance(first, Prepared)
    [warning] = _shared(second)
    assert f'"{first.dataset.title}"' in warning.message


UNSELECTED_DATAPRODUCT_URN = "urn:li:dataProduct:hors-selection"


def test_asset_shared_with_an_unselected_dataproduct_is_reported():
    """#189 : l'aspect asset `dataProducts` (serveur 1.8+) révèle un partage
    même quand l'autre DataProduct n'est pas sélectionné."""

    ctx = build_context()
    ctx.source.asset(ASSET_URN).add_membership(UNSELECTED_DATAPRODUCT_URN)

    [outcome] = list(prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI))

    [warning] = _shared(outcome)
    assert warning.severity is Severity.WARNING
    assert warning.datahub_field == "dataProducts"
    assert ASSET_URN in warning.message
    assert UNSELECTED_DATAPRODUCT_URN in warning.message
    assert "hors sélection" in warning.message
    assert isinstance(outcome, Prepared)


def test_asset_shared_with_an_unselected_dataproduct_is_reported_once():
    """Un DataProduct cité deux fois par l'aspect ne double pas l'avertissement."""

    ctx = build_context()
    for _ in range(2):
        ctx.source.asset(ASSET_URN).add_membership(UNSELECTED_DATAPRODUCT_URN)

    [outcome] = list(prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI))

    assert len(_shared(outcome)) == 1


def test_asset_shared_within_the_selection_is_reported_once():
    """Un partage entre deux DataProducts sélectionnés reste signalé une seule
    fois, sur le second (#144), même si l'aspect le révèle dès le premier."""

    ctx = build_context()
    _add_twin_sharing_assets(ctx)
    for asset in (ASSET_URN, SAMPLE_URN):
        ctx.source.asset(asset).add_membership(TWIN_DATAPRODUCT_URN)

    first, second = list(prepare(ctx, [DATAPRODUCT_URN, TWIN_DATAPRODUCT_URN], base_uri=BASE_URI))

    assert _shared(first) == []
    assert len(_shared(second)) == 2
    assert not any("hors sélection" in i.message for i in _shared(second))


def test_without_data_products_aspect_nothing_is_reported():
    """Serveur 1.7, ou client 1.7.0 qui ne connaît pas l'aspect : rien."""

    ctx = build_context()
    for asset in (ASSET_URN, SAMPLE_URN):
        ctx.source.asset(asset).remove_memberships()

    [outcome] = list(prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI))

    assert _shared(outcome) == []
    assert isinstance(outcome, Prepared)


def test_shared_asset_ids_are_stable_across_runs():
    def distribution_nodes():
        ctx = build_context()
        _add_twin_sharing_assets(ctx)
        return [
            sorted(o.graph.objects(None, DCAT.distribution))
            for o in prepare(ctx, [DATAPRODUCT_URN, TWIN_DATAPRODUCT_URN], base_uri=BASE_URI)
        ]

    assert distribution_nodes() == distribution_nodes()


def test_ill_typed_literal_from_the_mapping_is_rejected(monkeypatch):
    """#281 : la lecture écarte ces nombres (#279) ; la validation est le dernier filet."""

    def read_unchecked(*args, **kwargs):
        return replace(read_data_product(*args, **kwargs), number_of_records=-5)

    monkeypatch.setattr(pipeline, "read_data_product", read_unchecked)

    [outcome] = prepare(build_context(), [DATAPRODUCT_URN], base_uri=BASE_URI, strict=True)

    assert isinstance(outcome, Rejected)
    assert not outcome.shacl.conforms
    assert "numberOfRecords" in outcome.shacl.report_text
