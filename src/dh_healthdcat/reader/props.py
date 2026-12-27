"""Lecture des structured properties (SP) d'une entité, selon leur définition canonique.

`SpReader` rend la valeur finale d'une SP : valeur brute, coercition, vocabulaire,
contrôle d'IRI ou d'email. La méthode appelée dit la nature de la valeur attendue ;
`sp_definitions.yml` dit le type, la cardinalité, les entités, le vocabulaire et la
propriété RDF que citent les avertissements. Une lecture qui contredit la définition
est un bug de l'exporteur (`SpContractError`).

La coercition est tolérante : `PrimitivePropertyValue` (le type PDL sur le fil) n'est
qu'une union `string | double`, une SP `number` ou `date` peut donc arriver en chaîne
(cas avéré sur `numberOfRecords`, stockée `"1000000000"`). Un écart donne un
avertissement, pas un échec (P0-3).

Une SP `SINGLE` qui a plusieurs valeurs différentes est ambiguë : toutes sont ignorées,
avec un seul avertissement (ADR-0008). En garder une serait choisir à la place du steward.
La même valeur répétée est gardée, avec un avertissement aussi : rien ne passe en silence.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from collections.abc import Sequence
from typing import TypedDict, TypeVar

from dh_healthdcat import sp, sp_definitions
from dh_healthdcat.mapping.vocabularies import Vocabulary, load, resolve_or_warn
from dh_healthdcat.model import IssueReport
from dh_healthdcat.reader import urns
from dh_healthdcat.reader.graph import SemitypedEntity
from dh_healthdcat.reader.values import (
    absolute_iri_or_warn,
    count_or_warn,
    email_or_warn,
    is_absolute_iri,
    text_or_none,
)

_T = TypeVar("_T")
_B = TypeVar("_B", int, dt.date)  # borne
_TEXT = ("string", "rich_text")
# Forme exigée avant `fromisoformat`, trop tolérant : il accepte un caractère parasite
# devant le fuseau, et prend une semaine sans jour (`2026-W52`) pour son lundi.
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})?)?", re.ASCII)


class _Cited(TypedDict):
    rdf_property: str
    datahub_field: str


class SpContractError(Exception):
    """Le code lit une SP autrement que sa définition ne le permet.

    Pas une `ValueError` : `prepare()` la prendrait pour un jeu illisible."""


class SpReader:
    """Les SP d'une entité, par nom local. `report` désigne cette entité."""

    def __init__(self, entity: SemitypedEntity, report: IssueReport) -> None:
        self.report = report
        self._entity = entity
        self._entity_type = urns.entity_type_of(report.dataset_urn)
        self._values: dict[str, list[str | float]] = {}
        self._texts: dict[str, tuple[str, ...]] = {}

    # --- Texte saisi, y compris pour une SP à vocabulaire ----------------------

    def text(self, name: str) -> str | None:
        self._definition(name, _TEXT, "SINGLE")
        return _first(self._entered_texts(name))

    def texts(self, name: str) -> tuple[str, ...]:
        self._definition(name, _TEXT, "MULTIPLE")
        return self._entered_texts(name)

    # --- Code traduit par le vocabulaire de la définition ----------------------

    def uri(self, name: str) -> str | None:
        """URI du code saisi ; un code inconnu est ignoré avec un avertissement."""

        return self.resolve(name, self.text(name))

    def uris(self, name: str) -> tuple[str, ...]:
        """URI des codes saisis, sans doublon."""

        self._vocabulary(name)  # erreur de contrat même sans aucune valeur
        resolved = (self.resolve(name, code) for code in self.texts(name))
        return tuple(dict.fromkeys(uri for uri in resolved if uri is not None))

    # --- Valeurs libres contrôlées ---------------------------------------------

    def iri(self, name: str) -> str | None:
        return self.check_iri(name, self.text(name))

    def email(self, name: str) -> str | None:
        return email_or_warn(self.text(name), self.report, **self._cited(name))

    # --- Nombres et dates ------------------------------------------------------

    def integer(self, name: str) -> int | None:
        self._definition(name, ("number",), "SINGLE")
        value = _first(self._entered(name))
        number = count_or_warn(value, self.report, **self._cited(name))
        if number is not None and isinstance(value, str):
            self.warn(name, f"attendu nombre, reçu texte ({value!r}) — converti")
        return number

    def date(self, name: str) -> dt.date | None:
        self._definition(name, ("date",), "SINGLE")
        value = _first(self._entered(name))
        if value is None:
            return None
        day = _parse_date(str(value))
        if day is None:
            self.warn(
                name,
                "date AAAA-MM-JJ ou horodatage ISO 8601 complet attendu, "
                f"valeur ignorée ({str(value)!r})",
            )
        return day

    # --- Couples de bornes -----------------------------------------------------

    def integers_between(self, start: str, end: str) -> tuple[int | None, int | None]:
        return self._ordered(start, self.integer(start), end, self.integer(end))

    def dates_between(self, start: str, end: str) -> tuple[dt.date | None, dt.date | None]:
        return self._ordered(start, self.date(start), end, self.date(end))

    # --- Pour les SP qui ont leur propre règle : valeur choisie par l'appelant ---

    def resolve(self, name: str, code: str | None) -> str | None:
        """URI de `code` dans le vocabulaire de la SP, ou `code` lui-même si c'est une URI
        que ce vocabulaire laisse libre ; sinon None et un avertissement."""

        vocabulary = self._vocabulary(name)
        if vocabulary.accepts_any_uri and code is not None:
            # Saisie libre dans DataHub : les espaces autour ne comptent pas.
            code = code.strip()
            if is_absolute_iri(code):
                return code
        return resolve_or_warn(vocabulary, code, self.report, **self._cited(name))

    def check_iri(
        self, name: str, value: str | None, expected: str = "IRI absolue attendue"
    ) -> str | None:
        """`value` si c'est une IRI absolue, sinon None et un avertissement."""

        self._definition(name, _TEXT)
        return absolute_iri_or_warn(value, self.report, expected=expected, **self._cited(name))

    def warn(self, name: str, message: str) -> None:
        self.report.warn(**self._cited(name), message=message)

    # --- Interne ---------------------------------------------------------------

    def _definition(
        self, name: str, types: tuple[str, ...] | None = None, cardinality: str | None = None
    ) -> sp_definitions.Definition:
        """Définition de la SP, si elle permet cette lecture."""

        definition = sp_definitions.by_name().get(name)
        if definition is None:
            raise SpContractError(f"{name} : aucune définition dans sp_definitions.yml")
        if types is not None and definition.type not in types:
            raise SpContractError(f"{name} est de type {definition.type}, pas {' ou '.join(types)}")
        if cardinality is not None and definition.cardinality != cardinality:
            raise SpContractError(f"{name} est {definition.cardinality}, pas {cardinality}")
        if self._entity_type not in definition.entity_types:
            raise SpContractError(f"{name} n'est pas déclarée pour l'entité {self._entity_type}")
        return definition

    def _vocabulary(self, name: str) -> Vocabulary:
        vocabulary = self._definition(name, _TEXT).vocabulary
        if vocabulary is None:
            raise SpContractError(f"{name} n'a pas de vocabulaire dans sp_definitions.yml")
        return load(vocabulary)

    def _cited(self, name: str) -> _Cited:
        """Ce qu'un avertissement sur cette SP désigne."""

        return {
            "rdf_property": self._definition(name).rdf_property,
            "datahub_field": sp.qualified(name),
        }

    def _ordered(
        self, start: str, low: _B | None, end: str, high: _B | None
    ) -> tuple[_B | None, _B | None]:
        """Les deux bornes, ou aucune et un avertissement si elles sont inversées : rien ne
        dit laquelle est fausse (ADR-0008)."""

        if low is None or high is None or low <= high:
            return low, high
        first, last = self._cited(start), self._cited(end)
        self.report.warn(
            f"{first['rdf_property']} et {last['rdf_property']}",
            f"{first['datahub_field']} et {last['datahub_field']}",
            f"bornes inversées, toutes deux ignorées ({low} > {high})",
        )
        return None, None

    def _entered(self, name: str) -> list[str | float]:
        """Valeurs à lire, une au plus pour une SP `SINGLE`. Réduites une seule fois : lire le
        code puis l'URI n'avertit pas deux fois d'une ambiguïté."""

        if name not in self._values:
            definition = self._definition(name)
            values = self._raw(name)
            if definition.cardinality == "SINGLE":
                values = self._reduce_to_one(name, values, definition.type)
            self._values[name] = values
        return self._values[name]

    def _reduce_to_one(self, name: str, values: list[str | float], type_: str) -> list[str | float]:
        """La valeur saisie, même répétée, ou aucune si elles diffèrent. Plusieurs valeurs
        donnent toujours un avertissement. Le résultat ne dépend pas de l'ordre reçu."""

        if len(values) <= 1:
            return values
        cited = ", ".join(sorted(repr(value) for value in values))
        compared = list(dict.fromkeys(_comparable(value, type_) for value in values))
        if len(compared) == 1:
            self.warn(name, f"une seule valeur attendue, valeur répétée ({cited})")
            # Saisies identiques : lue comme si elle n'y était qu'une fois.
            return values[:1] if len(set(values)) == 1 else compared
        self.warn(name, f"une seule valeur attendue, valeurs différentes toutes ignorées ({cited})")
        return []

    def _raw(self, name: str) -> list[str | float]:
        """Valeurs saisies, sans les textes vides : ils comptent comme absents (#279)."""

        aspect = self._entity.get("structuredProperties")
        if aspect is None:
            return []
        urn = urns.structured_property_urn(sp.qualified(name))
        return [
            v
            for a in aspect.properties
            if a.propertyUrn == urn
            for v in a.values
            if not isinstance(v, str) or text_or_none(v) is not None
        ]

    def _entered_texts(self, name: str) -> tuple[str, ...]:
        """Converties une seule fois : lire le code puis l'URI n'avertit pas deux fois."""

        if name not in self._texts:
            values = self._entered(name)
            for v in values:
                if not isinstance(v, str):
                    self.warn(name, f"attendu texte, reçu nombre ({v!r}) — converti tel quel")
            self._texts[name] = tuple(str(v) for v in values)
        return self._texts[name]


def _parse_date(text: str) -> dt.date | None:
    """Jour tel que saisi d'une date ou d'un horodatage complet, sans conversion de fuseau.
    Le texte est contrôlé en entier ; None s'il n'a pas une de ces formes."""

    text = text.strip()
    if not _DATE.fullmatch(text):
        return None
    try:
        dt.datetime.fromisoformat(text)  # valeurs possibles, heure et fuseau compris
        return dt.date.fromisoformat(text[:10])
    except ValueError:
        return None


def _comparable(value: str | float, type_: str) -> str | float:
    """Forme sous laquelle deux saisies sont la même valeur : sans les espaces autour et,
    pour un nombre ou une date, après conversion. Une valeur invalide reste un texte."""

    text = str(value).strip()
    if type_ == "number":
        try:
            number = float(value)
        except ValueError:
            return text
        return text if math.isnan(number) else number
    if type_ == "date":
        day = _parse_date(text)
        return text if day is None else day.isoformat()
    return text


def _first(values: Sequence[_T]) -> _T | None:
    return values[0] if values else None
