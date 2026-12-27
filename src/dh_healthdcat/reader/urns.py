"""Ce que dit un URN DataHub : seul module qui en connaît la forme (#268).

Un id ou un nom peut contenir « : » (`urn:li:dataProduct:cardio:venues`,
`urn:li:tag:dcat:sample`) : l'id d'un DataProduct est tout ce qui suit le type
d'entité. Seuls les mots-clés se contentent du dernier segment (`last_segment`).
"""

from __future__ import annotations

_DATA_PRODUCT = "urn:li:dataProduct:"
_DATASET = "urn:li:dataset:"
_DOMAIN = "urn:li:domain:"
_DATA_TYPE = "urn:li:dataType:datahub."
_STRUCTURED_PROPERTY = "urn:li:structuredProperty:"
_TAG = "urn:li:tag:"

_SAMPLE_TAG = f"{_TAG}dcat:sample"


def entity_type_of(urn: str) -> str:
    """`urn:li:<type>:…` → `<type>`."""

    prefix, sep, rest = urn.partition("urn:li:")
    entity_type, colon, _ = rest.partition(":")
    if prefix or not sep or not entity_type or not colon:
        raise ValueError(f"URN DataHub invalide : {urn!r}")
    return entity_type


def is_data_product(urn: str) -> bool:
    return urn.startswith(_DATA_PRODUCT)


def data_product_id(urn: str) -> str:
    """`DataProductKey.id` : `urn:li:dataProduct:cardio:venues` → `cardio:venues`."""

    if not is_data_product(urn):
        raise ValueError(f"URN de DataProduct attendu : {urn!r}")
    return urn.removeprefix(_DATA_PRODUCT)


def is_dataset(urn: str) -> bool:
    return urn.startswith(_DATASET)


def dataset_name(urn: str) -> str:
    """Nom technique d'un Dataset DataHub, extension de fichier comprise :
    `urn:li:dataset:(urn:li:dataPlatform:s3,Patient.ndjson,PROD)` → `Patient.ndjson`."""

    return urn.rsplit(",", 2)[-2] if "," in urn else urn


def is_sample_tag(urn: str) -> bool:
    """Le tag `dcat:sample`, qui fait d'un asset un échantillon."""

    return urn == _SAMPLE_TAG


def last_segment(urn: str) -> str:
    """Mot-clé tiré d'un tag ou d'un terme : `urn:li:tag:aphp:access` → `access`.
    N'identifie rien : deux URN différents peuvent avoir le même."""

    return urn.rsplit(":", 1)[-1]


def structured_property_urn(qualified_name: str) -> str:
    return _STRUCTURED_PROPERTY + qualified_name


def structured_property_name(urn: str) -> str:
    """Nom qualifié : `urn:li:structuredProperty:<nom>` → `<nom>`."""

    return urn.removeprefix(_STRUCTURED_PROPERTY)


def data_type_name(urn: str) -> str:
    """Type d'une SP : `urn:li:dataType:datahub.<type>` → `<type>`."""

    return urn.removeprefix(_DATA_TYPE)


def domain_urn(value: str) -> str:
    """URN d'un domaine, saisi en entier ou par son seul id."""

    return value if value.startswith(_DOMAIN) else _DOMAIN + value


def tag_urn(value: str) -> str:
    """URN d'un tag, saisi en entier ou par son seul nom."""

    return value if value.startswith(_TAG) else _TAG + value
