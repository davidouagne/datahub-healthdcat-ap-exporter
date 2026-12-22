"""reader/dataproduct.py contre le double DataHub de tests/fixtures/fake_datahub.py.
Vérifie la coercition tolérante (P0-3), la détection de dérive du référentiel
(P0-2) et la lecture de dcat:byteSize depuis l'aspect timeseries
datasetProfile (ASSET_URN a un profil dans la fixture, SAMPLE_URN non — un
adms:sample n'en a pas besoin)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from rdflib import XSD, Literal, URIRef

from dh_healthdcat.mapping.dataset import map_dataset
from dh_healthdcat.mapping.namespaces import ADMS, DCAT, DCT, FOAF, HEALTHDCATAP
from dh_healthdcat.model import Severity, has_errors
from dh_healthdcat.reader.dataproduct import read_data_product
from dh_healthdcat.validate.shacl import validate_graph
from tests.fixtures.fake_datahub import (
    ASSET_URN,
    BASE_URI,
    DATAPRODUCT_URN,
    SAMPLE_URN,
    UNDECLARED_PROPERTY,
    build_context,
)


def test_read_data_product_end_to_end():
    ctx = build_context()
    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.title == "Venues et sejours des patients"
    assert dataset.dataset_type_label == "Données personnelles"
    assert (
        dataset.access_rights
        == "http://publications.europa.eu/resource/authority/access-right/NON_PUBLIC"
    )
    assert dataset.publisher is not None
    assert (
        dataset.publisher.publisher_type
        == "https://hdeu-dcat.data.health.europa.eu/resource/authority/publisher-type/healthcare-providers"
    )
    assert dataset.hdab is not None
    assert len(dataset.distributions) == 1
    assert len(dataset.samples) == 1
    assert dataset.samples[0].source_urn == SAMPLE_URN


EU_STANDARD = "https://hdeu-dcat.data.health.europa.eu/resource/authority/standard"


@pytest.mark.parametrize(
    ("value", "standard"),
    [
        ("HL7-FHIR-R4", "FHIR"),
        ("OMOP-CDM-5.4", "OMOP-CDM"),
        ("HL7v2", "HL7"),
        (f"{EU_STANDARD}/DICOM", "DICOM"),  # URI européenne saisie telle quelle
    ],
)
def test_reference_specification_resolves_to_the_eu_standard_vocabulary(value, standard):
    dataset = _read_with_reference_specification(value)

    assert dataset.conforms_to == (f"{EU_STANDARD}/{standard}",)
    assert not _issues_on(dataset, "healthdcatap.referenceSpecification")


@pytest.mark.parametrize(
    "value", ["MODELE-LOCAL", "http://hl7.org/fhir/4.0.1", f"{EU_STANDARD}/MODELE-LOCAL"]
)
def test_reference_specification_outside_the_eu_vocabulary_is_skipped_with_a_warning(value):
    """#228 : ni repli sur l'URI de base, ni URI libre (ADR-0007 §4)."""

    dataset = _read_with_reference_specification("HL7-FHIR-R4", value)

    assert dataset.conforms_to == (f"{EU_STANDARD}/FHIR",)
    (issue,) = _issues_on(dataset, "healthdcatap.referenceSpecification")
    assert issue.severity is Severity.WARNING
    assert value in issue.message
    assert "ou une URI du vocabulaire officiel" in issue.message


def _read_with_reference_specification(*values: str):
    ctx = build_context()
    ctx.graph.data_product().set_sp("referenceSpecification", *values)
    return read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)


def _issues_on(dataset, datahub_field: str) -> list:
    return [i for i in dataset.reading_issues if i.datahub_field == datahub_field]


EU_CODING_SYSTEM = "https://hdeu-dcat.data.health.europa.eu/resource/authority/coding-system"
ANS = "https://smt.esante.gouv.fr"


