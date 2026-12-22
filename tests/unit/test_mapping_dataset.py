"""Le mapping pivot -> RDF produit un graphe conforme SHACL quand tous les
champs exigés sont renseignés, et signale précisément ce qui manque
sinon. Aucune dépendance réseau ni DataHub : le modèle pivot est construit
à la main (voir model.py)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime

import pytest
from rdflib import RDF, XSD, Graph, Literal, URIRef
from rdflib.namespace import SKOS

from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.mapping.dataset import map_dataset
from dh_healthdcat.mapping.namespaces import CSVW, DCAT, DCATAP, DCT, DPV, FOAF, HEALTHDCATAP
from dh_healthdcat.model import (
    Agent,
    Column,
    ContactPoint,
    Distribution,
    HealthDataset,
    PeriodOfTime,
    Severity,
    Table,
    ValidationIssue,
    has_errors,
)
from dh_healthdcat.validate.shacl import validate_graph


def _fully_conformant_dataset() -> HealthDataset:
    hdab = Agent(
        name="Health Data Hub",
        homepage="https://health-data-hub.fr",
        mbox="contact@health-data-hub.fr",
    )
    publisher = Agent(
        name="Assistance Publique - Hopitaux de Paris",
        homepage="https://www.aphp.fr",
        mbox="eds-contact@aphp.fr",
        publisher_type=v.load("PublisherType").resolve("Hospital or Healthcare System"),
        publisher_note="EDS de l'AP-HP",
    )
    cp = ContactPoint(name="Coordination EDS", email="eds-coord@aphp.fr", url="https://eds.aphp.fr")

    table = Table(
        title="Patient",
        columns=(
            Column(
                name="id", description="Identifiant logique", datatype="string", is_primary_key=True
            ),
        ),
    )
    dist = Distribution(
        node_id="dist-1",
        title="Patient.ndjson",
        is_sample=False,
        access_url="https://s3.aphp.fr/sharing-layer/Patient.ndjson",
        byte_size=123456,
        format_uri=v.load("FileType").resolve("JSON"),
        rights="Usage restreint EDS",
        license="https://eds.aphp.fr/licence",
        applicable_legislation=(
            v.load("ApplicableRegulations").resolve(
                "COMMISSION IMPLEMENTING REGULATION (EU) 2023/138"
            ),
        ),
        source_urn="urn:li:dataset:(urn:li:dataPlatform:s3,sharing_layer_Patient.ndjson,PROD)",
    )
    sample = Distribution(
        node_id="sample-1",
        title="Echantillon Patient",
        is_sample=True,
        access_url="https://s3.aphp.fr/sharing-layer/Patient.sample.ndjson",
        license=dist.license,
        applicable_legislation=dist.applicable_legislation,
        source_urn="urn:li:dataset:(urn:li:dataPlatform:s3,sharing_layer_Patient_sample.ndjson,PROD)",
        table=table,
    )

    return HealthDataset(
        source_urn="urn:li:dataProduct:b78435bfad26dab4c11e6e41c2a72b53",
        dataset_id="b78435bfad26dab4c11e6e41c2a72b53",
        identifier="https://eds.aphp.fr/dataset/b78435bfad26dab4c11e6e41c2a72b53",
        title="Venues et sejours des patients",
        description="Enregistrements de venues et sejours des patients a l'AP-HP.",
        keywords=("EDS", "ORBIS"),
        theme=(v.DATA_THEME_HEALTH,),
        dataset_type=v.DATASET_TYPE.resolve("PERSONAL_DATA"),
        dataset_type_label=v.DATASET_TYPE.label("PERSONAL_DATA"),
        access_rights=v.ACCESS_RIGHTS.resolve("NON_PUBLIC"),
        applicable_legislation=(
            v.load("ApplicableRegulations").resolve(
                "COMMISSION IMPLEMENTING REGULATION (EU) 2023/138"
            ),
        ),
        language=(v.load("PublicationsEuropAuthorityLanguage").resolve("FRA"),),
        publisher=publisher,
        hdab=hdab,
        contact_point=cp,
        provenance="Donnees issues du dossier patient informatise ORBIS.",
        purpose="Recherche et pilotage de l'activite hospitaliere.",
        health_category=(v.load("HealthCategories").resolve("HRAD"),),
        health_theme=(v.load("HealthTheme").resolve("health_systems"),),
        spatial=(v.COUNTRY.resolve("FRA"),),
        issued=date(2019, 1, 1),
        modified=datetime(2026, 8, 1),
        accrual_periodicity=v.load("Frequency").resolve("DAILY"),
        number_of_records=1_000_000_000,
        temporal=PeriodOfTime(start_date=date(2019, 1, 1)),
        distributions=(dist,),
        samples=(sample,),
    )


def _mapped(dataset: HealthDataset) -> tuple[Graph, tuple[ValidationIssue, ...]]:
    mapped = map_dataset(dataset)
    return mapped.graph, mapped.issues


def test_fully_populated_dataset_conforms_to_shacl():
    dataset = _fully_conformant_dataset()
    graph, issues = _mapped(dataset)

    assert issues == ()
    result = validate_graph(graph)
    assert result.conforms, result.report_text


def _with_every_cited_resource() -> HealthDataset:
    dataset = _fully_conformant_dataset()
    (dist,) = dataset.distributions
    return replace(
        dataset,
        conforms_to=(v.load("ReferenceSpecification").resolve("HL7-FHIR-R4"),),
        coding_system=(v.CODING_SYSTEM.resolve("SNOMED-CT"),),
        legal_basis=(v.load("LegalBasis").resolve("eu-gdpr:A9-2-j"),),
        personal_data=(v.load("PersonalData").resolve("Age"),),
        landing_page="https://eds.aphp.fr/produits/venues",
        pages=("https://wiki.aphp.fr/venues",),
        parent_iri="https://eds.aphp.fr/dataset/parcours",
        distributions=(
            replace(
                dist, media_type_uri="http://www.iana.org/assignments/media-types/application/json"
            ),
        ),
    )


def test_cited_resources_declare_the_class_required_by_release_8():
    """#231 : classes de `ranges/range.ttl` et de DCAT-AP 3.0, publiées avec le
    validateur officiel."""

    graph = map_dataset(_with_every_cited_resource()).graph

    eli = "http://data.europa.eu/eli/ontology#"
    expected = {
        DCATAP.applicableLegislation: URIRef(f"{eli}LegalResource"),
        DCT.accessRights: DCT.RightsStatement,
        DCT.accrualPeriodicity: DCT.Frequency,
        DCT.conformsTo: DCT.Standard,
        HEALTHDCATAP.hasCodingSystem: DCT.Standard,
        DCT.language: DCT.LinguisticSystem,
        DCT.spatial: DCT.Location,
        DCT["format"]: DCT.MediaTypeOrExtent,
        DCAT.mediaType: DCT.MediaType,
        DCAT.landingPage: FOAF.Document,
        FOAF.page: FOAF.Document,
        DPV.hasLegalBasis: DPV.LegalBasis,
        DPV.hasPersonalData: DPV.PersonalData,
        DCT.type: SKOS.Concept,
    }
    for predicate, rdf_class in expected.items():
        # Le type du publisher (dct:type aussi) : vocabulaire chargé par le validateur.
        cited = {
            uri
            for subject, uri in graph.subject_objects(predicate)
            if (subject, RDF.type, FOAF.Agent) not in graph
        }
        assert cited, predicate
        assert all((uri, RDF.type, rdf_class) in graph for uri in cited), predicate
    for concept in graph.subjects(RDF.type, SKOS.Concept):
        assert graph.value(concept, SKOS.prefLabel), concept
    assert validate_graph(graph).conforms


def test_dataset_type_is_a_concept_only_with_its_label():
    """Un skos:Concept sans skos:prefLabel est lui-même une violation."""

    dataset = _with_every_cited_resource()
    dataset_type = URIRef(dataset.dataset_type)

    labelled = map_dataset(dataset).graph
    assert (
        dataset_type,
        SKOS.prefLabel,
        Literal("Données personnelles", lang="fr"),
    ) in labelled

    unlabelled = map_dataset(replace(dataset, dataset_type_label=None)).graph
    assert (None, DCT.type, dataset_type) in unlabelled
    assert (dataset_type, RDF.type, SKOS.Concept) not in unlabelled


def _empty_dataset() -> HealthDataset:
    return HealthDataset(
        source_urn="urn:li:dataProduct:empty",
        dataset_id="empty",
        identifier="https://eds.aphp.fr/dataset/empty",
        title="Jeu incomplet",
        description="Un jeu de test volontairement vide.",
    )


def test_missing_required_fields_are_reported_with_datahub_field_name():
    dataset = _empty_dataset()

    graph, issues = _mapped(dataset)
    result = validate_graph(graph)

    assert has_errors(issues)
    assert not result.conforms

    by_property = {i.rdf_property: i for i in issues}
    category = by_property["healthdcatap:healthCategory"]
    assert category.datahub_field == "healthdcatap.healthCategory"
    errors = {p for p, i in by_property.items() if i.severity is Severity.ERROR}
    assert {"healthdcatap:healthCategory", "dcat:distribution", "healthdcatap:hdab"} <= errors
    recommended = {p for p, i in by_property.items() if i.severity is Severity.WARNING}
    assert {"healthdcatap:healthTheme", "adms:sample", "dct:publisher"} <= recommended
    assert "healthdcatap.publisherName" in by_property["dct:publisher"].datahub_field
    assert "healthdcatap.hdabEmail" in by_property["healthdcatap:hdab"].datahub_field


def test_has_structured_data_true_when_an_asset_carries_a_schema():
    """healthdcatap:hasStructuredData (xsd:boolean, 1..1 en R7) se dérive :
    `true` dès qu'au moins un asset (distribution ou sample) porte un schéma
    (`csvw:Table` construite depuis `schemaMetadata`)."""

    dataset = _fully_conformant_dataset()  # le sample porte déjà une Table
    graph = map_dataset(dataset).graph
    dataset_uri = next(graph.subjects(HEALTHDCATAP.hasStructuredData, None))
    values = list(graph.objects(dataset_uri, HEALTHDCATAP.hasStructuredData))

    assert values == [Literal(True, datatype=XSD.boolean)]


def test_has_structured_data_false_is_emitted_when_no_asset_carries_a_schema():
    """La cardinalité R7 est 1..1 : le booléen est toujours émis, `false`
    compris, quand aucun asset ne porte de schéma."""

    dataset = _fully_conformant_dataset()
    dataset = replace(dataset, samples=(replace(dataset.samples[0], table=None),))
    assert all(d.table is None for d in (*dataset.distributions, *dataset.samples))

    graph = map_dataset(dataset).graph
    dataset_uri = next(graph.subjects(HEALTHDCATAP.hasStructuredData, None))
    values = list(graph.objects(dataset_uri, HEALTHDCATAP.hasStructuredData))

    assert values == [Literal(False, datatype=XSD.boolean)]


def test_has_variables_groups_every_csvw_table_under_one_tablegroup():
    """healthdcatap:hasVariables → csvw:TableGroup au niveau du dcat:Dataset,
    regroupant par csvw:table toutes les csvw:Table déjà produites depuis
    schemaMetadata (distributions comme échantillons)."""

    dataset = _fully_conformant_dataset()  # 1 csvw:Table, portée par le sample
    graph = map_dataset(dataset).graph

    dataset_uri = next(graph.subjects(HEALTHDCATAP.hasVariables, None))
    groups = list(graph.objects(dataset_uri, HEALTHDCATAP.hasVariables))
    assert len(groups) == 1
    table_group = groups[0]
    assert (table_group, RDF.type, CSVW.TableGroup) in graph

    grouped = set(graph.objects(table_group, CSVW.table))
    all_tables = set(graph.subjects(RDF.type, CSVW.Table))
    assert grouped == all_tables
    assert len(grouped) == 1


def _with_columns(*columns: Column) -> HealthDataset:
    dataset = _fully_conformant_dataset()
    (sample,) = dataset.samples
    table = Table(title="Patient", columns=columns)
    return replace(dataset, samples=(replace(sample, table=table),))


def test_tables_and_columns_have_the_titles_required_by_release_8():
    """#222 : dct:title sur le TableGroup (titre du jeu), csvw:title sur la colonne."""

    dataset = _with_columns(Column(name="id", description="Identifiant", datatype="string"))
    graph, issues = _mapped(dataset)

    (group,) = graph.subjects(RDF.type, CSVW.TableGroup)
    assert graph.value(group, DCT.title) == Literal("Venues et sejours des patients", lang="fr")
    (column,) = graph.subjects(RDF.type, CSVW.Column)
    assert graph.value(column, CSVW["title"]) == Literal("id")
    assert (column, CSVW.titles, None) not in graph
    assert issues == ()


