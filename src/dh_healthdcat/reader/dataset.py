"""DataHub Dataset → Distribution / adms:sample (+ csvw:Table/Column).

Un asset devient un `adms:sample` plutôt qu'un `dcat:distribution` s'il porte
le tag `dcat:sample` (globalTags) — convention Phase 0, voir
`docs/mapping.md` §5.5. Sans ce tag, c'est une `dcat:distribution` normale,
avec les exigences SHACL plus strictes que cela implique (byteSize, format,
rights, applicableLegislation — voir mapping/distribution.py).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from dh_healthdcat import sp
from dh_healthdcat.mapping import vocabularies as v
from dh_healthdcat.mapping.vocabularies import resolve_or_warn
from dh_healthdcat.model import Column, Distribution, Severity, Table, ValidationIssue
from dh_healthdcat.reader import props
from dh_healthdcat.reader.addresses import absolute_iri_or_warn
from dh_healthdcat.reader.graph import (
    ReadContext,
    SemitypedEntity,
    data_products_of,
    readable_field_path,
)

SAMPLE_TAG_URN = "urn:li:tag:dcat:sample"


def _millis_to_datetime(millis: int | None) -> datetime | None:
    if not millis:
        return None
    return datetime.fromtimestamp(millis / 1000, tz=UTC)


def is_sample_asset(ctx: ReadContext, dataset_urn: str) -> bool:
    entity = ctx.get_entity(dataset_urn)
    tags = entity.get("globalTags")
    if tags is None:
        return False
    return any(t.tag == SAMPLE_TAG_URN for t in tags.tags)


def _infer_format_code(dataset_name: str) -> str:
    """Dérive un code FileType à partir de l'extension du nom d'asset quand
    la SP `distributionFormat` n'est pas renseignée."""

    lowered = dataset_name.lower()
    for suffix, code in (
        (".ndjson", None),
        (".json", "JSON"),
        (".csv", "CSV"),
        (".parquet", "PARQUET"),
        (".xml", "XML"),
    ):
        if lowered.endswith(suffix):
            if code is None:
                return v.FILE_TYPE_NDJSON_FALLBACK  # NDJSON absent du vocabulaire HDH
            return code
    return "Other"  # clé exacte du vocabulaire FileType du HDH (pas "OTHER")


def _text(value: str | None) -> str | None:
    """`value`, ou None si elle est vide ou faite d'espaces."""

    return value if value and value.strip() else None


def _edited_descriptions(entity: SemitypedEntity) -> dict[str, str | None]:
    """Descriptions de colonnes saisies dans l'interface DataHub, par `fieldPath`
    exact et première entrée retenue, comme l'interface elle-même (#241)."""

    editable = entity.get("editableSchemaMetadata")
    descriptions: dict[str, str | None] = {}
    for info in editable.editableSchemaFieldInfo if editable else []:
        descriptions.setdefault(info.fieldPath, _text(info.description))
    return descriptions


def _map_column(field: Any, edited: dict[str, str | None]) -> Column:
    return Column(
        name=field.fieldPath,
        title=readable_field_path(field.fieldPath),
        description=edited.get(field.fieldPath) or _text(field.description),
        datatype=field.nativeDataType or "string",
        is_primary_key=bool(field.isPartOfKey),
    )