@pytest.mark.parametrize(
    ("codes", "systems", "code_values"),
    [
        (
            ["SNOMED-CT", "LOINC", "ICD-10", "ICD-11", "ATC"],
            ["SNOMED-CT", "LOINC", "ICD-10", "ICD-11", "ATC"],
            [],
        ),
        (
            ["CCAM", "NABM"],
            ["PROC-CODES-NAT"],
            [
                f"Classification commune des actes médicaux (CCAM) : {ANS}/terminologie-ccam",
                f"Nomenclature des actes de biologie médicale (NABM) : {ANS}/terminologie-nabm",
            ],
        ),
        (
            ["CIP13", "UCD"],
            [],
            [
                f"Code CIP13 : {ANS}/terminologie-cip_ucd",
                f"Code UCD (unité commune de dispensation) : {ANS}/terminologie-cip_ucd",
            ],
        ),
    ],
)
def test_coding_systems_take_the_release_8_form(codes, systems, code_values):
    """#220 : URI européenne quand elle existe ; les terminologies nationales
    sont gardées en texte dans hasCodeValues, avec un WARNING (ADR-0007 §4)."""

    ctx = build_context()
    ctx.graph.data_product().set_sp("coding", *codes)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    graph = map_dataset(dataset).graph
    uri = URIRef(f"dataset:{dataset.dataset_id}")
    assert set(graph.objects(uri, HEALTHDCATAP.hasCodingSystem)) == {
        URIRef(f"{EU_CODING_SYSTEM}/{system}") for system in systems
    }
    assert set(graph.objects(uri, HEALTHDCATAP.hasCodeValues)) == {
        Literal(text) for text in code_values
    }
    issues = _issues_on(dataset, "healthdcatap.coding")
    assert [i.severity for i in issues] == [Severity.WARNING] * len(code_values)
    # La validation embarquée ne doit pas exclure un export conforme à la Release 8.
    result = validate_graph(graph)
    assert result.conforms, result.report_text


def test_bare_dois_in_is_referenced_by_are_normalised_to_https_doi_org():
    """`healthdcatap.isReferencedBy` : un DOI nu (`10.x/...`) ou préfixé
    `doi:` devient `https://doi.org/...` ; une URL déjà complète passe telle
    quelle (`dct:isReferencedBy` attend une IRI)."""

    ctx = build_context()
    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.is_referenced_by == (
        "https://doi.org/10.1234/abcd.2019",
        "https://doi.org/10.5555/xyz",
        "https://hal.science/hal-04",
    )


def test_distribution_status_is_resolved_to_publications_office_uri():
    """`healthdcatap.distributionStatus` (COMPLETED/WITHDRAWN) est résolu
    en IRI `.../distribution-status/*` et porté par `Distribution.status_uri`
    (émis en `adms:status`). Sans ce câblage, la propriété était définie mais
    jamais émise."""

    ctx = build_context()
    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    distribution = next(d for d in dataset.distributions if d.source_urn == ASSET_URN)
    assert (
        distribution.status_uri
        == "http://publications.europa.eu/resource/authority/distribution-status/COMPLETED"
    )


@pytest.mark.parametrize(
    ("deprecated", "entered", "expected"),
    [
        pytest.param(True, ["COMPLETED"], "WITHDRAWN", id="déprécié, statut saisi"),
        pytest.param(True, [], "WITHDRAWN", id="déprécié, sans statut"),
        pytest.param(False, ["COMPLETED"], "COMPLETED", id="dépréciation annulée"),
    ],
)
def test_deprecation_overrides_the_entered_distribution_status(deprecated, entered, expected):
    """#291 : la dépréciation DataHub l'emporte sur `distributionStatus`."""

    ctx = build_context()
    asset = ctx.graph.asset()
    asset.set_sp("distributionStatus", *entered)
    asset.set_deprecated(deprecated)

    graph = map_dataset(read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)).graph

    [distribution] = graph.objects(None, DCAT.distribution)
    assert list(graph.objects(distribution, ADMS.status)) == [
        URIRef(f"http://publications.europa.eu/resource/authority/distribution-status/{expected}")
    ]


