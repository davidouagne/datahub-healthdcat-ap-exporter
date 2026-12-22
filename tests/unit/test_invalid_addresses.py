"""Adresses et emails saisis à la main dans DataHub (#242) : une valeur
invalide est ignorée avec un WARNING, sans faire échouer l'export du lot."""

from __future__ import annotations

import copy
import re
from types import SimpleNamespace as NS

import pytest
from rdflib import RDF, Graph, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import RDFS
from typer.testing import CliRunner

import dh_healthdcat.cli as cli_module
from dh_healthdcat.emit.hdh_client import HdhClient
from dh_healthdcat.emit.state import PushState
from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.mapping.dataset import dataset_to_graph
from dh_healthdcat.mapping.namespaces import DCAT, DCT, FOAF, VCARD
from dh_healthdcat.model import Severity
from dh_healthdcat.pipeline import Planned, Prepared, Pushed, Rejected, prepare, push
from dh_healthdcat.reader.dataproduct import read_data_product
from tests.fixtures.fake_datahub import ASSET_URN, BASE_URI, DATAPRODUCT_URN, build_context
from tests.fixtures.fake_hdh import InMemoryHdhCatalog


def _set(ctx, urn: str, name: str, *values: str) -> None:
    """Remplace les valeurs de la SP `name` (aucune valeur : SP retirée)."""

    properties = ctx.graph._entities[urn]["structuredProperties"].properties
    property_urn = f"urn:li:structuredProperty:healthdcatap.{name}"
    properties[:] = [p for p in properties if p.propertyUrn != property_urn]
    if values:
        properties.append(NS(propertyUrn=property_urn, values=list(values)))


def _read(urn: str, name: str, *values: str):
    ctx = build_context()
    if name.startswith("creator"):  # sans nom, un creator est omis
        _set(ctx, urn, "creatorName", "Créateur")
    _set(ctx, urn, name, *values)
    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)
    return dataset, dataset_to_graph(dataset)


def _issues(dataset, name: str, severity: Severity) -> list:
    """Anomalies du champ `name`, sauf « absent du référentiel » (le double ne
    déclare pas toutes les SP)."""

    return [
        i
        for i in dataset.issues
        if name in re.split(r"[. ]", i.datahub_field)
        and i.severity is severity
        and i.rdf_property != "(référentiel)"
    ]


ADDRESS_FIELDS = [
    (DATAPRODUCT_URN, "publisherHomepage"),
    (DATAPRODUCT_URN, "hdabHomepage"),
    (DATAPRODUCT_URN, "creatorHomepage"),
    (DATAPRODUCT_URN, "contactPointUrl"),
    (DATAPRODUCT_URN, "license"),
    (DATAPRODUCT_URN, "isReferencedBy"),
    (DATAPRODUCT_URN, "spatialCoverage"),
    (ASSET_URN, "accessUrl"),
    (ASSET_URN, "downloadUrl"),
]
INVALID_ADDRESSES = ["https://x.fr/a b", "https://x.fr/{a}", "www.x.fr", "http://[x"]


@pytest.mark.parametrize("value", INVALID_ADDRESSES)
@pytest.mark.parametrize(("urn", "name"), ADDRESS_FIELDS)
def test_invalid_address_is_ignored_with_a_warning(urn, name, value):
    dataset, graph = _read(urn, name, value)

    assert URIRef(value) not in graph.all_nodes()
    # Ignorée, la valeur compte ensuite comme absente : un champ recommandé est aussi « manquant ».
    warnings = _issues(dataset, name, Severity.WARNING)
    [warning] = [i for i in warnings if i.message != "manquant"]
    assert warning.dataset_urn == urn
    assert repr(value) in warning.message
    if urn == ASSET_URN:  # le message affiché doit dire quel asset corriger
        assert "(Dataset Patient.ndjson)" in str(warning)


@pytest.mark.parametrize(("urn", "name"), ADDRESS_FIELDS)
def test_valid_address_is_exported_without_surrounding_spaces(urn, name):
    dataset, graph = _read(urn, name, " https://x.fr/a ")

    assert URIRef("https://x.fr/a") in graph.all_nodes()
    assert _issues(dataset, name, Severity.WARNING) == []


