"""DataProduct DataHub → HealthDataset (modèle pivot complet).

Orchestre reader/props.py, reader/agents.py et reader/dataset.py. C'est ici
que les codes courts des structured properties sont résolus vers des URI
d'autorité via `mapping/vocabularies.py` — un code hors vocabulaire ne fait
pas échouer tout l'export : il est journalisé en `Severity.WARNING` et
ignoré, cohérent avec la philosophie « rapport complet en un passage » de
G4/P0-6.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote, urlsplit

from dh_healthdcat import sp
from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.mapping.vocabularies import (
    UnknownVocabularyValueError,
    Vocabulary,
    resolve_many_or_warn,
    resolve_or_warn,
)
from dh_healthdcat.model import (
    Distribution,
    HealthDataset,
    PeriodOfTime,
    Severity,
    ValidationIssue,
)
from dh_healthdcat.reader import agents as agents_reader
from dh_healthdcat.reader import dataset as dataset_reader
from dh_healthdcat.reader import props
from dh_healthdcat.reader.graph import ReadContext, SemitypedEntity, parent_data_product

DATAPRODUCT_URN_PREFIX = "urn:li:dataProduct:"
DATASET_URN_PREFIX = "urn:li:dataset:"


def _dataset_id_from_urn(urn: str) -> str:
    return urn.rsplit(":", 1)[-1]


def _stable_iri(base_uri: str, dataproduct_urn: str) -> str:
    """IRI stable d'un DataProduct, `{base_uri}/dataset/{id}` : son
    dct:identifier, et la cible des liens vers lui (ADR-0006 §4)."""

    return f"{base_uri}/dataset/{_dataset_id_from_urn(dataproduct_urn)}"


def _read_parent_iri(
    dp: Any, base_uri: str, title: str, urn: str, issues: list[ValidationIssue]
) -> str | None:
    """IRI stable du parent direct (ADR-0006). Le parent n'est pas lu : son
    IRI ne dépend que de son id. Une valeur qui n'est pas un URN de
    DataProduct est ignorée avec un WARNING : elle donnerait une IRI fausse."""

    parent_urn = parent_data_product(dp)
    if not parent_urn:
        return None
    if parent_urn.startswith(DATAPRODUCT_URN_PREFIX):
        return _stable_iri(base_uri, parent_urn)
    issues.append(
        ValidationIssue(
            severity=Severity.WARNING,
            dataset_name=title,
            dataset_urn=urn,
            rdf_property="dcat:qualifiedRelation",
            datahub_field="dataProductProperties.parentDataProduct",
            message=f"URN de DataProduct attendu, parent ignoré ({parent_urn!r})",
        )
    )
    return None


def _warn_undeclared_properties(
    ctx: ReadContext,
    entity: SemitypedEntity,
    dataset_name: str,
    dataset_urn: str,
    issues: list[ValidationIssue],
) -> None:
    """Signale toute structured property assignée sur l'entité mais absente du
    référentiel (`ctx.property_definitions`, chargé une fois via
    `StructuredProperties.list()` — P0-2). Un cas typique : une propriété
    renommée ou retirée d'`assets.yml` mais encore assignée sur d'anciens
    DataProducts — un signe de dérive qu'on veut voir, pas laisser filer en
    silence."""

    aspect = entity.get("structuredProperties")
    if aspect is None:
        return
    known = ctx.property_definitions
    for assignment in aspect.properties:
        qualified_name = assignment.propertyUrn.removeprefix(props.STRUCTURED_PROPERTY_PREFIX)
        if qualified_name not in known:
            issues.append(
                ValidationIssue(
                    severity=Severity.WARNING,
                    dataset_name=dataset_name,
                    dataset_urn=dataset_urn,
                    rdf_property="(référentiel)",
                    datahub_field=qualified_name,
                    message=(
                        "propriété structurée assignée mais absente du référentiel "
                        "DataHub (assets.yml a-t-il changé ?)"
                    ),
                )
            )


def _resolve_many(
    vocab: Vocabulary,
    codes: tuple[str, ...],
    dataset_name: str,
    dataset_urn: str,
    datahub_field: str,
    issues: list[ValidationIssue],
) -> tuple[str, ...]:
    return resolve_many_or_warn(
        vocab,
        codes,
        dataset_name=dataset_name,
        dataset_urn=dataset_urn,
        datahub_field=datahub_field,
        issues=issues,
    )


def _read_coding(
    ctx: ReadContext,
    entity: SemitypedEntity,
    title: str,
    urn: str,
    issues: list[ValidationIssue],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """URI de hasCodingSystem et textes de hasCodeValues (ADR-0007 §4).

    Une terminologie nationale n'a pas d'URI européenne propre : elle est
    gardée en texte, avec un WARNING. CCAM et NABM déclarent en plus la même
    catégorie européenne, émise une seule fois."""

    vocab, datahub_field = v.CODING_SYSTEM, sp.qualified("coding")
    codes = props.get_strings(ctx, entity, "coding", title, urn, issues)
    national = tuple(dict.fromkeys(code for code in codes if code in vocab.code_values))
    for code in national:
        issues.append(
            ValidationIssue(
                severity=Severity.WARNING,
                dataset_name=title,
                dataset_urn=urn,
                rdf_property="healthdcatap:hasCodeValues",
                datahub_field=datahub_field,
                message=f'terminologie nationale "{code}" absente du vocabulaire européen, '
                "émise en texte",
            )
        )
    with_uri = tuple(c for c in codes if c in vocab.code_to_uri or c not in national)
    uris = _resolve_many(vocab, with_uri, title, urn, datahub_field, issues)
    return tuple(dict.fromkeys(uris)), tuple(vocab.code_values[code] for code in national)


def _resolve_one(
    vocab: Vocabulary,
    code: str | None,
    dataset_name: str,
    dataset_urn: str,
    datahub_field: str,
    issues: list[ValidationIssue],
) -> str | None:
    return resolve_or_warn(
        vocab,
        code,
        dataset_name=dataset_name,
        dataset_urn=dataset_urn,
        datahub_field=datahub_field,
        issues=issues,
    )


def _doi_to_uri(value: str) -> str:
    """`dct:isReferencedBy` attend une IRI. Un DOI nu (`10.1234/…`) ou préfixé
    `doi:` est normalisé en `https://doi.org/…` ; le reste (URL déjà complète,
    autre URN) passe tel quel."""

    stripped = value.strip()
    if stripped.lower().startswith("doi:"):
        return f"https://doi.org/{stripped[4:].strip()}"
    if stripped.startswith("10."):
        return f"https://doi.org/{stripped}"
    return stripped


def _as_uri(value: str, base: str) -> str:
    """Si `value` ressemble déjà à une URI, la renvoie telle quelle ; sinon la
    forge sous `base` (`<base>/<code>`) pour rester `sh:nodeKind sh:IRI`-
    compatible (ex. dct:conformsTo attend une IRI, pas un code libre)."""

    if value.startswith(("http://", "https://")) or ":" in value.split("/", 1)[0]:
        return value
    return f"{base}/{quote(value, safe='')}"


def _absolute_iri_or_warn(
    value: str | None,
    rdf_property: str,
    datahub_field: str,
    title: str,
    urn: str,
    issues: list[ValidationIssue],
) -> str | None:
    """`value` s'il est utilisable comme IRI absolue (schéma présent, aucun
    espace), sinon None et un WARNING : une URL mal saisie dans DataHub ne
    doit pas faire échouer l'export d'un DataProduct par ailleurs valide."""

    if not value or not value.strip():
        return None
    candidate = value.strip()
    if urlsplit(candidate).scheme and not any(c.isspace() for c in candidate):
        return candidate
    issues.append(
        ValidationIssue(
            severity=Severity.WARNING,
            dataset_name=title,
            dataset_urn=urn,
            rdf_property=rdf_property,
            datahub_field=datahub_field,
            message=f"IRI absolue attendue, valeur ignorée ({value!r})",
        )
    )
    return None


def _read_pages(
    entity: SemitypedEntity, title: str, urn: str, issues: list[ValidationIssue]
) -> tuple[str, ...]:
    """foaf:page : un par lien de `institutionalMemory` (documentation du
    DataProduct), dans l'ordre DataHub, sans doublon."""

    memory = entity.get("institutionalMemory")
    pages: list[str] = []
    for element in memory.elements if memory else []:
        page = _absolute_iri_or_warn(
            element.url, "foaf:page", "institutionalMemory.elements[].url", title, urn, issues
        )
        if page and page not in pages:
            pages.append(page)
    return tuple(pages)