def test_type_coercion_warns_but_does_not_fail():
    ctx = build_context()
    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.number_of_records == 1_000_000_000  # coercé en int malgré la chaîne source
    coercion_warnings = [
        i for i in dataset.reading_issues if i.datahub_field == "healthdcatap.numberOfRecords"
    ]
    assert len(coercion_warnings) == 1
    assert coercion_warnings[0].severity is Severity.WARNING


@pytest.mark.parametrize(
    "value", ["inf", "-inf", "1e400", "nan", float("inf"), float("-inf"), float("nan")]
)
def test_non_finite_number_is_ignored_with_a_warning(value):
    """#255 : int() lève OverflowError sur un infini, ValueError sur NaN."""

    ctx = build_context()
    ctx.graph.data_product().set_sp("minTypicalAge", value)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.min_typical_age is None
    [warning] = [i for i in dataset.reading_issues if "valeur non numérique ignorée" in i.message]
    assert warning.severity is Severity.WARNING
    assert warning.datahub_field == "healthdcatap.minTypicalAge"


def test_undeclared_structured_property_is_flagged():
    ctx = build_context()
    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    drift_warnings = [i for i in dataset.reading_issues if i.datahub_field == UNDECLARED_PROPERTY]
    assert len(drift_warnings) == 1
    assert drift_warnings[0].severity is Severity.WARNING
    assert drift_warnings[0].message == (
        "propriété structurée assignée mais absente du référentiel DataHub "
        "(définition supprimée ou renommée ?)"
    )


def test_ndjson_format_falls_back_to_json_with_warning():
    ctx = build_context()
    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    fallback_warnings = [
        i for i in dataset.reading_issues if "NDJSON" in i.message.upper() or ".ndjson" in i.message
    ]
    assert fallback_warnings, "attendu un avertissement sur l'absence de code FileType NDJSON"


def test_byte_size_read_from_dataset_profile_yields_full_conformance():
    """ASSET_URN a un datasetProfile (sizeInBytes=123456) dans la fixture :
    plus aucune ERROR, le graphe est SHACL-conforme de bout en bout."""

    ctx = build_context()
    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    distribution = next(d for d in dataset.distributions if d.source_urn == ASSET_URN)
    assert distribution.byte_size == 123456

    mapped = map_dataset(dataset)
    graph = mapped.graph

    errors = [i for i in (*dataset.reading_issues, *mapped.issues) if i.severity is Severity.ERROR]
    assert errors == [], errors

    result = validate_graph(graph)
    assert result.conforms, result.report_text


def test_missing_dataset_profile_is_not_an_issue():
    """Sans profil (SAMPLE_URN, ou tout dataset jamais profilé), dcat:byteSize est
    simplement absent : la Release 8 ne l'exige pas (#247)."""

    ctx = build_context()
    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    sample = dataset.samples[0]
    assert sample.source_urn == SAMPLE_URN
    assert sample.byte_size is None  # cohérent : pas de profil dans la fixture pour SAMPLE_URN

    issues = (*dataset.reading_issues, *map_dataset(dataset).issues)
    assert "dcat:byteSize" not in {i.rdf_property for i in issues}