def test_blank_address_counts_as_absent():
    dataset, _ = _read(DATAPRODUCT_URN, "contactPointUrl", " ")

    assert dataset.contact_point is not None
    assert dataset.contact_point.url is None
    assert _issues(dataset, "contactPointUrl", Severity.WARNING) == []


def test_valid_values_of_a_multiple_property_are_kept():
    dataset, _ = _read(DATAPRODUCT_URN, "isReferencedBy", "10.1234/a", "10.1234/a b")

    assert dataset.is_referenced_by == ("https://doi.org/10.1234/a",)


@pytest.mark.parametrize(
    ("external_url", "expected"),
    [("https://x.fr/a", "https://x.fr/a"), *((value, None) for value in INVALID_ADDRESSES)],
)
def test_asset_external_url_replaces_an_invalid_access_url(external_url, expected):
    ctx = build_context()
    _set(ctx, ASSET_URN, "accessUrl", "www.x.fr")
    ctx.graph._entities[ASSET_URN]["datasetProperties"].externalUrl = external_url

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.distributions[0].access_url == expected
    ignored = _issues(dataset, "externalUrl", Severity.WARNING)
    assert [i.dataset_urn for i in ignored] == ([] if expected else [ASSET_URN])


def test_accepted_addresses_survive_every_output_format():
    """Tout caractère ASCII : soit la valeur est ignorée, soit elle est écrite
    puis relue à l'identique."""

    values = [f"https://x.fr/a{chr(code)}b" for code in range(128)]
    dataset, _ = _read(DATAPRODUCT_URN, "isReferencedBy", *values)

    refs = dataset.is_referenced_by
    assert 80 < len(refs) < 128
    graph = Graph()
    for ref in refs:
        graph.add((URIRef(ref), URIRef("urn:p"), URIRef(ref)))
    for fmt in ("turtle", "nt", "json-ld"):
        parsed = Graph().parse(data=graph.serialize(format=fmt), format=fmt)
        assert isomorphic(parsed, graph), fmt


@pytest.mark.parametrize("value", INVALID_ADDRESSES)
def test_landing_page_and_pages_get_the_same_check(value):
    ctx = build_context()
    entity = ctx.graph._entities[DATAPRODUCT_URN]
    entity["dataProductProperties"].externalUrl = value
    entity["institutionalMemory"] = NS(elements=[NS(url=value, description="doc")])

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.landing_page is None
    assert dataset.pages == ()
    warned = {i.rdf_property for i in dataset.issues if i.severity is Severity.WARNING}
    assert {"dcat:landingPage", "foaf:page"} <= warned


def test_parent_with_an_unusable_id_is_ignored_with_a_warning():
    """L'identifiant fautif est celui du parent : l'enfant reste exporté."""

    ctx = build_context()
    properties = ctx.graph._entities[DATAPRODUCT_URN]["dataProductProperties"]
    properties.parentDataProduct = "urn:li:dataProduct:mon jeu"

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.parent_iri is None
    assert len(_issues(dataset, "parentDataProduct", Severity.WARNING)) == 1


EMAIL_FIELDS = ["publisherEmail", "hdabEmail", "creatorEmail", "contactPointEmail"]


def _emails(dataset) -> dict[str, str | None]:
    return {
        "publisherEmail": dataset.publisher and dataset.publisher.mbox,
        "hdabEmail": dataset.hdab and dataset.hdab.mbox,
        "creatorEmail": dataset.creator and dataset.creator.mbox,
        "contactPointEmail": dataset.contact_point and dataset.contact_point.email,
    }


@pytest.mark.parametrize("value", ["a.b+c@x-y.fr", "mailto:a.b+c@x-y.fr", " MAILTO: a.b+c@x-y.fr "])
@pytest.mark.parametrize("name", EMAIL_FIELDS)
def test_email_is_exported_without_its_mailto_prefix(name, value):
    dataset, _ = _read(DATAPRODUCT_URN, name, value)

    assert _emails(dataset)[name] == "a.b+c@x-y.fr"
    assert _issues(dataset, name, Severity.WARNING) == []


