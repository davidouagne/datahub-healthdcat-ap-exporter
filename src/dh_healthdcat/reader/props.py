"""Lecture des structured properties (SP) d'une entité, selon leur définition canonique.

`SpReader` rend la valeur finale d'une SP : valeur brute, coercition, vocabulaire,
contrôle d'IRI ou d'email. La méthode appelée dit la nature de la valeur attendue ;
`sp_definitions.yml` dit le type, la cardinalité, les entités et le vocabulaire. Une
lecture qui contredit la définition est un bug de l'exporteur (`SpContractError`).

La coercition est tolérante : `PrimitivePropertyValue` (le type PDL sur le fil) n'est
qu'une union `string | double`, une SP `number` ou `date` peut donc arriver en chaîne
(cas avéré sur `numberOfRecords`, stockée `"1000000000"`). Un écart donne un
avertissement, pas un échec (P0-3).
"""

from __future__ import annotations

import datetime as dt
from typing import TypeVar

from dh_healthdcat import sp, sp_definitions
from dh_healthdcat.mapping import vocabularies
from dh_healthdcat.model import IssueReport
from dh_healthdcat.reader.addresses import absolute_iri_or_warn, email_or_warn
from dh_healthdcat.reader.graph import SemitypedEntity, entity_type_of

STRUCTURED_PROPERTY_PREFIX = "urn:li:structuredProperty:"

_T = TypeVar("_T")
_TEXT = ("string", "rich_text")
_COERCION = "(coercition)"


class SpContractError(Exception):
    """Le code lit une SP autrement que sa définition ne le permet.

    Pas une `ValueError` : `prepare()` la prendrait pour un jeu illisible."""


class SpReader:
    """Les SP d'une entité, par nom local. `report` désigne cette entité."""

    def __init__(self, entity: SemitypedEntity, report: IssueReport) -> None:
        self.report = report
        self._entity = entity
        self._entity_type = entity_type_of(report.dataset_urn)
        self._texts: dict[str, tuple[str, ...]] = {}

    # --- Texte saisi, y compris pour une SP à vocabulaire ----------------------

    def text(self, name: str) -> str | None:
        self._check(name, _TEXT, "SINGLE")
        return _first(self._entered_texts(name))

    def texts(self, name: str) -> tuple[str, ...]:
        self._check(name, _TEXT, "MULTIPLE")
        return self._entered_texts(name)

    # --- Code traduit par le vocabulaire de la définition ----------------------

    def uri(self, name: str) -> str | None:
        """URI du code saisi ; un code inconnu est ignoré avec un avertissement."""

        vocabulary = self._vocabulary(name, "SINGLE")
        code = _first(self._entered_texts(name))
        return vocabularies.resolve_or_warn(vocabulary, code, sp.qualified(name), self.report)

    def uris(self, name: str) -> tuple[str, ...]:
        vocabulary = self._vocabulary(name, "MULTIPLE")
        codes = self._entered_texts(name)
        return vocabularies.resolve_many_or_warn(vocabulary, codes, sp.qualified(name), self.report)

    # --- Valeurs libres contrôlées ---------------------------------------------

    def iri(self, name: str, rdf_property: str, *, field_suffix: str = "") -> str | None:
        """IRI absolue, sinon None. `rdf_property` et `field_suffix` ne servent qu'à
        l'avertissement."""

        return absolute_iri_or_warn(
            self.text(name),
            self.report,
            rdf_property=rdf_property,
            datahub_field=sp.qualified(name) + field_suffix,
        )

    def email(self, name: str, rdf_property: str) -> str | None:
        return email_or_warn(
            self.text(name),
            self.report,
            rdf_property=rdf_property,
            datahub_field=sp.qualified(name),
        )

    # --- Nombres et dates ------------------------------------------------------

    def integer(self, name: str) -> int | None:
        self._check(name, ("number",), "SINGLE")
        return _first(_integers(self._raw(name), sp.qualified(name), self.report))

    def date(self, name: str) -> dt.date | None:
        self._check(name, ("date",), "SINGLE")
        return _first(_dates(self._raw(name), sp.qualified(name), self.report))

    # --- Interne ---------------------------------------------------------------

    def _check(self, name: str, types: tuple[str, ...], cardinality: str) -> None:
        definition = sp_definitions.by_name().get(name)
        if definition is None:
            raise SpContractError(f"{name} : aucune définition dans sp_definitions.yml")
        if definition.type not in types:
            raise SpContractError(f"{name} est de type {definition.type}, pas {' ou '.join(types)}")
        if definition.cardinality != cardinality:
            raise SpContractError(f"{name} est {definition.cardinality}, pas {cardinality}")
        if self._entity_type not in definition.entity_types:
            raise SpContractError(f"{name} n'est pas déclarée pour l'entité {self._entity_type}")

    def _vocabulary(self, name: str, cardinality: str) -> vocabularies.Vocabulary:
        self._check(name, _TEXT, cardinality)
        vocabulary = sp_definitions.by_name()[name].vocabulary
        if vocabulary is None:
            raise SpContractError(f"{name} n'a pas de vocabulaire dans sp_definitions.yml")
        return vocabularies.load(vocabulary)

    def _raw(self, name: str) -> list[str | float]:
        aspect = self._entity.get("structuredProperties")
        if aspect is None:
            return []
        urn = STRUCTURED_PROPERTY_PREFIX + sp.qualified(name)
        return [v for a in aspect.properties if a.propertyUrn == urn for v in a.values]

    def _entered_texts(self, name: str) -> tuple[str, ...]:
        """Converties une seule fois : lire le code puis l'URI n'avertit pas deux fois."""

        if name not in self._texts:
            self._texts[name] = _strings(self._raw(name), sp.qualified(name), self.report)
        return self._texts[name]


def _first(values: tuple[_T, ...]) -> _T | None:
    return values[0] if values else None


def _strings(values: list[str | float], field: str, report: IssueReport) -> tuple[str, ...]:
    for v in values:
        if not isinstance(v, str):
            message = f"attendu texte, reçu nombre ({v!r}) — converti tel quel"
            report.warn(_COERCION, field, message)
    return tuple(str(v) for v in values)


def _integers(values: list[str | float], field: str, report: IssueReport) -> tuple[int, ...]:
    out: list[int] = []
    for v in values:
        try:
            number = int(float(v)) if isinstance(v, str) else int(v)
        except (ValueError, OverflowError):  # OverflowError : infini (#255)
            report.warn(_COERCION, field, f"valeur non numérique ignorée ({v!r})")
            continue
        out.append(number)
        if isinstance(v, str):
            report.warn(_COERCION, field, f"attendu nombre, reçu texte ({v!r}) — converti")
    return tuple(out)


def _dates(values: list[str | float], field: str, report: IssueReport) -> tuple[dt.date, ...]:
    out: list[dt.date] = []
    for v in values:
        text = str(v)
        try:
            out.append(dt.date.fromisoformat(text[:10]))
        except ValueError:
            report.warn(_COERCION, field, f"date non ISO-8601 ignorée ({text!r})")
    return tuple(out)
