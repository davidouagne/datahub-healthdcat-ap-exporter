"""DataHub Dataset → Distribution / adms:sample (+ csvw:Table/Column).

Un asset devient un `adms:sample` plutôt qu'un `dcat:distribution` s'il porte
le tag `dcat:sample` (globalTags) — voir `docs/mapping.md`,
§ Principe. Sans ce tag, c'est une `dcat:distribution` normale.
"""

from __future__ import annotations

from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.model import Column, Distribution, IssueReport, Table
from dh_healthdcat.reader import urns
from dh_healthdcat.reader.graph import (
    ReadContext,
    SchemaField,
    SemitypedEntity,
    data_products_of,
    readable_field_path,
)
from dh_healthdcat.reader.props import SpReader
from dh_healthdcat.reader.values import (
    absolute_iri_or_warn,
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


def _infer_format_code(dataset_name: str) -> str | None:
    """Dérive un code FileType à partir de l'extension du nom d'asset quand
    la SP `distributionFormat` n'est pas renseignée. None si elle n'est pas connue,
    par exemple pour une table : le vocabulaire européen n'a pas de code « autre » (#251)."""

    lowered = dataset_name.lower()
    for suffix, code in (
        (".ndjson", v.FILE_TYPE_NDJSON_FALLBACK),  # NDJSON absent du vocabulaire
        (".json", "JSON"),
        (".csv", "CSV"),
        (".parquet", "PARQUET"),
        (".xml", "XML"),
    ):
        if lowered.endswith(suffix):
            return code
    return None


def _edited_descriptions(entity: SemitypedEntity) -> dict[str, str | None]:
    """Descriptions de colonnes saisies dans l'interface DataHub, par `fieldPath`
    exact et première entrée retenue, comme l'interface elle-même (#241)."""

    editable = entity.get("editableSchemaMetadata")
    descriptions: dict[str, str | None] = {}
    for info in editable.editableSchemaFieldInfo if editable else []:
        descriptions.setdefault(info.fieldPath, text_or_none(info.description))
    return descriptions


def _map_column(field: SchemaField, edited: dict[str, str | None]) -> Column:
    return Column(
        name=field.fieldPath,
        title=readable_field_path(field.fieldPath),
        description=edited.get(field.fieldPath) or text_or_none(field.description),
        datatype=text_or_none(field.nativeDataType) or "string",
        is_primary_key=bool(field.isPartOfKey),
    )


def read_distribution(
    ctx: ReadContext, dataset_urn: str, dataset_report: IssueReport
) -> Distribution:
    """Traduit un Dataset DataHub (membre d'un DataProduct) en Distribution.
    `dataset_report` est le compte rendu du jeu auquel elle appartient."""

    entity = ctx.get_entity(dataset_urn)
    dp = entity.get("datasetProperties")
    editable = entity.get("editableDatasetProperties")
    schema = entity.get("schemaMetadata")
    deprecation = entity.get("deprecation")

    # Le nom technique (segment "nom.qualifie" de l'URN, ex. "Patient.ndjson")
    # porte l'extension de fichier ; le displayName humain ("Patient (test...)")
    # ne l'a généralement pas. Les deux sont distincts : ne jamais inférer le
    # format depuis `title`, toujours depuis `technical_name` — bug réel
    # trouvé en testant contre une instance DataHub réelle, où `dp.name` était
    # un displayName sans extension et faisait systématiquement échouer la
    # détection de .ndjson/.csv/etc.
    technical_name = urns.dataset_name(dataset_urn)
    title = (
        (text_or_none(editable.name) if editable else None)
        or (text_or_none(dp.name) if dp else None)
        or technical_name
    )
    report = dataset_report.about(dataset_urn, title)
    sps = SpReader(entity, report)
    description = (text_or_none(editable.description) if editable else None) or (
        text_or_none(dp.description) if dp else None
    )

    access_url = sps.iri("accessUrl")
    if not access_url and dp:
        access_url = absolute_iri_or_warn(
            dp.externalUrl,
            report,
            rdf_property="dcat:accessURL",
            datahub_field="datasetProperties.externalUrl",
        )
    download_url = sps.iri("downloadUrl")

    format_code = sps.text("distributionFormat")
    if not format_code:
        format_code = _infer_format_code(technical_name)
        if technical_name.lower().endswith(".ndjson"):
            sps.warn(
                "distributionFormat",
                '".ndjson" absent du vocabulaire FileType du HDH — repli '
                f'sur "{v.FILE_TYPE_NDJSON_FALLBACK}"',
            )
    # Un code FileType invalide ne doit pas faire planter tout l'export (P0-6).
    # Sans format, mapping/distribution.py signale l'absence de dct:format, pour
    # une dcat:distribution seulement.
    format_uri = sps.resolve("distributionFormat", format_code)

    # adms:status — le SP explicite fixe le statut ; une dépréciation DataHub
    # écrase en WITHDRAWN (un asset déprécié n'est pas COMPLETED).
    status_uri = sps.uri("distributionStatus")
    if deprecation is not None and deprecation.deprecated:
        status_uri = v.DISTRIBUTION_STATUS.resolve("WITHDRAWN")

    table = None
    if schema is not None and schema.fields:
        edited = _edited_descriptions(entity)
        table = Table(title=title, columns=tuple(_map_column(f, edited) for f in schema.fields))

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
