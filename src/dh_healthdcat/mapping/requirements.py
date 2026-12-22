"""Ce que la Release 8 exige ou recommande (#247, ADR-0007).

Un champ absent, ou un élément incomplet, est signalé dans `HealthDataset.issues`
avec le nom du champ DataHub à renseigner. Seul un champ exigé donne une ERROR, qui
exclut le jeu. `tests/unit/test_required_fields.py` compare ces anomalies aux règles
officielles embarquées.
"""

from __future__ import annotations

from dh_healthdcat.model import Severity, ValidationIssue

# Recommandés dans les trois profils.
RECOMMENDED = frozenset(
    {
        "dct:publisher",
        "dpv:hasPurpose",
        "healthdcatap:healthTheme",
        "adms:sample",
        "dct:format",
        "dct:license",
    }
)
# Exigés d'un jeu NON_PUBLIC seulement : sévérité dans les autres cas, y compris
# quand le droit d'accès est absent. None : ni exigé ni recommandé, donc rien à dire.
REQUIRED_IF_NON_PUBLIC: dict[str, Severity | None] = {
    "dcat:keyword": Severity.WARNING,
    "dcat:contactPoint": Severity.WARNING,
    "dct:type": None,
    "dct:provenance": None,
}


def _severity_if_absent(rdf_property: str, *, non_public: bool) -> Severity | None:
    if rdf_property in RECOMMENDED:
        return Severity.WARNING
    if rdf_property in REQUIRED_IF_NON_PUBLIC and not non_public:
        return REQUIRED_IF_NON_PUBLIC[rdf_property]
    return Severity.ERROR


def report_missing(
    issues: list[ValidationIssue],
    dataset_name: str,
    dataset_urn: str,
    rdf_property: str,
    datahub_field: str,
    *,
    non_public: bool = False,
    asset: str | None = None,
) -> None:
    """Champ absent, du DataProduct ou de `asset` (son titre).

    `non_public` ne compte que pour `REQUIRED_IF_NON_PUBLIC`."""

    severity = _severity_if_absent(rdf_property, non_public=non_public)
    if severity is None:
        return
    issues.append(
        ValidationIssue(
            severity=severity,
            dataset_name=dataset_name,
            dataset_urn=dataset_urn,
            rdf_property=rdf_property,
            datahub_field=datahub_field,
            message="manquant",
            asset=asset,
        )
    )


def report_omitted(
    issues: list[ValidationIssue],
    dataset_name: str,
    dataset_urn: str,
    rdf_property: str,
    datahub_field: str,
    *,
    asset: str | None = None,
) -> None:
    """Élément incomplet et non exigé : l'émettre serait une violation, son absence non."""

    issues.append(
        ValidationIssue(
            severity=Severity.WARNING,
            dataset_name=dataset_name,
            dataset_urn=dataset_urn,
            rdf_property=rdf_property,
            datahub_field=datahub_field,
            message="incomplet, omis de l'export",
            asset=asset,
        )
    )
