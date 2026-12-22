"""structured properties du DataProduct → Agent / ContactPoint (modèle pivot).

`dct:publisher`, `dct:creator` et `healthdcatap:hdab` sont portés par des
structured properties **plates, directement sur le DataProduct**
(SP `publisherName`, `publisherHomepage`, …) — pas par un
CorpGroup référencé via un `ownershipType` personnalisé.

Ce choix n'est pas arbitraire : la première conception (CorpGroup +
`type: urn:li:ownershipType:healthdcat.publisher` dans `owners:`) s'est
révélée incompatible avec le connecteur d'ingestion réellement utilisé par
AP-HP (`aphp/datahub-yaml-source`). Son
`builders/common.py::build_ownership_aspect` écrit `owner.type` tel quel dans
le champ enum `OwnerClass.type`, sans jamais renseigner `typeUrn` — la
syntaxe `type: urn:li:ownershipType:...` n'y est pas interprétée comme un
type personnalisé (contrairement au SDK Python OSS `datahub dataproduct
upsert`, qui la supporte, lui). Par ailleurs, `kind: CORP_GROUP` et
`kind: OWNERSHIP_TYPE` n'existent tout simplement pas dans ce connecteur
(voir `ENTITY_DOC_TYPES_BY_KIND` dans `datahub_yaml_source/models.py`).

En revanche, `structuredProperties:` sur un document `DATA_PRODUCT` **est**
confirmé supporté (`builders/data_product.py::build_data_product`) — d'où
cette version plate, plus simple et surtout réellement chargeable.
"""

from __future__ import annotations

from dh_healthdcat import sp
from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.mapping.vocabularies import resolve_or_warn
from dh_healthdcat.model import Agent, ContactPoint, ValidationIssue
from dh_healthdcat.reader import props
from dh_healthdcat.reader.addresses import absolute_iri_or_warn, email_or_warn
from dh_healthdcat.reader.graph import ReadContext, SemitypedEntity


def _read_base_agent(
    ctx: ReadContext,
    entity: SemitypedEntity,
    dataset_name: str,
    dataset_urn: str,
    issues: list[ValidationIssue],
    *,
    prefix: str,
) -> Agent | None:
    """Lit les SP `{prefix}Name`, `{prefix}Homepage` et `{prefix}Email`.
    Retourne None si aucune des trois n'est renseignée (rôle non utilisé sur
    ce DataProduct — ex. `dct:creator`, souvent absent)."""

    name = props.get_string(ctx, entity, f"{prefix}Name", dataset_name, dataset_urn, issues)
    homepage = absolute_iri_or_warn(
        props.get_string(ctx, entity, f"{prefix}Homepage", dataset_name, dataset_urn, issues),
        rdf_property="foaf:homepage" if prefix == "creator" else "cv:contactPage",
        datahub_field=sp.qualified(f"{prefix}Homepage"),
        dataset_name=dataset_name,
        dataset_urn=dataset_urn,
        issues=issues,
    )
    email = email_or_warn(
        props.get_string(ctx, entity, f"{prefix}Email", dataset_name, dataset_urn, issues),
        rdf_property="foaf:mbox" if prefix == "creator" else "cv:email",
        datahub_field=sp.qualified(f"{prefix}Email"),
        dataset_name=dataset_name,
        dataset_urn=dataset_urn,
        issues=issues,
    )
    if not (name or homepage or email):
        return None
    return Agent(name=name or "", homepage=homepage or "", mbox=email or "")


def read_publisher(
    ctx: ReadContext,
    entity: SemitypedEntity,
    dataset_name: str,
    dataset_urn: str,
    issues: list[ValidationIssue],
) -> Agent | None:
    """dct:publisher → :HealthPublisherAgent_Shape (publisherType et publisherNote en plus)."""

    agent = _read_base_agent(ctx, entity, dataset_name, dataset_urn, issues, prefix="publisher")
    if agent is None:
        return None

    publisher_type_code = props.get_string(
        ctx, entity, "publisherType", dataset_name, dataset_urn, issues
    )
    publisher_type = resolve_or_warn(
        v.PUBLISHER_TYPE,
        publisher_type_code,
        dataset_name=dataset_name,
        dataset_urn=dataset_urn,
        datahub_field=sp.qualified("publisherType"),
        issues=issues,
    )
    publisher_note = props.get_string(
        ctx, entity, "publisherNote", dataset_name, dataset_urn, issues
    )

    return Agent(
        name=agent.name,
        homepage=agent.homepage,
        mbox=agent.mbox,
        publisher_type=publisher_type,
        publisher_note=publisher_note,
    )


def read_creator(
    ctx: ReadContext,
    entity: SemitypedEntity,
    dataset_name: str,
    dataset_urn: str,
    issues: list[ValidationIssue],
) -> Agent | None:
    """dct:creator → foaf:Agent simple (:Agent_Shape uniquement)."""

    return _read_base_agent(ctx, entity, dataset_name, dataset_urn, issues, prefix="creator")


def read_hdab(
    ctx: ReadContext,
    entity: SemitypedEntity,
    dataset_name: str,
    dataset_urn: str,
    issues: list[ValidationIssue],
) -> Agent | None:
    """healthdcatap:hdab → :HealthAgent_Shape (email ou page web exigé)."""

    return _read_base_agent(ctx, entity, dataset_name, dataset_urn, issues, prefix="hdab")


def read_contact_point(
    ctx: ReadContext,
    entity: SemitypedEntity,
    dataset_name: str,
    dataset_urn: str,
    issues: list[ValidationIssue],
) -> ContactPoint | None:
    """dcat:contactPoint — point de contact opérationnel, distinct du publisher.
    Sans nom, il prend celui du jeu ; None si aucune valeur utilisable."""

    name = props.get_string(ctx, entity, "contactPointName", dataset_name, dataset_urn, issues)
    raw_email = props.get_string(
        ctx, entity, "contactPointEmail", dataset_name, dataset_urn, issues
    )
    email = email_or_warn(
        raw_email,
        rdf_property="vcard:hasEmail",
        datahub_field=sp.qualified("contactPointEmail"),
        dataset_name=dataset_name,
        dataset_urn=dataset_urn,
        issues=issues,
    )
    url = absolute_iri_or_warn(
        props.get_string(ctx, entity, "contactPointUrl", dataset_name, dataset_urn, issues),
        rdf_property="vcard:hasURL",
        datahub_field=sp.qualified("contactPointUrl"),
        dataset_name=dataset_name,
        dataset_urn=dataset_urn,
        issues=issues,
    )
    if not (name or email or url):
        return None
    return ContactPoint(name=name or dataset_name, email=email, url=url)
