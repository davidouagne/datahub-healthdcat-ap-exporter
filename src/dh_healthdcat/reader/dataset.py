"""DataHub Dataset → Distribution / adms:sample (+ csvw:Table/Column).

Un asset devient un `adms:sample` plutôt qu'un `dcat:distribution` s'il porte
le tag `dcat:sample` (globalTags) — voir `docs/mapping.md`,
§ Principe. Sans ce tag, c'est une `dcat:distribution` normale.
"""

from __future__ import annotations

from collections.abc import Collection, Container, Mapping

from dh_healthdcat.model import Column, Distribution, IssueReport, Table
from dh_healthdcat.reader import urns
from dh_healthdcat.reader.assigned_properties import check_assigned_properties
from dh_healthdcat.reader.graph import (
    ReadContext,
    SchemaField,
    SemitypedEntity,
    data_products_of,
    edited_primary_key,
    readable_field_path,
)
from dh_healthdcat.reader.props import SpReader
from dh_healthdcat.reader.values import (
    count_or_warn,
    datetime_or_warn,
    text_or_none,
)


def is_sample_asset(ctx: ReadContext, dataset_urn: str) -> bool:
    entity = ctx.get_entity(dataset_urn)
    tags = entity.get("globalTags")
    if tags is None:
        return False
    return any(urns.is_sample_tag(t.tag) for t in tags.tags)


def _edited_descriptions(
    entity: SemitypedEntity, paths: Container[str], report: IssueReport
) -> dict[str, str | None]:
    """Descriptions de colonnes saisies dans l'interface DataHub, par `fieldPath`
    exact et première entrée retenue, comme l'interface elle-même (#241). Celles qui ne
    servent pas, dont celles d'une colonne absente du schéma, donnent un WARNING (#302)."""

    editable = entity.get("editableSchemaMetadata")
    descriptions: dict[str, str | None] = {}
    unused: list[str] = []
    for info in editable.editableSchemaFieldInfo if editable else []:
        description = text_or_none(info.description)
        if info.fieldPath in paths and info.fieldPath not in descriptions:
            descriptions[info.fieldPath] = description
        elif description and description != descriptions.get(info.fieldPath):
            unused.append(f"{info.fieldPath!r} : {description!r}")
    if unused:
        report.warn(
            "csvw:column",
            "editableSchemaMetadata.editableSchemaFieldInfo[]",
            f"colonne absente du schéma ou décrite deux fois, description ignorée "
            f"({', '.join(unused)})",
        )
    return descriptions


def _read_table(entity: SemitypedEntity, title: str, report: IssueReport) -> Table | None:
    """csvw:Table, ou None si l'asset n'a aucune colonne. Deux colonnes de même `fieldPath`
    donneraient un seul nœud qui les mélange : la première est gardée, avec un WARNING."""

    schema = entity.get("schemaMetadata")
    fields: dict[str, SchemaField] = {}
    repeated: list[str] = []
    for field in schema.fields if schema else []:
        if field.fieldPath in fields:
            repeated.append(repr(field.fieldPath))
        else:
            fields[field.fieldPath] = field
    if repeated:
        report.warn(
            "csvw:column",
            "schemaMetadata.fields[].fieldPath",
            f"colonne en double, seule la première est exportée ({', '.join(repeated)})",
        )
    edited = _edited_descriptions(entity, fields, report)
    key = _primary_key(entity, fields, report)
    if not fields:
        return None
    return Table(title=title, columns=tuple(_map_column(f, edited, key) for f in fields.values()))


def _primary_key(
    entity: SemitypedEntity, fields: Mapping[str, SchemaField], report: IssueReport
) -> set[str]:
    """`fieldPath` des colonnes de la clé primaire, comme l'interface DataHub (#343) : la clé
    de la source, déclarée sur le schéma, sur les colonnes ou les deux ; la clé saisie
    seulement si la source n'en déclare pas."""

    schema = entity.get("schemaMetadata")
    declared = list(filter(text_or_none, (schema.primaryKeys if schema else None) or ()))
    # Colonnes en double comprises : elles désignent la même colonne exportée.
    on_columns = {f.fieldPath for f in (schema.fields if schema else ()) if f.isPartOfKey}
    edited = list(filter(text_or_none, edited_primary_key(entity)))

    if not (declared or on_columns):
        return _key_columns(edited, fields, report, "editablePrimaryKeys.primaryKeys")
    if edited:
        report.warn(
            "csvw:primaryKey",
            "editablePrimaryKeys.primaryKeys",
            "clé saisie ignorée, la source en déclare une "
            f"({', '.join(sorted(map(repr, edited)))})",
        )
    return on_columns | _key_columns(
        declared, fields, report, "schemaMetadata.primaryKeys", known=on_columns
    )