def test_column_without_description_takes_its_name_with_one_warning_per_table():
    dataset = _with_columns(
        Column(name="id", description="Identifiant", datatype="string"),
        Column(name="sexe", description=None, datatype="string"),
        Column(name="age", description="", datatype="integer"),
    )
    graph, issues = _mapped(dataset)

    descriptions = {
        str(graph.value(column, CSVW.name)): graph.value(column, DCT.description)
        for column in graph.subjects(RDF.type, CSVW.Column)
    }
    assert descriptions == {
        "id": Literal("Identifiant", lang="fr"),
        "sexe": Literal("sexe"),
        "age": Literal("age"),
    }
    (issue,) = issues
    assert issue.severity is Severity.WARNING
    assert issue.dataset_urn == dataset.samples[0].source_urn
    assert "2 colonne(s) sur 3" in issue.message


def test_no_tablegroup_when_no_asset_carries_a_schema():
    """R7 interdit healthdcatap:hasVariables quand hasStructuredData est faux :
    aucune table → aucun csvw:TableGroup, aucun hasVariables."""

    dataset = _fully_conformant_dataset()
    dataset = replace(dataset, samples=(replace(dataset.samples[0], table=None),))

    graph = map_dataset(dataset).graph

    assert list(graph.objects(None, HEALTHDCATAP.hasVariables)) == []
    assert list(graph.subjects(RDF.type, CSVW.TableGroup)) == []


