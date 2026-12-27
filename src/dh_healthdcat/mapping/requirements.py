"""Ce que la Release 8 exige ou recommande (#247, ADR-0007).

Un champ absent, ou un élément incomplet, est signalé par `MappingReport`,
avec le nom du champ DataHub à renseigner. Seul un champ exigé donne une ERROR, qui
exclut le jeu. `tests/unit/test_required_fields.py` compare ces anomalies aux règles
officielles embarquées.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from dh_healthdcat.model import IssueReport, Severity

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


@dataclass(frozen=True, slots=True)
class MappingReport(IssueReport):
    """Compte rendu du mapping d'un jeu. `non_public` : son droit d'accès est
    NON_PUBLIC, dont dépendent les champs exigés."""

    non_public: bool = False

    def requires(self, rdf_property: str) -> bool:
        return self._severity_if_absent(rdf_property) is Severity.ERROR

    def missing(self, rdf_property: str, datahub_field: str) -> None:
        """Champ absent : ERROR s'il est exigé, WARNING s'il est recommandé."""

        severity = self._severity_if_absent(rdf_property)
        if severity is not None:
            self.add(severity, rdf_property, datahub_field, "manquant")

    def omitted(
        self, rdf_property: str, datahub_field: str, lost_with_it: Mapping[str, str] | None = None
    ) -> None:
        """Élément incomplet et non exigé : l'émettre serait une violation, son absence non.
        `lost_with_it` : ses champs remplis, et leur valeur, que l'export ne porte donc
        pas (#302)."""

        cited = ", ".join(f"{field} ({value!r})" for field, value in (lost_with_it or {}).items())
        lost = f", avec {cited}" if cited else ""
        self.warn(rdf_property, datahub_field, f"incomplet, omis de l'export{lost}")

    def _severity_if_absent(self, rdf_property: str) -> Severity | None:
        if rdf_property in RECOMMENDED:
            return Severity.WARNING
        if rdf_property in REQUIRED_IF_NON_PUBLIC and not self.non_public:
            return REQUIRED_IF_NON_PUBLIC[rdf_property]
        return Severity.ERROR