@pytest.mark.parametrize(
    ("edited", "ingested", "expected"),
    [
        ("Patients hospitalisés", "Patient.ndjson", "Patients hospitalisés"),
        (None, "Patient.ndjson", "Patient.ndjson"),
        ("  ", "Patient.ndjson", "Patient.ndjson"),
        ("Patients hospitalisés", " ", "Patients hospitalisés"),
        (" ", " ", None),  # nom technique
    ],
)
@pytest.mark.parametrize(
    ("urn", "technical_name"),
    [
        (ASSET_URN, "sharing_layer_Patient.ndjson"),
        (SAMPLE_URN, "sharing_layer_Patient_sample.ndjson"),
    ],
)
def test_asset_title_edited_in_datahub_wins(urn, technical_name, edited, ingested, expected):
    """#285 : titre de l'interface, sinon de l'ingestion, sinon nom technique."""

    ctx = build_context()
    ctx.graph.asset(urn).set_title(ingested)
    ctx.graph.asset(urn).set_edited_title(edited)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    [asset] = [d for d in (*dataset.distributions, *dataset.samples) if d.source_urn == urn]
    title = expected or technical_name
    assert asset.title == title
    # Le format vient du nom technique, et l'anomalie de repli cite l'asset par son titre.
    assert asset.format_uri is not None
    assert asset.format_uri.endswith("/JSON")
    [issue] = [i for i in dataset.reading_issues if i.dataset_urn == urn]
    assert issue.asset == title


def test_modified_is_the_latest_distribution_modified():
    """#143 : dataProductProperties n'a pas de lastModified ; dct:modified du
    dcat:Dataset est la plus récente modification de ses distributions. Un
    échantillon plus récent ne compte pas."""

    ctx = build_context()
    ctx.graph.asset(ASSET_URN).set_last_modified(1_780_000_000_000)
    ctx.graph.asset(SAMPLE_URN).set_last_modified(1_790_000_000_000)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.modified == datetime(2026, 5, 28, 20, 26, 40, tzinfo=UTC)
    assert dataset.modified == dataset.distributions[0].modified
    graph = map_dataset(dataset).graph
    uri = URIRef(f"dataset:{dataset.dataset_id}")
    assert list(graph.objects(uri, DCT.modified)) == [
        Literal(dataset.modified, datatype=XSD.dateTime)
    ]


def test_modified_is_absent_when_no_distribution_has_one():
    ctx = build_context()
    ctx.graph.asset(SAMPLE_URN).set_last_modified(1_790_000_000_000)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.modified is None
    graph = map_dataset(dataset).graph
    assert list(graph.objects(URIRef(f"dataset:{dataset.dataset_id}"), DCT.modified)) == []


def test_landing_page_and_pages_are_exported():
    """#145 : externalUrl → dcat:landingPage, institutionalMemory → foaf:page
    (un par lien, sans doublon), et le graphe reste conforme."""

    ctx = build_context()
    ctx.graph.data_product().set_documentation(
        external_url="https://eds.aphp.fr/produits/venues",
        links=["https://wiki.aphp.fr/venues", "https://wiki.aphp.fr/venues", "https://x.fr/a"],
    )

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.landing_page == "https://eds.aphp.fr/produits/venues"
    assert dataset.pages == ("https://wiki.aphp.fr/venues", "https://x.fr/a")
    graph = map_dataset(dataset).graph
    uri = URIRef(f"dataset:{dataset.dataset_id}")
    assert list(graph.objects(uri, DCAT.landingPage)) == [
        URIRef("https://eds.aphp.fr/produits/venues")
    ]
    assert set(graph.objects(uri, FOAF.page)) == {
        URIRef("https://wiki.aphp.fr/venues"),
        URIRef("https://x.fr/a"),
    }
    assert validate_graph(graph).conforms is True


def test_non_absolute_iris_are_ignored_with_a_warning():
    ctx = build_context()
    ctx.graph.data_product().set_documentation(
        external_url="eds.aphp.fr/venues", links=["voir le wiki", "https://x.fr/a"]
    )

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.landing_page is None
    assert dataset.pages == ("https://x.fr/a",)
    warnings = [i for i in dataset.reading_issues if "IRI absolue attendue" in i.message]
    assert {i.rdf_property for i in warnings} == {"dcat:landingPage", "foaf:page"}
    assert all(i.severity is Severity.WARNING for i in warnings)
    assert not has_errors(dataset.reading_issues)


