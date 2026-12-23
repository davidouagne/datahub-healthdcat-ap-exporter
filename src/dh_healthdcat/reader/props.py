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
"""

from __future__ import annotations

import datetime as dt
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
_TEXT = ("string", "rich_text")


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
        return _first(self._integers(name))

    def date(self, name: str) -> dt.date | None:
        self._definition(name, ("date",), "SINGLE")
        return _first(self._dates(name))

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
            values = self._raw(name)
            for v in values:
                if not isinstance(v, str):
                    self.warn(name, f"attendu texte, reçu nombre ({v!r}) — converti tel quel")
            self._texts[name] = tuple(str(v) for v in values)
        return self._texts[name]

    def _integers(self, name: str) -> tuple[int, ...]:
        out: list[int] = []
        for v in self._raw(name):
            number = count_or_warn(v, self.report, **self._cited(name))
            if number is None:
                continue
            out.append(number)
            if isinstance(v, str):
                self.warn(name, f"attendu nombre, reçu texte ({v!r}) — converti")
        return tuple(out)

    def _dates(self, name: str) -> tuple[dt.date, ...]:
        out: list[dt.date] = []
        for v in self._raw(name):
            text = str(v)
            try:
                out.append(dt.date.fromisoformat(text[:10]))
            except ValueError:
                self.warn(name, f"date non ISO-8601 ignorée ({text!r})")
        return tuple(out)


def _first(values: tuple[_T, ...]) -> _T | None:
    return values[0] if values else None