def _key_columns(
    paths: list[str],
    fields: Mapping[str, SchemaField],
    report: IssueReport,
    datahub_field: str,
    known: Collection[str] = (),
) -> set[str]:
    """Colonnes que désignent ces chemins, exacts ou sous leur forme lisible. Un chemin qui
    n'en désigne pas une seule est ignoré, avec un WARNING, sauf si des colonnes portent déjà
    la clé (`known`) sous cette forme."""

    key: set[str] = set()
    ignored: list[str] = []
    for path in dict.fromkeys(paths):
        readable = readable_field_path(path)
        matches = (
            [path] if path in fields else [p for p in fields if readable_field_path(p) == readable]
        )
        if len(matches) == 1:
            key.add(matches[0])
        elif not any(match in known for match in matches):
            ignored.append(repr(path))
    if ignored:
        report.warn(
            "csvw:primaryKey",
            datahub_field,
            f"une colonne du schéma attendue, valeur ignorée ({', '.join(ignored)})",
        )
    return key


def _map_column(field: SchemaField, edited: dict[str, str | None], key: set[str]) -> Column:
    return Column(
        name=field.fieldPath,
        title=readable_field_path(field.fieldPath),
        description=edited.get(field.fieldPath) or text_or_none(field.description),
        datatype=text_or_none(field.nativeDataType) or "string",
        is_primary_key=field.fieldPath in key,
    )


def read_distribution(
    ctx: ReadContext, dataset_urn: str, dataset_report: IssueReport
) -> Distribution:
    """Traduit un Dataset DataHub (membre d'un DataProduct) en Distribution.
    `dataset_report` est le compte rendu du jeu auquel elle appartient."""

    entity = ctx.get_entity(dataset_urn)
    dp = entity.get("datasetProperties")
    editable = entity.get("editableDatasetProperties")

    title = (
        (text_or_none(editable.name) if editable else None)
        or (text_or_none(dp.name) if dp else None)
        or urns.dataset_name(dataset_urn)  # nom technique
    )
    report = dataset_report.about(dataset_urn, title)
    sps = SpReader(entity, report)
    check_assigned_properties(ctx, entity, report)
    description = (text_or_none(editable.description) if editable else None) or (
        text_or_none(dp.description) if dp else None
    )

    # Une seule source par information (ADR-0008) : une SP vide ou invalide laisse le
    # champ absent, et mapping/distribution.py le signale s'il est exigé ou recommandé.
    access_url = sps.iri("accessUrl")
    download_url = sps.iri("downloadUrl")

    format_uri = sps.uri("distributionFormat")
    status_uri = sps.uri("distributionStatus")

    table = _read_table(entity, title, report)
    is_sample = is_sample_asset(ctx, dataset_urn)

    issued = datetime_or_warn(
        dp.created.time if dp and dp.created else None,
        report,
        rdf_property="dct:issued",
        datahub_field="datasetProperties.created.time",
    )
    modified = datetime_or_warn(
        dp.lastModified.time if dp and dp.lastModified else None,
        report,
        rdf_property="dct:modified",
        datahub_field="datasetProperties.lastModified.time",
    )

    # datasetProfile est un aspect timeseries (get_dataset_profile fait un appel
    # séparé de get_entity_semityped). Absence de profil -> byte_size reste
    # None, sans anomalie : la Release 8 n'exige pas dcat:byteSize (#247).
    profile = ctx.get_dataset_profile(dataset_urn)
    byte_size = count_or_warn(
        profile.sizeInBytes if profile is not None else None,
        report,
        rdf_property="dcat:byteSize",
        datahub_field="datasetProfile.sizeInBytes",
    )

    return Distribution(
        node_id=dataset_urn,
        title=title,
        is_sample=is_sample,
        description=description,
        access_url=access_url,
        download_url=download_url,
        format_uri=format_uri,
        byte_size=byte_size,
        status_uri=status_uri,
        issued=issued,
        modified=modified,
        table=table,
        source_urn=dataset_urn,
        data_products=data_products_of(entity),
    )