def test_issued_is_emitted_as_xsd_date_not_datetime():
    """`healthdcatap.issued` est un `date` : on émet `dct:issued` en
    `xsd:date`, pas en `xsd:dateTime` forcé. `dct:modified` reste un vrai
    horodatage (`xsd:dateTime`)."""

    dataset = _fully_conformant_dataset()
    graph = map_dataset(dataset).graph

    assert list(graph.objects(None, DCT.issued)) == [Literal(date(2019, 1, 1), datatype=XSD.date)]


def test_format_is_recommended_for_a_distribution_only():
    """dcat:byteSize et dct:rights ne sont ni exigés ni recommandés (#247)."""

    dataset = _fully_conformant_dataset()
    (distribution,) = dataset.distributions
    bare = replace(distribution, byte_size=None, format_uri=None, rights=None)

    _, issues = _mapped(replace(dataset, distributions=(bare,)))

    (issue,) = issues  # l'échantillon n'a pas non plus ces champs
    assert issue.severity is Severity.WARNING
    assert issue.rdf_property == "dct:format"
    assert issue.dataset_urn == distribution.source_urn


def _incomplete_dataset() -> HealthDataset:
    """Chaque partie du mapping y relève une anomalie : agents, contact, assets, colonnes."""

    nobody = Agent(name="", homepage="", mbox="")
    dataset = _with_columns(Column(name="id", description=None, datatype="string"))
    (distribution,), (sample,) = dataset.distributions, dataset.samples
    return replace(
        dataset,
        publisher=nobody,
        creator=nobody,
        hdab=nobody,
        contact_point=ContactPoint(name="Contact"),
        distributions=(replace(distribution, access_url=None, format_uri=None),),
        samples=(sample, replace(sample, access_url=None)),
    )


@pytest.mark.parametrize("build", [_empty_dataset, _incomplete_dataset])
def test_mapping_twice_gives_the_same_result_and_leaves_the_dataset_unchanged(build):
    """#270 : le mapping rend ses anomalies au lieu de les ajouter au jeu reçu."""

    dataset = build()
    before = replace(dataset)

    first, second = map_dataset(dataset), map_dataset(dataset)

    assert first.issues
    assert first.issues == second.issues
    assert set(first.graph) == set(second.graph)
    assert dataset == before
