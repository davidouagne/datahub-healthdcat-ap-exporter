"""Registre des envois : ce que l'exporteur sait de ce que chaque instance du HDH a reçu,
l'id de chaque jeu et le dernier Turtle envoyé (#359).

Deux sortes de fichiers, en local ou sur S3 (emit/storage.py) :

- l'état de poussée, `{"version": 2, "instances": {url normalisée: {urn: id}}}`, commun à
  toutes les instances. Le perdre ferait créer les jeux en double ;
- un Turtle par instance et par jeu, dans le dossier `<état de poussée>.turtle/`. Il dit ce que
  le HDH a vraiment reçu : un nouvel export prendrait pour une perte une modification faite
  depuis dans DataHub.

`send()` exécute l'envoi entre ses propres écritures, dans le seul ordre sûr. Une commande
interrompue ne laisse jamais un Turtle périmé. Interrompue pendant une création, elle peut
perdre l'id du jeu, qui serait alors créé en double (#364).

Pas de verrou : un seul `push-hdh` à la fois par état."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dh_healthdcat.emit.storage import LocalFile, Storage, StorageError

_FORMAT_VERSION = 2


class PushRegistryError(Exception):
    """Registre impossible à lire, ou jeu impossible à envoyer sans risque."""


class StateAccessError(PushRegistryError):
    """État de poussée impossible à lire, sans que l'on sache s'il existe ni ce qu'il contient."""


@dataclass(frozen=True, slots=True)
class Sent:
    """Jeu reçu par le HDH. `id_error` et `turtle_error` : pourquoi l'id ou le Turtle n'a pas
    pu être gardé. Un résultat et non une exception, pour ne jamais perdre l'id."""

    hdh_id: str
    id_error: str | None = None
    turtle_error: str | None = None


class PushRegistry:
    """Les envois à une instance. À ouvrir avec `open()`."""

    def __init__(self, storage: Storage, *, instance: str, document: dict[str, Any]) -> None:
        self._storage = storage
        self._instance = instance
        self._document = document

    @classmethod
    def open(cls, location: Path | Storage, *, instance: str) -> PushRegistry:
        """`instance` doit être l'URL normalisée par `config.normalize_url` : elle sépare les
        ids et les Turtle d'une instance à l'autre. `StateAccessError` si l'état ne peut pas
        être lu, `PushRegistryError` si son contenu n'est pas un état de poussée. Il n'est
        jamais pris pour un état vide, qui ferait recréer tous les jeux."""

        storage = LocalFile(location) if isinstance(location, Path) else location
        try:
            content = storage.read()
        except StorageError as exc:
            raise StateAccessError(f"état de poussée {storage} inaccessible ({exc})") from exc
        if content is None:
            empty = {"version": _FORMAT_VERSION, "instances": {}}
            return cls(storage, instance=instance, document=empty)
        try:  # utf-8-sig : accepte la marque BOM d'un fichier corrigé à la main
            document = json.loads(content.decode("utf-8-sig"))
        except ValueError as exc:  # JSON ou UTF-8 invalide
            raise PushRegistryError(f"état de poussée {storage} illisible ({exc})") from exc
        if (problem := _format_problem(document)) is not None:
            raise PushRegistryError(f"état de poussée {storage} inutilisable : {problem}")
        return cls(storage, instance=instance, document=document)

    @property
    def location(self) -> str:
        """Emplacement de l'état de poussée, pour les messages."""

        return str(self._storage)

    def hdh_id_for(self, dataset_urn: str) -> str | None:
        return self.known_ids().get(dataset_urn)

    def known_ids(self) -> dict[str, str]:
        """`{urn: id HDH}` de l'instance, trié par URN."""

        return dict(sorted(self._document["instances"].get(self._instance, {}).items()))

    def sent_turtle(self, dataset_urn: str) -> str | None:
        """Le dernier Turtle envoyé, à l'octet près, ou None s'il n'a pas été gardé.
        `PushRegistryError` s'il est illisible."""

        storage = self._turtle_storage(dataset_urn)
        try:
            content = storage.read()
            return None if content is None else content.decode("utf-8")
        except (StorageError, UnicodeDecodeError) as exc:
            raise PushRegistryError(f"Turtle envoyé {storage} illisible ({exc})") from exc

    def send(self, dataset_urn: str, turtle: str, deliver: Callable[[str | None], str]) -> Sent:
        """Envoie `turtle` avec `deliver`, qui reçoit l'id connu du jeu (None : à créer) et rend
        celui du HDH.

        `PushRegistryError` si l'ancien Turtle ne peut pas être supprimé : rien n'est envoyé,
        car il pourrait rester, périmé, à côté du jeu mis à jour. Une exception de `deliver`
        traverse telle quelle. Ensuite, tout échec est dans le résultat."""

        content = turtle.encode("utf-8")
        turtle_storage = self._turtle_storage(dataset_urn)
        try:
            turtle_storage.delete()
        except StorageError as exc:
            raise PushRegistryError(
                f"jeu non envoyé, ancien Turtle {turtle_storage} impossible à supprimer ({exc})"
            ) from exc

        hdh_id = deliver(self.hdh_id_for(dataset_urn))

        id_error = turtle_error = None
        try:  # l'id d'abord : sans lui, le jeu serait créé en double
            self._record(dataset_urn, hdh_id)
        except (StorageError, UnicodeEncodeError) as exc:
            id_error = f"état de poussée {self._storage} impossible à écrire ({exc})"
        try:
            turtle_storage.write(content)
        except StorageError as exc:
            turtle_error = f"{turtle_storage} impossible à écrire ({exc})"
        return Sent(hdh_id, id_error=id_error, turtle_error=turtle_error)

    def _record(self, dataset_urn: str, hdh_id: str) -> None:
        """Écrit l'état aussitôt. Les ids des autres instances sont réécrits tels quels."""

        self._document["instances"].setdefault(self._instance, {})[dataset_urn] = hdh_id
        text = json.dumps(self._document, indent=2, sort_keys=True, ensure_ascii=False)
        self._storage.write(text.encode("utf-8"))

    def _turtle_storage(self, dataset_urn: str) -> Storage:
        name = f".turtle/{_file_name(self._instance)}/{_file_name(dataset_urn)}.ttl"
        return self._storage.beside(name)


def _format_problem(raw: object) -> str | None:
    """Pourquoi ce document n'est pas un état de poussée, ou None."""

    if not isinstance(raw, dict):
        return "un objet JSON est attendu"
    if "version" not in raw:
        return f"numéro de version absent ({_FORMAT_VERSION} attendue)"
    if raw["version"] != _FORMAT_VERSION:
        return f"version {raw['version']!r} inconnue ({_FORMAT_VERSION} attendue)"
    instances = raw.get("instances")
    if not isinstance(instances, dict) or not all(_is_ids(ids) for ids in instances.values()):
        return "structure inattendue"
    return None


def _is_ids(value: object) -> bool:
    """`value` est une correspondance `{urn: id}`."""

    return isinstance(value, dict) and all(isinstance(v, str) for v in value.values())


def _file_name(text: str) -> str:
    """Nom de fichier court et propre à `text`. L'empreinte distingue deux textes que
    la coupure, les caractères remplacés ou la casse (Windows, macOS) confondraient. Court,
    car Windows limite par défaut le chemin entier à 260 caractères."""

    readable = re.sub(r"[^A-Za-z0-9.]+", "-", text)[-24:].strip("-.")
    return f"{readable}-{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}"
