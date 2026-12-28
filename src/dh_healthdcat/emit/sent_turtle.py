"""Turtle de chaque jeu envoyé, gardé à côté de l'état de poussée (#308, REQ-505).

Il dit ce que le HDH a vraiment reçu. Un nouvel export ne le dirait pas : une modification
faite depuis dans DataHub y passerait pour une perte.

Un fichier par instance et par jeu, dans le dossier `<fichier d'état>.turtle/`."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from dh_healthdcat.emit.storage import Storage, StorageError


class SentTurtleError(Exception):
    """Turtle conservé impossible à lire, à écrire ou à supprimer."""


@dataclass(frozen=True, slots=True)
class SentTurtles:
    """Les Turtle envoyés à une instance. `state` est le stockage de l'état de poussée."""

    state: Storage
    instance: str

    def keep(self, dataset_urn: str, turtle: str) -> None:
        """Garde `turtle`, à l'octet près. `SentTurtleError` si l'écriture échoue."""

        storage = self._storage(dataset_urn)
        try:
            storage.write(turtle.encode("utf-8"))
        except (OSError, StorageError) as exc:
            raise SentTurtleError(f"{storage} impossible à écrire ({exc})") from exc

    def read(self, dataset_urn: str) -> str | None:
        """Le Turtle gardé, ou None s'il n'y en a pas. `SentTurtleError` s'il est illisible."""

        storage = self._storage(dataset_urn)
        try:
            content = storage.read()
            return None if content is None else content.decode("utf-8")
        except (OSError, StorageError, UnicodeDecodeError) as exc:
            raise SentTurtleError(f"Turtle envoyé {storage} illisible ({exc})") from exc

    def discard(self, dataset_urn: str) -> None:
        """Supprime le Turtle gardé, s'il y en a un. À faire avant un envoi : raté, il
        laisserait sinon une version périmée. `SentTurtleError` en cas d'échec."""

        storage = self._storage(dataset_urn)
        try:
            storage.delete()
        except (OSError, StorageError) as exc:
            raise SentTurtleError(f"{storage} impossible à supprimer ({exc})") from exc

    def _storage(self, dataset_urn: str) -> Storage:
        return self.state.beside(f".turtle/{_name(self.instance)}/{_name(dataset_urn)}.ttl")


def _name(text: str) -> str:
    """Nom de fichier court et propre à `text`. L'empreinte distingue deux textes que
    la coupure, les caractères remplacés ou la casse (Windows, macOS) confondraient. Court,
    car Windows limite par défaut le chemin entier à 260 caractères."""

    readable = re.sub(r"[^A-Za-z0-9.]+", "-", text)[-24:].strip("-.")
    return f"{readable}-{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}"
