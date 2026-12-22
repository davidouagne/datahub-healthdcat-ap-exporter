"""Contrôle des adresses et des emails saisis à la main dans DataHub (#242).

rdflib refuse d'écrire un graphe qui contient une IRI invalide : sans ce
contrôle, une espace dans une adresse d'un seul DataProduct ferait échouer
l'export de tous les autres. Une valeur invalide est ignorée avec un WARNING ;
elle n'est jamais complétée ni encodée, pour ne pas publier une adresse que
personne n'a saisie.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from dh_healthdcat.model import Severity, ValidationIssue

# Caractères interdits dans une IRIREF (grammaire Turtle), espaces Unicode, et
# demi-codets isolés, qui n'ont pas de forme UTF-8.
_FORBIDDEN_IN_IRI = re.compile(r'[\x00-\x20<>"{}|^`\\\s\ud800-\udfff]')
# Une seule adresse, sans nom d'affichage ; le reste est du ressort d'`is_absolute_iri`.
_EMAIL = re.compile(r"(?!/)[^@,;:()\[\]]+@[\w-]+(\.[\w-]+)+")
_MAILTO = "mailto:"


def is_absolute_iri(value: str) -> bool:
    """Schéma présent, et aucun caractère que rdflib refuserait d'écrire."""

    if _FORBIDDEN_IN_IRI.search(value):
        return False
    try:
        return bool(urlsplit(value).scheme)
    except ValueError:  # ex. `http://[x` : crochet d'adresse IPv6 non fermé
        return False


def absolute_iri_or_warn(
    value: str | None,
    *,
    rdf_property: str,
    datahub_field: str,
    dataset_name: str,
    dataset_urn: str,
    issues: list[ValidationIssue],
    expected: str = "IRI absolue attendue",
) -> str | None:
    """`value` sans espaces autour si c'est une IRI absolue ; sinon None et un
    WARNING. Une valeur vide compte comme absente, sans WARNING."""

    candidate = (value or "").strip()
    if not candidate:
        return None
    if is_absolute_iri(candidate):
        return candidate
    issues.append(_ignored(expected, value, rdf_property, datahub_field, dataset_name, dataset_urn))
    return None


def email_or_warn(
    value: str | None,
    *,
    rdf_property: str,
    datahub_field: str,
    dataset_name: str,
    dataset_urn: str,
    issues: list[ValidationIssue],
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
    issues.append(
        _ignored(
            "adresse email attendue", value, rdf_property, datahub_field, dataset_name, dataset_urn
        )
    )
    return None


def _ignored(
    expected: str,
    value: str | None,
    rdf_property: str,
    datahub_field: str,
    dataset_name: str,
    dataset_urn: str,
) -> ValidationIssue:
    return ValidationIssue(
        severity=Severity.WARNING,
        dataset_name=dataset_name,
        dataset_urn=dataset_urn,
        rdf_property=rdf_property,
        datahub_field=datahub_field,
        message=f"{expected}, valeur ignorée ({value!r})",
    )
