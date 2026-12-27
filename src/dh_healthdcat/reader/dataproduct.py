"""DataProduct DataHub → HealthDataset (modèle pivot complet).

Orchestre reader/props.py, reader/agents.py et reader/dataset.py. C'est ici
que chaque structured property est associée à son champ ; `SpReader` rend sa
valeur, codes traduits en URI d'autorité. Un code hors vocabulaire ne fait
pas échouer tout l'export : il est journalisé en `Severity.WARNING` et
ignoré, cohérent avec la philosophie « rapport complet en un passage » de
G4/P0-6. Les SP qui ont leur propre règle (`coding`, `spatialCoverage`,
`isReferencedBy`) la gardent ici.
"""

from __future__ import annotations

from dataclasses import replace

from dh_healthdcat import sp
from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.mapping.vocabularies import UnknownVocabularyValueError
from dh_healthdcat.model import Distribution, HealthDataset, IssueReport, PeriodOfTime, Severity
from dh_healthdcat.reader import agents as agents_reader
from dh_healthdcat.reader import dataset as dataset_reader
from dh_healthdcat.reader import urns
from dh_healthdcat.reader.assigned_properties import check_assigned_properties
from dh_healthdcat.reader.graph import (
    DataProductProperties,
    ReadContext,
    SemitypedEntity,
    is_removed,
    parent_data_product,
)
from dh_healthdcat.reader.props import SpReader
from dh_healthdcat.reader.values import absolute_iri_or_warn, text_or_none


def _stable_iri(base_uri: str, dataproduct_urn: str) -> str:
    """IRI stable d'un DataProduct, `{base_uri}/dataset/{id}` : son
    dct:identifier, et la cible des liens vers lui (ADR-0006 §4)."""

    return f"{base_uri}/dataset/{urns.data_product_id(dataproduct_urn)}"


def _read_parent_iri(
    ctx: ReadContext, dp: DataProductProperties, base_uri: str, report: IssueReport
) -> str | None:
    """IRI stable du parent direct (ADR-0006), tirée de son seul id. Du parent, on ne lit
    que s'il existe encore : l'enfant ne doit pas citer un jeu qui n'est plus publié.

    Une valeur qui n'est pas un URN de DataProduct est ignorée avec un WARNING : elle
    donnerait une IRI fausse. De même pour un id inutilisable en IRI, qui ferait exclure
    l'enfant."""

    parent_urn = parent_data_product(dp)
    if not parent_urn:
        return None
    field = "dataProductProperties.parentDataProduct"
    if not urns.is_data_product(parent_urn):
        report.warn(
            "dct:relation", field, f"URN de DataProduct attendu, parent ignoré ({parent_urn!r})"
        )
        return None
    iri = absolute_iri_or_warn(
        _stable_iri(base_uri, parent_urn),
        report,
        rdf_property="dct:relation",
        datahub_field=field,
    )
    if iri is None:
        return None
    parent = ctx.get_entity(parent_urn)
    if is_removed(parent):
        reason = "supprimé dans DataHub"
    elif parent.get("dataProductProperties") is None:  # DataHub répond même s'il n'existe plus
        reason = "introuvable dans DataHub"
    else:
        return iri
    report.warn("dct:relation", field, f"parent {reason}, ignoré ({parent_urn!r})")
    return None


def _read_coding(sps: SpReader) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """URI de hasCodingSystem et textes de hasCodeValues (ADR-0007 §4).

    Une terminologie nationale n'a pas d'URI européenne propre : elle est
    gardée en texte, avec un WARNING. CCAM et NABM déclarent en plus la même
    catégorie européenne, émise une seule fois."""

    vocab = v.CODING_SYSTEM
    codes = sps.texts("coding")
    national = tuple(dict.fromkeys(code for code in codes if code in vocab.code_values))
    for code in national:
        sps.report.warn(
            "healthdcatap:hasCodeValues",
            sp.qualified("coding"),
            f'terminologie nationale "{code}" absente du vocabulaire européen, émise en texte',
        )
    with_uri = tuple(c for c in codes if c in vocab.code_to_uri or c not in national)
    uris = (sps.resolve("coding", code) for code in with_uri)
    return tuple(dict.fromkeys(uri for uri in uris if uri)), tuple(
        vocab.code_values[code] for code in national
    )


def _doi_to_uri(value: str) -> str:
    """`dct:isReferencedBy` attend une IRI. Un DOI nu (`10.1234/…`) ou préfixé
    `doi:` est normalisé en `https://doi.org/…` ; le reste (URL déjà complète,
    autre URN) passe tel quel."""

    stripped = value.strip()
    if stripped.lower().startswith("doi:") and stripped[4:].strip():
        return f"https://doi.org/{stripped[4:].strip()}"
    if stripped.startswith("10."):
        return f"https://doi.org/{stripped}"
    return stripped


