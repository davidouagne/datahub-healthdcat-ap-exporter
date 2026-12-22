"""pipeline.prepare — docs/specs/feature-export-pipeline.md.

`prepare()` est le seam unique traversé par `export-file`, `push-hdh` et les
tests : lecture -> mapping -> validation SHACL -> décision, produisant une
séquence d'outcomes typés (Prepared / Unreadable / Rejected) plutôt que
d'écrire directement sur le terminal. La politique d'exclusion (strict/non
strict) est un paramètre de `prepare()`, pas une divergence entre deux
boucles."""

from __future__ import annotations

import copy
from types import SimpleNamespace as NS

from rdflib import RDF, Graph, URIRef

from dh_healthdcat.mapping.namespaces import ADMS, DCAT, DCT
from dh_healthdcat.model import Severity
from dh_healthdcat.pipeline import Prepared, Rejected, Unreadable, prepare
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
    assert outcome.dataset.has_errors is False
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
    assert outcome.dataset.has_errors is True


def test_non_strict_nonconforming_dataproduct_is_prepared_but_keeps_its_report():
    """story 4 : --no-strict force l'inclusion sans perdre le rapport
    d'issues ni le résultat SHACL — utile pour un export exploratoire."""

    ctx = build_context()

    [outcome] = list(prepare(ctx, [NONCONFORMING_DATAPRODUCT_URN], base_uri=BASE_URI, strict=False))

    assert isinstance(outcome, Prepared)
    assert outcome.shacl.conforms is False
    assert outcome.dataset.has_errors is True
    assert any(i.severity is Severity.ERROR for i in outcome.dataset.issues)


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


def test_prepared_dataset_has_no_duplicate_error_issues():
    """Garde-fou : dataset_to_graph() enrichit dataset.issues en place, un
    double appel dupliquerait chaque ERROR. prepare() ne doit mapper qu'une
    fois par DataProduct."""

    ctx = build_context()

    [outcome] = list(prepare(ctx, [NONCONFORMING_DATAPRODUCT_URN], base_uri=BASE_URI, strict=False))

    by_property = [i.rdf_property for i in outcome.dataset.issues if i.severity is Severity.ERROR]
    assert len(by_property) == len(set(by_property))


def test_non_finite_number_does_not_stop_the_batch():
    """#255 : une valeur infinie ne coûte que son champ, ni le jeu ni le lot."""

    ctx = build_context()
    ctx.graph._entities[DATAPRODUCT_URN]["structuredProperties"].properties.append(
        NS(propertyUrn="urn:li:structuredProperty:healthdcatap.minTypicalAge", values=["inf"])
    )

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
    aspect = ctx.graph._entities[DATAPRODUCT_URN]["structuredProperties"]
    aspect.properties = [p for p in aspect.properties if not p.propertyUrn.endswith(".license")]

    [outcome] = list(prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI))

    assert isinstance(outcome, Prepared)
    [warning] = [i for i in outcome.dataset.issues if i.rdf_property == "dct:license"]
    assert warning.severity is Severity.WARNING
    assert warning.datahub_field == "healthdcatap.license"
    assert warning.dataset_urn == DATAPRODUCT_URN


TWIN_DATAPRODUCT_URN = "urn:li:dataProduct:twin"


def _add_twin_sharing_assets(ctx) -> None:
    """Second DataProduct membre des mêmes assets, sous une autre licence."""

    twin = copy.deepcopy(ctx.graph._entities[DATAPRODUCT_URN])
    twin["dataProductProperties"].name = "Jumeau"
    for assignment in twin["structuredProperties"].properties:
        if assignment.propertyUrn.endswith(".license"):
            assignment.values = ["https://eds.aphp.fr/autre-licence"]
    ctx.graph._entities[TWIN_DATAPRODUCT_URN] = twin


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
    return [i for i in outcome.dataset.issues if "partagé avec" in i.message]


def test_shared_asset_is_reported_on_the_later_dataproduct_only():
    ctx = build_context()
    _add_twin_sharing_assets(ctx)

    first, second = list(prepare(ctx, [DATAPRODUCT_URN, TWIN_DATAPRODUCT_URN], base_uri=BASE_URI))

    assert _shared(first) == []
    # Distribution et échantillon sont tous deux partagés.
    assert len(_shared(second)) == 2
    assert all(i.severity is Severity.WARNING for i in _shared(second))
    assert all('"Venues et sejours des patients"' in i.message for i in _shared(second))


UNSELECTED_DATAPRODUCT_URN = "urn:li:dataProduct:hors-selection"


def test_asset_shared_with_an_unselected_dataproduct_is_reported():
    """#189 : l'aspect asset `dataProducts` (serveur 1.8+) révèle un partage
    même quand l'autre DataProduct n'est pas sélectionné."""

    ctx = build_context()
    ctx.graph._entities[ASSET_URN]["dataProducts"].dataProducts.append(
        NS(destinationUrn=UNSELECTED_DATAPRODUCT_URN, outputPort=False)
    )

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
        ctx.graph._entities[ASSET_URN]["dataProducts"].dataProducts.append(
            NS(destinationUrn=UNSELECTED_DATAPRODUCT_URN, outputPort=False)
        )

    [outcome] = list(prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI))

    assert len(_shared(outcome)) == 1


def test_asset_shared_within_the_selection_is_reported_once():
    """Un partage entre deux DataProducts sélectionnés reste signalé une seule
    fois, sur le second (#144), même si l'aspect le révèle dès le premier."""

    ctx = build_context()
    _add_twin_sharing_assets(ctx)
    for asset in (ASSET_URN, SAMPLE_URN):
        ctx.graph._entities[asset]["dataProducts"].dataProducts.append(
            NS(destinationUrn=TWIN_DATAPRODUCT_URN, outputPort=False)
        )

    first, second = list(prepare(ctx, [DATAPRODUCT_URN, TWIN_DATAPRODUCT_URN], base_uri=BASE_URI))

    assert _shared(first) == []
    assert len(_shared(second)) == 2
    assert not any("hors sélection" in i.message for i in _shared(second))


def test_without_data_products_aspect_nothing_is_reported():
    """Serveur 1.7, ou client 1.7.0 qui ne connaît pas l'aspect : rien."""

    ctx = build_context()
    for asset in (ASSET_URN, SAMPLE_URN):
        del ctx.graph._entities[asset]["dataProducts"]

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
