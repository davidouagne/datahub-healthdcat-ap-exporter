"""HealthDataset (modèle pivot) → dcat:Dataset (graphe rdflib complet).

Orchestre agent.py et distribution.py. Les propriétés exigées sont celles de la
Release 8, selon le profil du jeu (requirements.py, docs/mapping.md). Chaque propriété
exigée absente est journalisée dans `dataset.issues` plutôt que de faire
échouer la traduction immédiatement — c'est `validate/shacl.py` qui décide,
en aval, si le graphe est exportable (G4/P0-6 : on veut la liste complète des
problèmes en un seul passage, pas un échec au premier champ manquant).

La base légale est émise en `dpv:hasLegalBasis`, comme le demandent les règles de la
Release 8.
"""

from __future__ import annotations

from rdflib import RDF, XSD, Graph, Literal, URIRef
from rdflib.namespace import RDFS, SKOS

from dh_healthdcat import sp
from dh_healthdcat.mapping import agent as agent_mapping
from dh_healthdcat.mapping import distribution as distribution_mapping
from dh_healthdcat.mapping.cited import cite
from dh_healthdcat.mapping.namespaces import (
    CSVW,
    DCAT,
    DCATAP,
    DCT,
    DPV,
    FOAF,
    HEALTHDCATAP,
    bind_prefixes,
)
from dh_healthdcat.mapping.nodes import node_uri
from dh_healthdcat.mapping.requirements import report_missing, report_omitted
from dh_healthdcat.mapping.vocabularies import ACCESS_RIGHTS
from dh_healthdcat.model import HealthDataset


def _missing(dataset: HealthDataset, rdf_property: str, datahub_field: str) -> None:
    report_missing(
        dataset.issues,
        dataset.title or dataset.source_urn,
        dataset.source_urn,
        rdf_property,
        datahub_field,
        non_public=_is_non_public(dataset),
    )


def _is_non_public(dataset: HealthDataset) -> bool:
    return dataset.access_rights == ACCESS_RIGHTS.resolve("NON_PUBLIC")


def dataset_to_graph(dataset: HealthDataset, graph: Graph | None = None) -> Graph:
    """Traduit un HealthDataset en graphe rdflib. `dataset.issues` est enrichi
    en place ; l'appelant décide quoi faire d'un graphe avec des erreurs
    (le CLI export-file s'arrête avant écriture, cf. P0-5/P0-6).

    Le corps est découpé en `_add_*` par bloc de propriétés : chacun ajoute ses
    triples et journalise ses champs absents, exigés ou recommandés, via `_missing`."""

    graph = graph if graph is not None else Graph()
    bind_prefixes(graph)

    uri = URIRef(f"dataset:{dataset.dataset_id}")
    graph.add((uri, RDF.type, DCAT.Dataset))
    graph.add((uri, RDF.type, DCAT.Resource))

    _add_mandatory_core(graph, uri, dataset)
    _add_classification(graph, uri, dataset)
    _add_agents(graph, uri, dataset)
    _add_provenance_and_purpose(graph, uri, dataset)
    _add_health_coverage(graph, uri, dataset)
    _add_optional_metadata(graph, uri, dataset)
    _add_quantitative_metadata(graph, uri, dataset)
    _add_semantic_and_legal(graph, uri, dataset)
    _add_distributions(graph, uri, dataset)

    return graph


def _add_mandatory_core(graph: Graph, uri: URIRef, dataset: HealthDataset) -> None:
    """dct:identifier / title / description (+ dct:alternative optionnel)."""

    graph.add((uri, DCT.identifier, Literal(dataset.identifier, datatype=XSD.anyURI)))
    if dataset.title:
        graph.add((uri, DCT.title, Literal(dataset.title, lang="fr")))
    else:
        _missing(dataset, "dct:title", "dataProductProperties.name")
    if dataset.description:
        graph.add((uri, DCT.description, Literal(dataset.description, lang="fr")))
    else:
        _missing(dataset, "dct:description", "dataProductProperties.description")

    if dataset.acronym:
        graph.add((uri, DCT.alternative, Literal(dataset.acronym)))


def _add_classification(graph: Graph, uri: URIRef, dataset: HealthDataset) -> None:
    """dcat:keyword / theme, dct:type / accessRights / language,
    dcatap:applicableLegislation."""

    for kw in dataset.keywords:
        graph.add((uri, DCAT.keyword, Literal(kw)))
    if not dataset.keywords:
        _missing(dataset, "dcat:keyword", "globalTags / glossaryTerms (DataProduct)")

    for theme in dataset.theme:
        graph.add((uri, DCAT.theme, URIRef(theme)))
    if not dataset.theme:
        _missing(dataset, "dcat:theme", sp.qualified("theme"))

    if dataset.dataset_type:
        dataset_type = URIRef(dataset.dataset_type)
        graph.add((uri, DCT.type, dataset_type))
        # Un skos:Concept sans skos:prefLabel est une violation : les deux ou aucun.
        if dataset.dataset_type_label:
            graph.add((dataset_type, RDF.type, SKOS.Concept))
            graph.add(
                (dataset_type, SKOS.prefLabel, Literal(dataset.dataset_type_label, lang="fr"))
            )
    else:
        _missing(dataset, "dct:type", sp.qualified("datasetType"))

    if dataset.access_rights:
        cite(graph, uri, DCT.accessRights, dataset.access_rights)
    else:
        _missing(dataset, "dct:accessRights", sp.qualified("accessRights"))

    for legislation in dataset.applicable_legislation:
        cite(graph, uri, DCATAP.applicableLegislation, legislation)
    if not dataset.applicable_legislation:
        _missing(dataset, "dcatap:applicableLegislation", sp.qualified("applicableLegislation"))

    for lang in dataset.language:
        cite(graph, uri, DCT.language, lang)