def _read_pages(entity: SemitypedEntity, report: IssueReport) -> tuple[str, ...]:
    """foaf:page : un par lien de `institutionalMemory` (documentation du
    DataProduct), dans l'ordre DataHub, sans doublon."""

    memory = entity.get("institutionalMemory")
    pages: list[str] = []
    for element in memory.elements if memory else []:
        page = absolute_iri_or_warn(
            element.url,
            report,
            rdf_property="foaf:page",
            datahub_field="institutionalMemory.elements[].url",
        )
        if page and page not in pages:
            pages.append(page)
    return tuple(pages)


def _read_keywords(entity: SemitypedEntity, report: IssueReport) -> list[str]:
    """Mots-clés : tags « porteurs de sens », hors dcat:sample. Un tag sans nom, comme
    `urn:li:tag:aphp:`, est ignoré avec un WARNING."""

    keywords: list[str] = []
    tags = entity.get("globalTags")
    for association in tags.tags if tags else []:
        if urns.is_sample_tag(association.tag):
            continue
        keyword = text_or_none(urns.last_segment(association.tag))
        if keyword is None:
            report.warn("dcat:keyword", "globalTags", f"tag sans nom ignoré ({association.tag!r})")
        else:
            keywords.append(keyword)
    return keywords


def _read_spatial(sps: SpReader) -> tuple[str, ...]:
    """dct:spatial : code pays résolu via v.COUNTRY, sinon URI absolue telle
    quelle. Le reste (ex. le code régional FR-75) est ignoré avec un WARNING :
    ce ne serait pas une IRI."""

    spatial: list[str] = []
    for value in sps.texts("spatialCoverage"):
        try:
            spatial.append(v.COUNTRY.resolve(value.strip()))
        except UnknownVocabularyValueError:
            uri = sps.check_iri("spatialCoverage", value, "URI absolue ou code pays attendu")
            if uri:
                spatial.append(uri)
    return tuple(spatial)


def _read_references(sps: SpReader) -> tuple[str, ...]:
    """dct:isReferencedBy : une IRI par valeur valide, DOI normalisés."""

    references = (
        sps.check_iri("isReferencedBy", _doi_to_uri(value)) for value in sps.texts("isReferencedBy")
    )
    return tuple(reference for reference in references if reference)


def _read_period(sps: SpReader, start_name: str, end_name: str) -> PeriodOfTime | None:
    """PeriodOfTime à partir d'un couple de SP date (noms locaux) ;
    None si les deux bornes sont absentes ou inversées."""

    start, end = sps.dates_between(start_name, end_name)
    return PeriodOfTime(start_date=start, end_date=end) if (start or end) else None


def _warn_asset_not_a_dataset(report: IssueReport) -> None:
    """Une distribution est un Dataset DataHub : un asset d'un autre type
    (dashboard, `api` du serveur 1.9…) n'est pas lu, l'export continue (#191)."""

    report.warn(
        "dcat:distribution",
        "dataProductProperties.assets",
        "asset qui n'est pas un Dataset DataHub, non exporté",
    )


def _refuse_removed_asset(report: IssueReport, rdf_property: str) -> None:
    """Exclut le jeu : omettre l'asset publierait un jeu incomplet sans que son lecteur le
    sache (ADR-0008)."""

    report.add(
        Severity.ERROR,
        rdf_property,
        "dataProductProperties.assets",
        "asset supprimé dans DataHub mais encore cité : le retirer du DataProduct ou le restaurer",
    )


def _read_assets(
    ctx: ReadContext,
    dp: DataProductProperties,
    report: IssueReport,
    *,
    rights: str | None,
    license_: str | None,
    applicable_legislation: tuple[str, ...],
) -> tuple[list[Distribution], list[Distribution]]:
    """Distributions / échantillons depuis dataProductProperties.assets, avec
    dct:rights, dct:license et dcatap:applicableLegislation hérités du DataProduct.

    ADR-0006 : dès qu'un asset est déclaré output port, les assets hors port
    ne sont pas lus (ni distribution, ni anomalie), sauf les échantillons
    tagués dcat:sample, indépendants des ports. Sans port, tous les assets."""

    associations = dp.assets or []
    has_ports = any(a.outputPort for a in associations)
    distributions: list[Distribution] = []
    samples: list[Distribution] = []
    for association in associations:
        urn = association.destinationUrn
        is_dataset = urns.is_dataset(urn)
        if (
            has_ports
            and not association.outputPort
            and not (is_dataset and dataset_reader.is_sample_asset(ctx, urn))
        ):
            continue
        if not is_dataset:
            _warn_asset_not_a_dataset(report.about(urn, asset=urn))
            continue
        distribution = replace(
            dataset_reader.read_distribution(ctx, urn, report),
            rights=rights,
            license=license_,
            applicable_legislation=applicable_legislation,
        )
        if is_removed(ctx.get_entity(urn)):
            _refuse_removed_asset(
                report.about(urn, distribution.title),
                "adms:sample" if distribution.is_sample else "dcat:distribution",
            )
        (samples if distribution.is_sample else distributions).append(distribution)
    return distributions, samples