def _read_keywords(ctx: ReadContext, entity: SemitypedEntity) -> list[str]:
    """Mots-clés : tags « porteurs de sens » (hors dcat:sample) + libellés des
    glossary terms (ou leur id local à défaut de glossaryTermInfo.name)."""

    keywords: list[str] = []
    tags = entity.get("globalTags")
    if tags:
        for t in tags.tags:
            local = t.tag.rsplit(":", 1)[-1]
            if local not in ("dcat:sample",):
                keywords.append(local)
    glossary = entity.get("glossaryTerms")
    if glossary:
        for term in glossary.terms:
            term_entity = ctx.get_entity(term.urn)
            info = term_entity.get("glossaryTermInfo")
            keywords.append(info.name if info and info.name else term.urn.rsplit(":", 1)[-1])
    return keywords


def _read_spatial(
    ctx: ReadContext, entity: SemitypedEntity, title: str, urn: str, issues: list[ValidationIssue]
) -> list[str]:
    """dct:spatial : URI telle quelle, sinon code pays résolu via v.COUNTRY,
    sinon le code brut (URI d'un autre référentiel, ou code régional FR-75)."""

    spatial: list[str] = []
    for code in props.get_strings(ctx, entity, "spatialCoverage", title, urn, issues):
        if code.startswith("http"):
            spatial.append(code)
            continue
        try:
            spatial.append(v.COUNTRY.resolve(code))
        except UnknownVocabularyValueError:
            spatial.append(code)
    return spatial