@pytest.mark.parametrize(
    "value",
    ["x", "a b", "Nom <a@b.fr>", "a@b", "a@b.fr, c@d.fr", "{a}@b.fr", "mailto:", "mailto://a@b.fr"],
)
@pytest.mark.parametrize("name", EMAIL_FIELDS)
def test_invalid_email_is_ignored_with_a_warning(name, value):
    dataset, _ = _read(DATAPRODUCT_URN, name, value)

    assert not _emails(dataset)[name]
    [warning] = _issues(dataset, name, Severity.WARNING)
    assert warning.dataset_urn == DATAPRODUCT_URN
    assert repr(value) in warning.message


def _prepare(name: str, *values: str, strict: bool = True):
    ctx = build_context()
    _set(ctx, DATAPRODUCT_URN, name, *values)
    [outcome] = prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI, strict=strict)
    return outcome


@pytest.mark.parametrize("values", [(), ("a b",)])
@pytest.mark.parametrize(
    ("name", "kept"),
    [("contactPointEmail", VCARD.hasURL), ("contactPointUrl", VCARD.hasEmail)],
)
def test_contact_point_needs_only_an_email_or_a_url(name, kept, values):
    """Jeu NON_PUBLIC : le point de contact y est exigé (#247)."""

    outcome = _prepare(name, *values)

    assert isinstance(outcome, Prepared)
    assert _issues(outcome.dataset, name, Severity.ERROR) == []
    [contact] = outcome.graph.objects(None, DCAT.contactPoint)
    assert outcome.graph.value(contact, kept) is not None


def test_contact_point_with_only_a_url_is_exported():
    ctx = build_context()
    _set(ctx, DATAPRODUCT_URN, "contactPointName")
    _set(ctx, DATAPRODUCT_URN, "contactPointEmail")
    _set(ctx, DATAPRODUCT_URN, "contactPointUrl", "https://x.fr/contact")

    [outcome] = prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI)

    assert isinstance(outcome, Prepared)
    assert outcome.shacl.conforms
    [contact] = outcome.graph.objects(None, DCAT.contactPoint)
    assert outcome.graph.value(contact, VCARD.hasURL) == URIRef("https://x.fr/contact")


def test_contact_point_without_a_name_reports_each_invalid_value():
    ctx = build_context()
    _set(ctx, DATAPRODUCT_URN, "contactPointName")
    _set(ctx, DATAPRODUCT_URN, "contactPointEmail", "x")
    _set(ctx, DATAPRODUCT_URN, "contactPointUrl", "www.x.fr")

    [outcome] = prepare(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI)

    assert isinstance(outcome, Rejected)
    errors = {i.rdf_property for i in outcome.dataset.issues if i.severity is Severity.ERROR}
    assert errors == {"dcat:contactPoint"}
    assert len(_issues(outcome.dataset, "contactPointEmail", Severity.WARNING)) == 1
    assert len(_issues(outcome.dataset, "contactPointUrl", Severity.WARNING)) == 1


def test_publisher_keeps_its_homepage_when_its_email_is_invalid():
    outcome = _prepare("publisherEmail", "x")

    assert isinstance(outcome, Prepared)
    assert URIRef("https://www.aphp.fr") in outcome.graph.all_nodes()
    assert list(outcome.graph.objects(None, FOAF.mbox)) == []


def test_free_text_license_is_only_exported_as_rights():
    outcome = _prepare("license", "Etalab 2.0")

    assert isinstance(outcome, Prepared)
    assert list(outcome.graph.objects(None, DCT.license)) == []
    [distribution] = outcome.graph.objects(None, DCAT.distribution)
    rights = outcome.graph.value(distribution, DCT.rights)
    assert str(outcome.graph.value(rights, RDFS.label)) == "Etalab 2.0"
    # Ignoré comme IRI, puis compté comme absent (#242).
    ignored, missing = [i for i in outcome.dataset.issues if i.rdf_property == "dct:license"]
    assert "IRI absolue attendue" in ignored.message
    assert missing.message == "manquant"