def test_no_documentation_emits_nothing():
    dataset = read_data_product(build_context(), DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.landing_page is None
    assert dataset.pages == ()


def test_glossary_term_label_becomes_a_keyword():
    ctx = build_context()
    term_urn = "urn:li:glossaryTerm:sejour"
    ctx.graph.add_glossary_term(term_urn, "Séjour hospitalier")
    ctx.graph.data_product().set_glossary_terms(term_urn)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert "Séjour hospitalier" in dataset.keywords
    assert ctx.graph.requested_aspects[term_urn] == ["glossaryTermInfo"]


def test_tags_become_keywords_except_the_sample_tag():
    """docs/mapping.md : `dcat:sample` marque un échantillon, ce n'est pas un mot-clé (#268)."""

    ctx = build_context()
    ctx.graph.data_product().set_tags(
        "urn:li:tag:aphp:access", "urn:li:tag:dcat:sample", "urn:li:tag:cardiologie"
    )

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.keywords == ("access", "cardiologie")


INTERNAL_URN = "urn:li:dataset:(urn:li:dataPlatform:postgres,stg_ehr__patient,PROD)"


def _with_internal_asset(ctx, *, output_ports: tuple[str, ...] = ()) -> None:
    """Ajoute un asset interne (table de staging, sans accessUrl : il lèverait
    des ERREURS s'il était exporté) et marque `output_ports` comme ports."""

    ctx.graph.copy_asset(INTERNAL_URN, title="stg_ehr__patient").clear_sps()
    data_product = ctx.graph.data_product()
    data_product.add_asset(INTERNAL_URN)
    data_product.set_output_ports(*output_ports)


def test_without_output_port_every_asset_is_exported():
    """ADR-0006 §6 : aucun port déclaré → comportement inchangé."""

    ctx = build_context()
    _with_internal_asset(ctx)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert [d.source_urn for d in dataset.distributions] == [ASSET_URN, INTERNAL_URN]
    assert [s.source_urn for s in dataset.samples] == [SAMPLE_URN]


def test_output_ports_choose_the_distributions():
    """ADR-0006 §6-7 : un asset hors port n'existe pas pour l'export — ni
    distribution, ni anomalie, ni contribution à dct:modified."""

    ctx = build_context()
    _with_internal_asset(ctx, output_ports=(ASSET_URN,))
    ctx.graph.asset(INTERNAL_URN).set_last_modified(1_790_000_000_000)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert [d.source_urn for d in dataset.distributions] == [ASSET_URN]
    assert [i for i in dataset.reading_issues if i.dataset_urn == INTERNAL_URN] == []
    assert dataset.modified is None


def test_sample_is_kept_whether_or_not_it_is_a_port():
    """ADR-0006 §8 : le tag dcat:sample est indépendant des ports."""

    ctx = build_context()
    _with_internal_asset(ctx, output_ports=(ASSET_URN,))

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert [s.source_urn for s in dataset.samples] == [SAMPLE_URN]


@pytest.mark.parametrize("output_port", [False, True])
def test_asset_that_is_not_a_dataset_is_skipped_with_a_warning(output_port):
    """Une distribution est un Dataset DataHub. Un asset d'un autre type (type
    `api` ajouté par le serveur 1.9, dashboard…) n'est pas lu : l'export
    continue sans lui (#191)."""

    ctx = build_context()
    data_product = ctx.graph.data_product()
    others = ["urn:li:api:dhhc-patient-search", "urn:li:dashboard:(looker,parcours)"]
    for urn in others:
        data_product.add_asset(urn)
    if output_port:
        data_product.set_output_ports(ASSET_URN, *others)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert [d.source_urn for d in dataset.distributions] == [ASSET_URN]
    skipped = [i for i in dataset.reading_issues if i.dataset_urn in others]
    assert [i.dataset_urn for i in skipped] == others
    assert all(i.severity is Severity.WARNING for i in skipped)
    assert all(i.datahub_field == "dataProductProperties.assets" for i in skipped)
    assert not any(u in ctx.graph.get_entity_semityped_calls for u in others)


def test_asset_that_is_not_a_dataset_outside_the_ports_is_silently_ignored():
    """ADR-0006 §6-7 : avec des ports, un asset hors port n'existe pas pour
    l'export, quel que soit son type."""

    ctx = build_context()
    data_product = ctx.graph.data_product()
    api_urn = "urn:li:api:dhhc-patient-search"
    data_product.add_asset(api_urn)
    data_product.set_output_ports(ASSET_URN)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert [d.source_urn for d in dataset.distributions] == [ASSET_URN]
    assert [i for i in dataset.reading_issues if i.dataset_urn == api_urn] == []


PARENT_URN = "urn:li:dataProduct:dhhc-parent"


def _parent_relations(graph, dataset):
    return list(graph.objects(URIRef(f"dataset:{dataset.dataset_id}"), DCT.relation))


def test_parent_data_product_is_linked_by_a_direct_relation():
    """#146, #222, ADR-0006 §2-4 : l'enfant pointe vers l'IRI stable de son
    parent direct (son dct:identifier) ; le parent n'a pas à être lu ni
    sélectionné. La Release 8 refuse une dcat:qualifiedRelation vers une IRI nue."""

    ctx = build_context()
    ctx.graph.data_product().set_parent(PARENT_URN)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.parent_iri == f"{BASE_URI}/dataset/dhhc-parent"
    graph = map_dataset(dataset).graph
    assert _parent_relations(graph, dataset) == [URIRef(f"{BASE_URI}/dataset/dhhc-parent")]
    assert (None, DCAT.qualifiedRelation, None) not in graph
    assert validate_graph(graph).conforms is True


def test_id_containing_a_colon_is_kept_whole_for_the_dataset_and_its_children():
    """#268 : le lien vers le parent reste égal au dct:identifier du parent (ADR-0006 §4)."""

    ctx = build_context()
    parent_urn = "urn:li:dataProduct:cardio:venues"
    ctx.graph.copy_data_product(parent_urn, title="Venues en cardiologie")
    ctx.graph.data_product().set_parent(parent_urn)

    parent = read_data_product(ctx, parent_urn, base_uri=BASE_URI)
    child = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert parent.dataset_id == "cardio:venues"
    assert parent.identifier == "https://example.org/dataset/cardio:venues"
    assert child.parent_iri == "https://example.org/dataset/cardio:venues"


def test_no_parent_emits_no_relation():
    ctx = build_context()
    ctx.graph.data_product().set_parent(None)

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.parent_iri is None
    assert _parent_relations(map_dataset(dataset).graph, dataset) == []


def test_client_without_parent_field_emits_no_relation():
    """Client acryl-datahub 1.7.0 (borne basse) : l'aspect n'a pas
    l'attribut `parentDataProduct` du tout."""

    ctx = build_context()
    ctx.graph.data_product().remove_parent_attribute()
    assert not ctx.graph.data_product().has_parent_attribute

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.parent_iri is None
    assert _parent_relations(map_dataset(dataset).graph, dataset) == []


def test_parent_that_is_not_a_data_product_urn_is_ignored_with_a_warning():
    """Seul un URN de DataProduct donne l'IRI stable du parent (ADR-0006 §4) :
    toute autre valeur fabriquerait une IRI fausse."""

    ctx = build_context()
    ctx.graph.data_product().set_parent("urn:li:dataset:(urn:li:dataPlatform:s3,a.b,PROD)")

    dataset = read_data_product(ctx, DATAPRODUCT_URN, base_uri=BASE_URI)

    assert dataset.parent_iri is None
    [warning] = [i for i in dataset.reading_issues if i.rdf_property == "dct:relation"]
    assert warning.severity is Severity.WARNING
    assert warning.datahub_field == "dataProductProperties.parentDataProduct"
    assert not has_errors(dataset.reading_issues)