def read_data_product(
    ctx: ReadContext,
    dataproduct_urn: str,
    *,
    base_uri: str,
) -> HealthDataset:
    entity = ctx.get_entity(dataproduct_urn)
    if is_removed(entity):
        raise ValueError(f"{dataproduct_urn} est supprimé dans DataHub")
    dp = entity.get("dataProductProperties")
    title = text_or_none(dp.name) if dp else None
    if dp is None or title is None:
        raise ValueError(
            f"{dataproduct_urn} n'a pas de dataProductProperties.name "
            "— DataProduct invalide ou introuvable"
        )

    dataset_id = urns.data_product_id(dataproduct_urn)
    description = text_or_none(dp.description) or ""
    report = IssueReport(title, dataproduct_urn, [])
    sps = SpReader(entity, report)
    check_assigned_properties(ctx, entity, report)

    keywords = _read_keywords(entity, report)
    landing_page = absolute_iri_or_warn(
        dp.externalUrl,
        report,
        rdf_property="dcat:landingPage",
        datahub_field="dataProductProperties.externalUrl",
    )
    pages = _read_pages(entity, report)
    parent_iri = _read_parent_iri(ctx, dp, base_uri, report)

    # --- Champs structured properties, valeurs simples ---
    acronym = sps.text("acronym")
    dataset_type_code = sps.text("datasetType")
    dataset_type = sps.uri("datasetType")
    access_rights = sps.uri("accessRights")
    applicable_legislation = sps.uris("applicableLegislation")
    health_category = sps.uris("healthCategory")
    health_theme = sps.uris("healthTheme")
    personal_data = sps.uris("personalData")
    language = sps.uris("language")
    legal_basis = sps.uris("legalBasis")
    coding_system, code_values = _read_coding(sps)
    accrual_periodicity = sps.uri("publishingFrequency")

    spatial = _read_spatial(sps)
    conforms_to = sps.uris("referenceSpecification")
    license_text = sps.text("license")
    license_ = sps.iri("license")
    is_referenced_by = _read_references(sps)

    number_of_records = sps.integer("numberOfRecords")
    number_of_unique_individuals = sps.integer("numberOfUniqueIndividuals")
    min_typical_age, max_typical_age = sps.integers_between("minTypicalAge", "maxTypicalAge")
    population_coverage = sps.text("populationCoverage")
    provenance = sps.text("provenance")
    purpose = sps.text("purpose")

    issued = sps.date("issued")  # date, émis en xsd:date

    temporal = _read_period(sps, "temporalCoverageStart", "temporalCoverageEnd")
    retention_period = _read_period(sps, "retentionPeriodStart", "retentionPeriodEnd")

    # --- Agents (publisher / creator / hdab) — structured properties plates sur le DataProduct ---
    publisher = agents_reader.read_publisher(sps)
    creator = agents_reader.read_creator(sps)
    hdab = agents_reader.read_hdab(sps)
    contact_point = agents_reader.read_contact_point(sps)

    distributions, samples = _read_assets(
        ctx,
        dp,
        report,
        # Texte libre accepté : une licence qui n'est pas une IRI y reste (#242).
        rights=license_text,
        license_=license_,
        applicable_legislation=applicable_legislation,
    )
    # dct:modified : dernière modification des données, soit la plus récente
    # des distributions (datasetProperties.lastModified des assets). Le
    # DataProduct n'a pas d'horodatage propre (dataProductProperties n'en porte
    # pas, 1.7 comme 1.8) ; les échantillons, simples extraits, ne comptent pas.
    modified = max((d.modified for d in distributions if d.modified), default=None)

    return HealthDataset(
        source_urn=dataproduct_urn,
        dataset_id=dataset_id,
        identifier=_stable_iri(base_uri, dataproduct_urn),
        title=title,
        description=description,
        acronym=acronym,
        keywords=tuple(keywords),
        theme=(v.DATA_THEME_HEALTH,),
        dataset_type=dataset_type,
        dataset_type_label=v.DATASET_TYPE.labels_fr.get(dataset_type_code or ""),
        access_rights=access_rights,
        applicable_legislation=applicable_legislation,
        language=language,
        publisher=publisher,
        creator=creator,
        contact_point=contact_point,
        hdab=hdab,
        provenance=provenance,
        purpose=purpose,
        legal_basis=legal_basis,
        personal_data=personal_data,
        health_category=health_category,
        health_theme=health_theme,
        spatial=spatial,
        number_of_records=number_of_records,
        number_of_unique_individuals=number_of_unique_individuals,
        min_typical_age=min_typical_age,
        max_typical_age=max_typical_age,
        population_coverage=population_coverage,
        retention_period=retention_period,
        coding_system=coding_system,
        code_values=code_values,
        issued=issued,
        modified=modified,
        temporal=temporal,
        accrual_periodicity=accrual_periodicity,
        conforms_to=conforms_to,
        license=license_,
        is_referenced_by=is_referenced_by,
        landing_page=landing_page,
        pages=pages,
        parent_iri=parent_iri,
        distributions=tuple(distributions),
        samples=tuple(samples),
        reading_issues=tuple(report.issues),
    )