def _read_conforms_to(
    ctx: ReadContext,
    entity: SemitypedEntity,
    title: str,
    urn: str,
    issues: list[ValidationIssue],
    base_uri: str,
) -> list[str]:
    """dct:conformsTo : code résolu via v.REFERENCE_SPECIFICATION, sinon
    forgé sous l'URI de base, `<base_uri>/conformsTo/<code>` (OSIRIS & co.)."""

    conforms_to: list[str] = []
    for code in props.get_strings(ctx, entity, "referenceSpecification", title, urn, issues):
        try:
            conforms_to.append(v.REFERENCE_SPECIFICATION.resolve(code))
        except UnknownVocabularyValueError:
            conforms_to.append(_as_uri(code, f"{base_uri}/conformsTo"))
    return conforms_to


def _read_period(
    entity: SemitypedEntity,
    start_prop: str,
    end_prop: str,
    title: str,
    urn: str,
    issues: list[ValidationIssue],
) -> PeriodOfTime | None:
    """PeriodOfTime à partir d'un couple de SP date (noms locaux) ;
    None si les deux bornes sont absentes."""

    start = props.get_date(entity, start_prop, title, urn, issues)
    end = props.get_date(entity, end_prop, title, urn, issues)
    return PeriodOfTime(start_date=start, end_date=end) if (start or end) else None


def _warn_asset_not_a_dataset(urn: str, title: str, issues: list[ValidationIssue]) -> None:
    """Une distribution est un Dataset DataHub : un asset d'un autre type
    (dashboard, `api` du serveur 1.9…) n'est pas lu, l'export continue (#191)."""

    issues.append(
        ValidationIssue(
            severity=Severity.WARNING,
            dataset_name=title,
            dataset_urn=urn,
            rdf_property="dcat:distribution",
            datahub_field="dataProductProperties.assets",
            message="asset qui n'est pas un Dataset DataHub, non exporté",
        )
    )