def read_distribution(
    ctx: ReadContext,
    dataset_urn: str,
    dataset_name: str,
    parent_dataset_name: str,
    issues: list[ValidationIssue],
) -> Distribution:
    """Traduit un Dataset DataHub (membre d'un DataProduct) en Distribution."""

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
    technical_name = dataset_urn.rsplit(",", 2)[-2] if "," in dataset_urn else dataset_urn
    title = dp.name if dp and dp.name else technical_name
    description = (editable.description if editable and editable.description else None) or (
        dp.description if dp else None
    )

    access_url = absolute_iri_or_warn(
        props.get_string(ctx, entity, "accessUrl", parent_dataset_name, dataset_urn, issues),
        rdf_property="dcat:accessURL",
        datahub_field=f"{sp.qualified('accessUrl')} (Dataset {title})",
        dataset_name=parent_dataset_name,
        dataset_urn=dataset_urn,
        issues=issues,
    )
    if not access_url and dp:
        access_url = absolute_iri_or_warn(
            dp.externalUrl,
            rdf_property="dcat:accessURL",
            datahub_field=f"datasetProperties.externalUrl (Dataset {title})",
            dataset_name=parent_dataset_name,
            dataset_urn=dataset_urn,
            issues=issues,
        )
    download_url = absolute_iri_or_warn(
        props.get_string(ctx, entity, "downloadUrl", parent_dataset_name, dataset_urn, issues),
        rdf_property="dcat:downloadURL",
        datahub_field=f"{sp.qualified('downloadUrl')} (Dataset {title})",
        dataset_name=parent_dataset_name,
        dataset_urn=dataset_urn,
        issues=issues,
    )

    format_code = props.get_string(
        ctx,
        entity,
        "distributionFormat",
        parent_dataset_name,
        dataset_urn,
        issues,
    )
    if not format_code:
        format_code = _infer_format_code(technical_name)
        if format_code == v.FILE_TYPE_NDJSON_FALLBACK:
            issues.append(
                ValidationIssue(
                    severity=Severity.WARNING,
                    dataset_name=parent_dataset_name,
                    dataset_urn=dataset_urn,
                    rdf_property="dct:format",
                    datahub_field=sp.qualified("distributionFormat"),
                    message=(
                        '".ndjson" absent du vocabulaire FileType du HDH — repli '
                        f'sur "{v.FILE_TYPE_NDJSON_FALLBACK}"'
                    ),
                )
            )
    # resolve_or_warn plutôt que .resolve() : un code FileType invalide ne doit
    # pas faire planter tout l'export (P0-6) — trouvé en pratique via un bug de
    # casse ("OTHER" vs "Other") qui crashait ici avant ce garde-fou.
    format_uri = resolve_or_warn(
        v.FILE_TYPE,
        format_code,
        dataset_name=parent_dataset_name,
        dataset_urn=dataset_urn,
        datahub_field=sp.qualified("distributionFormat"),
        issues=issues,
    )

    # adms:status — le SP explicite fixe le statut ; une dépréciation DataHub
    # écrase en WITHDRAWN (un asset déprécié n'est pas COMPLETED).
    status_uri = resolve_or_warn(
        v.DISTRIBUTION_STATUS,
        props.get_string(
            ctx,
            entity,
            "distributionStatus",
            parent_dataset_name,
            dataset_urn,
            issues,
        ),
        dataset_name=parent_dataset_name,
        dataset_urn=dataset_urn,
        datahub_field=sp.qualified("distributionStatus"),
        issues=issues,
    )
    if deprecation is not None and deprecation.deprecated:
        status_uri = v.DISTRIBUTION_STATUS.resolve("WITHDRAWN")

    table = None
    if schema is not None and schema.fields:
        edited = _edited_descriptions(entity)
        table = Table(title=title, columns=tuple(_map_column(f, edited) for f in schema.fields))

    is_sample = is_sample_asset(ctx, dataset_urn)

    # datasetProfile est un aspect timeseries (get_dataset_profile fait un appel
    # séparé de get_entity_semityped). Absence de profil -> byte_size reste
    # None ; mapping/distribution.py lève l'ERROR "dcat:byteSize manquant"
    # pour les dcat:distribution (pas les adms:sample, non concernées par
    # :healthDistribution_Shape) — pas la peine de dupliquer le signal ici.
    profile = ctx.get_dataset_profile(dataset_urn)
    byte_size = profile.sizeInBytes if profile is not None else None

    return Distribution(
        node_id=dataset_urn,
        title=title,
        is_sample=is_sample,
        description=description,
        access_url=access_url,
        download_url=download_url,
        format_uri=format_uri,
        byte_size=byte_size,
        rights=None,  # hérité au niveau DataProduct par l'appelant si besoin
        status_uri=status_uri,
        issued=_millis_to_datetime(dp.created.time if dp and dp.created else None),
        modified=_millis_to_datetime(dp.lastModified.time if dp and dp.lastModified else None),
        table=table,
        source_urn=dataset_urn,
        data_products=data_products_of(entity),
    )
