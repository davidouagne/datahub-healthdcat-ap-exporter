"""La règle des IRI que l'exporteur accepte : celles que rdflib sait écrire et relire."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

# Caractères interdits dans une IRIREF (grammaire Turtle), espaces Unicode, et
# demi-codets isolés, qui n'ont pas de forme UTF-8.
_FORBIDDEN_IN_IRI = re.compile(r'[\x00-\x20<>"{}|^`\\\s\ud800-\udfff]')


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