def _add_agents(graph: Graph, uri: URIRef, dataset: HealthDataset) -> None:
    """dct:publisher / creator, healthdcatap:hdab, dcat:contactPoint."""

    if dataset.publisher:
        agent_mapping.add_publisher(
            graph, uri, dataset.publisher, dataset.source_urn, dataset.title, dataset.issues
        )
    else:
        _missing(
            dataset,
            "dct:publisher",
            f"{sp.qualified('publisherName')} et {sp.qualified('publisherEmail')} "
            f"ou {sp.qualified('publisherHomepage')}",
        )

    if dataset.creator:
        agent_mapping.add_creator(
            graph, uri, dataset.creator, dataset.source_urn, dataset.title, dataset.issues
        )

    if dataset.hdab:
        agent_mapping.add_hdab(
            graph, uri, dataset.hdab, dataset.source_urn, dataset.title, dataset.issues
        )
    else:
        _missing(
            dataset,
            "healthdcatap:hdab",
            f"{sp.qualified('hdabName')} et {sp.qualified('hdabEmail')} "
            f"ou {sp.qualified('hdabHomepage')}",
        )

    if dataset.contact_point:
        agent_mapping.add_contact_point(
            graph,
            uri,
            dataset.contact_point,
            dataset.source_urn,
            dataset.title,
            dataset.issues,
            required=_is_non_public(dataset),
        )
    else:
        _missing(dataset, "dcat:contactPoint", agent_mapping.CONTACT_POINT_FIELDS)


def _add_provenance_and_purpose(graph: Graph, uri: URIRef, dataset: HealthDataset) -> None:
    """dct:provenance → dct:ProvenanceStatement, dpv:hasPurpose → dpv:Purpose."""

    if dataset.provenance:
        prov_node = node_uri("provenance", dataset.source_urn)
        graph.add((uri, DCT.provenance, prov_node))
        graph.add((prov_node, RDF.type, DCT.ProvenanceStatement))
        graph.add((prov_node, RDFS.label, Literal(dataset.provenance, lang="fr")))
    else:
        _missing(dataset, "dct:provenance", sp.qualified("provenance"))

    if dataset.purpose:
        purpose_node = node_uri("purpose", dataset.source_urn)
        graph.add((uri, DPV.hasPurpose, purpose_node))
        graph.add((purpose_node, RDF.type, DPV.Purpose))
        graph.add((purpose_node, DCT.description, Literal(dataset.purpose, lang="fr")))
    else:
        _missing(dataset, "dpv:hasPurpose", sp.qualified("purpose"))


def _add_health_coverage(graph: Graph, uri: URIRef, dataset: HealthDataset) -> None:
    """healthdcatap:healthCategory / healthTheme, dct:spatial."""

    for category in dataset.health_category:
        graph.add((uri, HEALTHDCATAP.healthCategory, URIRef(category)))
    if not dataset.health_category:
        _missing(dataset, "healthdcatap:healthCategory", sp.qualified("healthCategory"))

    for theme in dataset.health_theme:
        graph.add((uri, HEALTHDCATAP.healthTheme, URIRef(theme)))
    if not dataset.health_theme:
        _missing(dataset, "healthdcatap:healthTheme", sp.qualified("healthTheme"))

    for spatial in dataset.spatial:
        cite(graph, uri, DCT.spatial, spatial)