def test_blank_license_counts_as_absent_and_gives_no_rights():
    outcome = _prepare("license", " ")

    assert isinstance(outcome, Prepared)
    assert list(outcome.graph.objects(None, DCT.rights)) == []
    assert "dct:rights" not in {i.rdf_property for i in outcome.dataset.issues}
    [missing] = [i for i in outcome.dataset.issues if i.rdf_property == "dct:license"]
    assert missing.message == "manquant"


def test_regional_code_is_not_a_spatial_coverage():
    alone = _prepare("spatialCoverage", "FR-75")
    assert isinstance(alone, Prepared)  # dct:spatial n'est pas exigé (#247)
    assert alone.dataset.spatial == ()
    assert len(_issues(alone.dataset, "spatialCoverage", Severity.WARNING)) == 1

    outcome = _prepare("spatialCoverage", "FR-75", "FRA")
    assert isinstance(outcome, Prepared)
    assert outcome.dataset.spatial == (v.COUNTRY.resolve("FRA"),)
    assert len(_issues(outcome.dataset, "spatialCoverage", Severity.WARNING)) == 1


# --- Filet de sécurité : jeu impossible à écrire malgré les contrôles ---------

UNWRITABLE_URN = "urn:li:dataProduct:mon jeu"


def _context_with_an_unwritable_dataproduct(faulty_urn: str = UNWRITABLE_URN):
    """Deux DataProducts valides, dont un avec un identifiant inutilisable en IRI."""

    ctx = build_context()
    entities = ctx.graph._entities
    twin = copy.deepcopy(entities[DATAPRODUCT_URN])
    twin["dataProductProperties"].name = "Jeu à identifiant invalide"
    entities[faulty_urn] = twin
    return ctx


@pytest.mark.parametrize("strict", [True, False])
def test_unwritable_dataset_is_rejected_and_the_others_are_prepared(strict):
    outcomes = list(
        prepare(
            _context_with_an_unwritable_dataproduct(),
            [UNWRITABLE_URN, DATAPRODUCT_URN],
            base_uri=BASE_URI,
            strict=strict,
        )
    )

    assert [type(o) for o in outcomes] == [Rejected, Prepared]
    [error] = [i for i in outcomes[0].dataset.issues if i.severity is Severity.ERROR]
    assert error.dataset_urn == UNWRITABLE_URN
    assert "impossible à écrire" in error.message


def _context_with_an_invalid_mandatory_address():
    ctx = _context_with_an_unwritable_dataproduct()
    entities = ctx.graph._entities
    entities["urn:li:dataProduct:adresse"] = entities.pop(UNWRITABLE_URN)
    _set(ctx, "urn:li:dataProduct:adresse", "hdabHomepage", "https://x.fr/a b")
    _set(ctx, "urn:li:dataProduct:adresse", "hdabEmail")
    return ctx


BATCHES = [
    (_context_with_an_unwritable_dataproduct, UNWRITABLE_URN),
    (_context_with_an_invalid_mandatory_address, "urn:li:dataProduct:adresse"),
]


def _export(tmp_path, monkeypatch, build, faulty_urn, *options: str):
    monkeypatch.setattr(cli_module, "from_env", build)
    output = tmp_path / "out"
    args = ["export-file", "--base-uri", BASE_URI, "--output", str(output), *options]
    result = CliRunner().invoke(
        cli_module.app, [*args, "--urn", faulty_urn, "--urn", DATAPRODUCT_URN]
    )
    return result, output


@pytest.mark.parametrize("fmt", ["turtle", "n-triples", "json-ld"])
@pytest.mark.parametrize(("build", "faulty_urn"), BATCHES)
def test_export_writes_the_valid_dataset_and_names_the_faulty_one(
    tmp_path, monkeypatch, build, faulty_urn, fmt
):
    result, output = _export(tmp_path, monkeypatch, build, faulty_urn, "--format", fmt)

    assert result.exit_code == 1
    assert "Jeu à identifiant invalide" in result.output
    assert "1/2 jeu(x), 1 exclu(s)" in result.output
    graph = Graph().parse(str(output), format="nt" if fmt == "n-triples" else fmt)
    assert len(list(graph.subjects(RDF.type, DCAT.Dataset))) == 1