def _read_assets(
    ctx: ReadContext,
    dp: Any,
    title: str,
    issues: list[ValidationIssue],
    inherited_license: str | None,
    inherited_legislation: tuple[str, ...],
) -> tuple[list[Distribution], list[Distribution]]:
    """Distributions / échantillons depuis dataProductProperties.assets, avec
    héritage dct:rights et dcatap:applicableLegislation du DataProduct.

    ADR-0006 : dès qu'un asset est déclaré output port, les assets hors port
    ne sont pas lus (ni distribution, ni anomalie), sauf les échantillons
    tagués dcat:sample, indépendants des ports. Sans port, tous les assets."""

    associations = dp.assets or []
    has_ports = any(a.outputPort for a in associations)
    distributions: list[Distribution] = []
    samples: list[Distribution] = []
    for association in associations:
        is_dataset = association.destinationUrn.startswith(DATASET_URN_PREFIX)
        if (
            has_ports
            and not association.outputPort
            and not (is_dataset and dataset_reader.is_sample_asset(ctx, association.destinationUrn))
        ):
            continue
        if not is_dataset:
            _warn_asset_not_a_dataset(association.destinationUrn, title, issues)
            continue
        distribution = dataset_reader.read_distribution(
            ctx, association.destinationUrn, association.destinationUrn, title, issues
        )
        if distribution.rights is None and inherited_license:
            distribution = _with_rights(distribution, inherited_license)
        if not distribution.applicable_legislation and inherited_legislation:
            distribution = _with_legislation(distribution, inherited_legislation)
        (samples if distribution.is_sample else distributions).append(distribution)
    return distributions, samples


