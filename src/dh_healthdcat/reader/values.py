"""Contrôle des valeurs lues dans DataHub, structured properties ou non (#242, #279).

Un texte vide ou fait d'espaces compte comme absent, sans avertissement. Une
valeur invalide est ignorée avec un WARNING ; elle n'est jamais complétée,
encodée ni arrondie, pour ne pas publier ce que personne n'a saisi.

Une valeur invalide ne doit pas non plus arrêter le lot : rdflib, par exemple,
refuse d'écrire un graphe qui contient une IRI avec une espace.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from dh_healthdcat.model import IssueReport

# Caractères interdits dans une IRIREF (grammaire Turtle), espaces Unicode, et
# demi-codets isolés, qui n'ont pas de forme UTF-8.
_FORBIDDEN_IN_IRI = re.compile(r'[\x00-\x20<>"{}|^`\\\s\ud800-\udfff]')
# Une seule adresse, sans nom d'affichage ; le reste est du ressort d'`is_absolute_iri`.
_EMAIL = re.compile(r"(?!/)[^@,;:()\[\]]+@[\w-]+(\.[\w-]+)+")
_MAILTO = "mailto:"
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def text_or_none(value: str | None) -> str | None:
    """`value` telle que saisie, ou None si elle est vide ou faite d'espaces."""

    return value if value and value.strip() else None


def is_filled(value: str | float) -> bool:
    """Valeur de SP réellement saisie : un texte vide compte comme absent (#279)."""

    return not isinstance(value, str) or text_or_none(value) is not None


def is_absolute_iri(value: str) -> bool:
    """Schéma suivi d'une adresse, pas `https://` seul, sans aucun caractère que rdflib
    refuserait d'écrire."""

    if _FORBIDDEN_IN_IRI.search(value):
        return False
    try:
        parts = urlsplit(value)
    except ValueError:  # ex. `http://[x` : crochet d'adresse IPv6 non fermé
        return False
    return bool(parts.scheme and (parts.netloc or parts.path))


def absolute_iri_or_warn(
    value: str | None,
    report: IssueReport,
    *,
    rdf_property: str,
    datahub_field: str,
    expected: str = "IRI absolue attendue",
) -> str | None:
    """`value` sans espaces autour si c'est une IRI absolue ; sinon None et un
    WARNING. Une valeur vide compte comme absente, sans WARNING."""

    candidate = (value or "").strip()
    if not candidate:
        return None
    if is_absolute_iri(candidate):
        return candidate
    report.warn(rdf_property, datahub_field, f"{expected}, valeur ignorée ({value!r})")
    return None


def email_or_warn(
    value: str | None, report: IssueReport, *, rdf_property: str, datahub_field: str
) -> str | None:
    """Adresse nue, sans le `mailto:` parfois saisi par erreur ; None et un
    WARNING si la valeur n'a pas la forme d'une adresse."""

    candidate = (value or "").strip()
    if not candidate:
        return None
    if candidate.lower().startswith(_MAILTO):
        candidate = candidate[len(_MAILTO) :].strip()
    if _EMAIL.fullmatch(candidate) and is_absolute_iri(_MAILTO + candidate):
        return candidate
    report.warn(rdf_property, datahub_field, f"adresse email attendue, valeur ignorée ({value!r})")
    return None


def count_or_warn(
    value: str | float | None, report: IssueReport, *, rdf_property: str, datahub_field: str
) -> int | None:
    """Entier positif ou nul (`xsd:nonNegativeInteger` en Release 8), sinon None et un
    WARNING. Un nombre décimal est ignoré, pas arrondi."""

    if value is None:
        return None
    try:
        number = float(value) if isinstance(value, str) else value
        count = int(number)
    except (ValueError, OverflowError):  # OverflowError : infini (#255)
        report.warn(rdf_property, datahub_field, f"valeur non numérique ignorée ({value!r})")
        return None
    if number < 0 or number != count:
        report.warn(
            rdf_property,
            datahub_field,
            f"entier positif ou nul attendu, valeur ignorée ({value!r})",
        )
        return None
    return count


def datetime_or_warn(
    millis: int | None, report: IssueReport, *, rdf_property: str, datahub_field: str
) -> datetime | None:
    """Horodatage DataHub, en millisecondes ; None s'il est absent ou nul. Hors des
    dates possibles (des microsecondes, par exemple), None et un WARNING.

    Pas de `datetime.fromtimestamp` : ses erreurs dépendent du système (#279)."""

    if not millis:
        return None
    try:
        return _EPOCH + timedelta(milliseconds=millis)
    except OverflowError:
        report.warn(
            rdf_property,
            datahub_field,
            f"horodatage en millisecondes attendu, valeur ignorée ({millis!r})",
        )
        return None