@pytest.mark.parametrize("options", [(), ("--split-per-dataset",)])
def test_no_strict_never_forces_an_unwritable_dataset(tmp_path, monkeypatch, options):
    result, output = _export(tmp_path, monkeypatch, *BATCHES[0], "--no-strict", *options)

    assert result.exit_code == 0, result.output
    assert "Jeu à identifiant invalide" in result.output
    assert "--no-strict pour forcer" not in result.output
    assert output.exists()


@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize(("build", "faulty_urn"), BATCHES)
def test_push_continues_after_the_faulty_dataset(tmp_path, build, faulty_urn, dry_run):
    target = InMemoryHdhCatalog()
    state = PushState.open(tmp_path / "state.json", instance="https://hdh.test")

    outcomes = list(
        push(
            build(),
            [faulty_urn, DATAPRODUCT_URN],
            target=target,
            state=state,
            base_uri=BASE_URI,
            dry_run=dry_run,
        )
    )

    assert [type(o) for o in outcomes] == [Rejected, Planned if dry_run else Pushed]
    assert len(target.created) == (0 if dry_run else 1)


@pytest.mark.parametrize("dataset_id", ["a\nb", "a\tb", "a\u00a0b"])
def test_id_that_only_breaks_n_triples_is_rejected(dataset_id):
    """rdflib écrit ces IRI sans erreur, mais le N-Triples produit est illisible."""

    urn = f"urn:li:dataProduct:{dataset_id}"
    [outcome] = prepare(
        _context_with_an_unwritable_dataproduct(urn), [urn], base_uri=BASE_URI, strict=False
    )

    assert isinstance(outcome, Rejected)
    assert outcome.writable is False


@pytest.mark.parametrize("dataset_id", ["a?b", "a*b", "a:b", "../a"])
def test_split_escapes_ids_that_are_not_file_names(tmp_path, monkeypatch, dataset_id):
    urn = f"urn:li:dataProduct:{dataset_id}"
    result, output = _export(
        tmp_path,
        monkeypatch,
        lambda: _context_with_an_unwritable_dataproduct(urn),
        urn,
        "--split-per-dataset",
    )

    assert result.exit_code == 0, result.output
    assert len(list(output.glob("*.ttl"))) == 2
    assert list(tmp_path.glob("*.ttl")) == []  # rien hors du dossier demandé


def test_split_continues_after_a_file_that_cannot_be_written(tmp_path, monkeypatch):
    urn = f"urn:li:dataProduct:{'a' * 300}"  # nom de fichier trop long
    result, output = _export(
        tmp_path,
        monkeypatch,
        lambda: _context_with_an_unwritable_dataproduct(urn),
        urn,
        "--split-per-dataset",
    )

    assert result.exit_code == 1
    assert '"Jeu à identifiant invalide" non écrit' in result.output
    assert "1/2 jeu(x)" in result.output
    assert len(list(output.glob("*.ttl"))) == 1


def test_push_hdh_names_the_faulty_dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "from_env", _context_with_an_unwritable_dataproduct)
    monkeypatch.setattr(HdhClient, "whoami", lambda self: {})
    config = tmp_path / "config.yml"
    config.write_text("profiles: {}\n", encoding="utf-8")
    options = {
        "--base-uri": BASE_URI,
        "--hdh-url": "https://hdh.test",
        "--api-key": "k",
        "--config": str(config),
        "--state-file": str(tmp_path / "state.json"),
    }
    args = [part for option in options.items() for part in option]

    result = CliRunner().invoke(
        cli_module.app,
        ["push-hdh", *args, "--dry-run", "--urn", UNWRITABLE_URN, "--urn", DATAPRODUCT_URN],
    )

    assert result.exit_code == 1
    assert 'IGNORÉ "Jeu à identifiant invalide"' in result.output
    assert '[dry-run] "Venues et sejours des patients"' in result.output