def read_data_product(
    ctx: ReadContext,
    dataproduct_urn: str,
    *,
    base_uri: str,
) -> HealthDataset:
    entity = ctx.get_entity(dataproduct_urn)
    dp = entity.get("dataProductProperties")
    if dp is None or not dp.name:
        raise ValueError(
            f"{dataproduct_urn} n'a pas de dataProductProperties.name "
            "— DataProduct invalide ou introuvable"
        )

    dataset_id = _dataset_id_from_urn(dataproduct_urn)
    title = dp.name
    description = dp.description or ""
    issues: list[ValidationIssue] = []
    _warn_undeclared_properties(ctx, entity, title, dataproduct_urn, issues)

    keywords = _read_keywords(ctx, entity)
    landing_page = _absolute_iri_or_warn(
        dp.externalUrl,
        "dcat:landingPage",
        "dataProductProperties.externalUrl",
        title,
        dataproduct_urn,
        issues,
    )
    pages = _read_pages(entity, title, dataproduct_urn, issues)
    parent_iri = _read_parent_iri(dp, base_uri, title, dataproduct_urn, issues)

    # --- Champs structured properties, valeurs simples ---
    acronym = props.get_string(ctx, entity, "acronym", title, dataproduct_urn, issues)
    dataset_type = _resolve_one(
        v.DATASET_TYPE,
        props.get_string(ctx, entity, "datasetType", title, dataproduct_urn, issues),
        title,
        dataproduct_urn,
        sp.qualified("datasetType"),
        issues,
    )
    access_rights = _resolve_one(
        v.ACCESS_RIGHTS,
        props.get_string(ctx, entity, "accessRights", title, dataproduct_urn, issues),
        title,
        dataproduct_urn,
        sp.qualified("accessRights"),
        issues,
    )
    applicable_legislation = _resolve_many(
        v.APPLICABLE_REGULATIONS,
        props.get_strings(ctx, entity, "applicableLegislation", title, dataproduct_urn, issues),
        title,
        dataproduct_urn,
        sp.qualified("applicableLegislation"),
        issues,
    )
    health_category = _resolve_many(
        v.HEALTH_CATEGORY,
        props.get_strings(ctx, entity, "healthCategory", title, dataproduct_urn, issues),
        title,
        dataproduct_urn,
        sp.qualified("healthCategory"),
        issues,
    )
    health_theme = _resolve_many(
        v.HEALTH_THEME,
        props.get_strings(ctx, entity, "healthTheme", title, dataproduct_urn, issues),
        title,
        dataproduct_urn,
        sp.qualified("healthTheme"),
        issues,
    )
    personal_data = _resolve_many(
        v.PERSONAL_DATA,
        props.get_strings(ctx, entity, "personalData", title, dataproduct_urn, issues),
        title,
        dataproduct_urn,
        sp.qualified("personalData"),
        issues,
    )
    language = _resolve_many(
        v.LANGUAGE,
        props.get_strings(ctx, entity, "language", title, dataproduct_urn, issues),
        title,
        dataproduct_urn,
        sp.qualified("language"),
        issues,
    )
    legal_basis = _resolve_many(
        v.LEGAL_BASIS,
        props.get_strings(ctx, entity, "legalBasis", title, dataproduct_urn, issues),
        title,
        dataproduct_urn,
        sp.qualified("legalBasis"),
        issues,
    )
    coding_system, code_values = _read_coding(ctx, entity, title, dataproduct_urn, issues)
    accrual_periodicity = _resolve_one(
        v.FREQUENCY,
        props.get_string(ctx, entity, "publishingFrequency", title, dataproduct_urn, issues),
        title,
        dataproduct_urn,
        sp.qualified("publishingFrequency"),
        issues,
    )

    spatial = _read_spatial(ctx, entity, title, dataproduct_urn, issues)
    conforms_to = _read_conforms_to(ctx, entity, title, dataproduct_urn, issues, base_uri)
    license_ = props.get_string(ctx, entity, "license", title, dataproduct_urn, issues)
    is_referenced_by = tuple(
        _doi_to_uri(ref)
        for ref in props.get_strings(ctx, entity, "isReferencedBy", title, dataproduct_urn, issues)
    )

    number_of_records = props.get_int(entity, "numberOfRecords", title, dataproduct_urn, issues)
    number_of_unique_individuals = props.get_int(
        entity, "numberOfUniqueIndividuals", title, dataproduct_urn, issues
    )
    min_typical_age = props.get_int(entity, "minTypicalAge", title, dataproduct_urn, issues)
    max_typical_age = props.get_int(entity, "maxTypicalAge", title, dataproduct_urn, issues)
    population_coverage = props.get_string(
        ctx, entity, "populationCoverage", title, dataproduct_urn, issues
    )
    provenance = props.get_string(ctx, entity, "provenance", title, dataproduct_urn, issues)
    purpose = props.get_string(ctx, entity, "purpose", title, dataproduct_urn, issues)

    issued = props.get_date(
        entity, "issued", title, dataproduct_urn, issues
    )  # date, émis en xsd:date

    temporal = _read_period(
        entity,
        "temporalCoverageStart",
        "temporalCoverageEnd",
        title,
        dataproduct_urn,
        issues,
    )
    retention_period = _read_period(
        entity,
        "retentionPeriodStart",
        "retentionPeriodEnd",
        title,
        dataproduct_urn,
        issues,
    )

    # --- Agents (publisher / creator / hdab) — structured properties plates sur le DataProduct ---
    publisher = agents_reader.read_publisher(ctx, entity, title, dataproduct_urn, issues)
    creator = agents_reader.read_creator(ctx, entity, title, dataproduct_urn, issues)
    hdab = agents_reader.read_hdab(ctx, entity, title, dataproduct_urn, issues)
    contact_point = agents_reader.read_contact_point(ctx, entity, title, dataproduct_urn, issues)

    distributions, samples = _read_assets(ctx, dp, title, issues, license_, applicable_legislation)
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
        spatial=tuple(spatial),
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
        conforms_to=tuple(c for c in conforms_to if c),
        license=license_,
        is_referenced_by=is_referenced_by,
        landing_page=landing_page,
        pages=pages,
        parent_iri=parent_iri,
        distributions=tuple(distributions),
        samples=tuple(samples),
        issues=issues,
    )


def _with_rights(distribution: Distribution, rights: str) -> Distribution:
    from dataclasses import replace

    return replace(distribution, rights=rights)


def _with_legislation(distribution: Distribution, legislation: tuple[str, ...]) -> Distribution:
    from dataclasses import replace

    return replace(distribution, applicable_legislation=legislation)