def _add_optional_metadata(graph: Graph, uri: URIRef, dataset: HealthDataset) -> None:
    """Champs recommandés / optionnels, sans cardinalité minimale."""

    if dataset.issued:
        graph.add((uri, DCT.issued, Literal(dataset.issued, datatype=XSD.date)))
    if dataset.modified:
        graph.add((uri, DCT.modified, Literal(dataset.modified, datatype=XSD.dateTime)))
    if dataset.accrual_periodicity:
        cite(graph, uri, DCT.accrualPeriodicity, dataset.accrual_periodicity)
    if dataset.license:
        graph.add((uri, DCT.license, URIRef(dataset.license)))
    for ref in dataset.is_referenced_by:
        graph.add((uri, DCT.isReferencedBy, URIRef(ref)))
    for conforms in dataset.conforms_to:
        cite(graph, uri, DCT.conformsTo, conforms)
    if dataset.landing_page:
        cite(graph, uri, DCAT.landingPage, dataset.landing_page)
    for page in dataset.pages:
        cite(graph, uri, FOAF.page, page)
    if dataset.parent_iri:
        # Hiérarchie de DataProducts (ADR-0006 §3). Pas de dcat:qualifiedRelation : la
        # Release 8 exige que sa cible soit décrite, et le parent n'est pas lu.
        graph.add((uri, DCT.relation, URIRef(dataset.parent_iri)))

    if dataset.temporal:
        agent_mapping.add_period_of_time(
            graph, uri, DCT.temporal, dataset.temporal, dataset.source_urn + "|temporal"
        )
    if dataset.retention_period:
        agent_mapping.add_period_of_time(
            graph,
            uri,
            HEALTHDCATAP.retentionPeriod,
            dataset.retention_period,
            dataset.source_urn + "|retention",
        )


def _add_quantitative_metadata(graph: Graph, uri: URIRef, dataset: HealthDataset) -> None:
    """Dénombrements et tranches d'âge (healthdcatap, xsd:nonNegativeInteger)."""

    counts = (
        (HEALTHDCATAP.numberOfRecords, dataset.number_of_records),
        (HEALTHDCATAP.numberOfUniqueIndividuals, dataset.number_of_unique_individuals),
        (HEALTHDCATAP.minTypicalAge, dataset.min_typical_age),
        (HEALTHDCATAP.maxTypicalAge, dataset.max_typical_age),
    )
    for predicate, value in counts:
        if value is not None:
            graph.add((uri, predicate, Literal(value, datatype=XSD.nonNegativeInteger)))

    if dataset.population_coverage:
        graph.add(
            (uri, HEALTHDCATAP.populationCoverage, Literal(dataset.population_coverage, lang="fr"))
        )


def _add_semantic_and_legal(graph: Graph, uri: URIRef, dataset: HealthDataset) -> None:
    """healthdcatap:hasCodingSystem / hasCodeValues, dpv:hasLegalBasis / hasPersonalData,
    healthdcatap:hasStructuredData (toujours émis, `false` compris — R7)."""

    for coding in dataset.coding_system:
        cite(graph, uri, HEALTHDCATAP.hasCodingSystem, coding)
    for text in dataset.code_values:
        graph.add((uri, HEALTHDCATAP.hasCodeValues, Literal(text)))
    for basis in dataset.legal_basis:
        cite(graph, uri, DPV.hasLegalBasis, basis)
    for pd in dataset.personal_data:
        cite(graph, uri, DPV.hasPersonalData, pd)

    graph.add(
        (
            uri,
            HEALTHDCATAP.hasStructuredData,
            Literal(dataset.has_structured_data, datatype=XSD.boolean),
        )
    )


def _add_distributions(graph: Graph, uri: URIRef, dataset: HealthDataset) -> None:
    """dcat:distribution / adms:sample, puis healthdcatap:hasVariables →
    csvw:TableGroup regroupant toutes les csvw:Table du dataset (R7)."""

    table_nodes: list[URIRef] = []
    for distribution in dataset.distributions:
        _, table_node = distribution_mapping.add_distribution(
            graph, uri, distribution, dataset.title, dataset.issues
        )
        if table_node is not None:
            table_nodes.append(table_node)
    if not dataset.distributions:
        _missing(
            dataset,
            "dcat:distribution",
            "dataProductProperties.assets (aucun asset non marqué dcat:sample)",
        )

    for sample in dataset.samples:
        if not sample.access_url:
            report_omitted(
                dataset.issues,
                dataset.title,
                sample.source_urn,
                "adms:sample",
                sp.qualified("accessUrl"),
                asset=sample.title,
            )
    for sample in dataset.exported_samples:
        _, table_node = distribution_mapping.add_distribution(
            graph, uri, sample, dataset.title, dataset.issues
        )
        if table_node is not None:
            table_nodes.append(table_node)
    if not dataset.samples:
        _missing(
            dataset,
            "adms:sample",
            "dataProductProperties.assets marqué du tag dcat:sample (aucun trouvé)",
        )

    # Recommandée sur chaque distribution, mais héritée du DataProduct : un seul
    # avertissement suffit (#261).
    if any(d.license is None for d in (*dataset.distributions, *dataset.exported_samples)):
        _missing(dataset, "dct:license", sp.qualified("license"))

    # hasVariables est interdit si hasStructuredData est faux, ce qui coïncide
    # avec « aucune table ».
    if table_nodes:
        table_group = node_uri("tablegroup", str(uri))
        graph.add((uri, HEALTHDCATAP.hasVariables, table_group))
        graph.add((table_group, RDF.type, CSVW.TableGroup))
        if dataset.title:
            graph.add((table_group, DCT.title, Literal(dataset.title, lang="fr")))
        for table_node in table_nodes:
            graph.add((table_group, CSVW.table, table_node))
