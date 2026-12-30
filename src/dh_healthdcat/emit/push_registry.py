"""Registre des envois : ce que l'exporteur sait de ce que chaque instance du HDH a reçu,
l'id de chaque jeu et le dernier Turtle envoyé (#359).

Deux sortes de fichiers, en local ou sur S3 (emit/storage.py) :

- l'état de poussée, `{"version": 2, "instances": {url normalisée: {urn: id}}}`, commun à
  toutes les instances. Le perdre ferait créer les jeux en double. S'il y a des créations non
  confirmées, il les garde aussi : `"unconfirmed": {url normalisée: {urn: date de l'essai}}` ;
- un Turtle par instance et par jeu, dans le dossier `<état de poussée>.turtle/`. Il dit ce que
  le HDH a vraiment reçu : un nouvel export prendrait pour une perte une modification faite
  depuis dans DataHub.

`send()` exécute l'envoi entre ses propres écritures, dans le seul ordre sûr. Une commande
interrompue ne laisse jamais un Turtle périmé. Chaque création est notée avant d'être envoyée :
interrompue, elle reste non confirmée, et le jeu n'est pas créé une seconde fois (#364).

Pas de verrou : un seul `push-hdh` à la fois par état."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dh_healthdcat.emit.storage import LocalFile, Storage, StorageError

_FORMAT_VERSION = 2


class PushRegistryError(Exception):
    """Registre impossible à lire, ou jeu impossible à envoyer sans risque."""


class StateAccessError(PushRegistryError):
    """État de poussée impossible à lire, sans que l'on sache s'il existe ni ce qu'il contient."""


class StateWriteError(PushRegistryError):
    """Création impossible à noter dans l'état de poussée : rien n'est envoyé. La création
    suivante échouerait aussi."""


class UnconfirmedCreationError(PushRegistryError):
    """Création déjà envoyée, sans résultat connu : l'envoyer encore ferait un doublon."""


class RetryableCreationError(PushRegistryError):
    """À lever par `deliver` quand une création échouée doit pouvoir être refaite : le HDH l'a
    refusée, ou a répondu par une erreur que l'on choisit de ne pas bloquer (#354)."""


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

    def unconfirmed_since(self, dataset_urn: str) -> str | None:
        """Date de la création non confirmée du jeu, ou None. Un id connu l'emporte : le steward
        a pu l'ajouter sans retirer la note."""

        if self.hdh_id_for(dataset_urn):
            return None
        notes: dict[str, str] = self._document.get("unconfirmed", {}).get(self._instance, {})
        return notes.get(dataset_urn)

    def example_with(self, dataset_urn: str, hdh_id: str) -> str:
        """État de poussée réduit à cet id, pour montrer au steward où l'écrire."""

        instances = {self._instance: {dataset_urn: hdh_id}}
        document = {"version": _FORMAT_VERSION, "instances": instances}
        return json.dumps(document, indent=2, ensure_ascii=False)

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

        Rien n'est envoyé, et une `PushRegistryError` le dit, si le jeu a une création non
        confirmée (`UnconfirmedCreationError`), si l'ancien Turtle ne peut pas être supprimé (il
        pourrait rester, périmé, à côté du jeu mis à jour), ou si la création ne peut pas être
        notée (`StateWriteError`).

        Une exception de `deliver` traverse, et laisse une création non confirmée, sauf une
        `RetryableCreationError`. Ensuite, tout échec est dans le résultat."""

        if (since := self.unconfirmed_since(dataset_urn)) is not None:
            raise UnconfirmedCreationError(f"création du {since} non confirmée")
        content = turtle.encode("utf-8")
        turtle_storage = self._turtle_storage(dataset_urn)
        try:
            turtle_storage.delete()
        except StorageError as exc:
            raise PushRegistryError(
                f"jeu non envoyé, ancien Turtle {turtle_storage} impossible à supprimer ({exc})"
            ) from exc

        known_id = self.hdh_id_for(dataset_urn)
        if not known_id:
            self._note_creation(dataset_urn)
        try:
            hdh_id = deliver(known_id)
        except RetryableCreationError as exc:
            self._forget_creation(dataset_urn, exc)
            raise

        id_error = turtle_error = None
        try:  # l'id d'abord : sans lui, le jeu reste bloqué ; sans Turtle, il n'est qu'invérifiable
            self._record(dataset_urn, hdh_id)
        except (StorageError, UnicodeEncodeError) as exc:
            id_error = f"état de poussée {self._storage} impossible à écrire ({exc})"
        try:
            turtle_storage.write(content)
        except StorageError as exc:
            turtle_error = f"{turtle_storage} impossible à écrire ({exc})"
        return Sent(hdh_id, id_error=id_error, turtle_error=turtle_error)

    def _note_creation(self, dataset_urn: str) -> None:
        document = copy.deepcopy(self._document)
        now = datetime.now(UTC).isoformat(timespec="seconds")
        document.setdefault("unconfirmed", {}).setdefault(self._instance, {})[dataset_urn] = now
        try:
            self._write(document)
        except (StorageError, UnicodeEncodeError) as exc:
            raise StateWriteError(
                f"jeu non envoyé, état de poussée {self._storage} impossible à écrire ({exc})"
            ) from exc

    def _forget_creation(self, dataset_urn: str, failure: RetryableCreationError) -> None:
        document = copy.deepcopy(self._document)
        _remove_note(document, self._instance, dataset_urn)
        try:
            self._write(document)
        except StorageError as exc:
            raise RetryableCreationError(
                f"{failure}. De plus, l'état de poussée {self._storage} est impossible à écrire "
                f"({exc}) : le jeu y reste noté comme création non confirmée, et ne sera pas "
                "renvoyé. Retirez cette note après avoir vérifié dans le Catalogue qu'il "
                "n'existe pas"
            ) from failure

    def _record(self, dataset_urn: str, hdh_id: str) -> None:
        document = copy.deepcopy(self._document)
        document["instances"].setdefault(self._instance, {})[dataset_urn] = hdh_id
        _remove_note(document, self._instance, dataset_urn)
        self._write(document)

    def _write(self, document: dict[str, Any]) -> None:
        """Écrit l'état aussitôt, autres instances comprises. Un échec ne change rien en
        mémoire ; sur S3, l'écriture a pu aboutir quand même."""

        text = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False)
        self._storage.write(text.encode("utf-8"))
        self._document = document

    def _turtle_storage(self, dataset_urn: str) -> Storage:
        name = f".turtle/{_file_name(self._instance)}/{_file_name(dataset_urn)}.ttl"
        return self._storage.beside(name)


def _remove_note(document: dict[str, Any], instance: str, dataset_urn: str) -> None:
    """Sans aucune note, l'état n'a pas de section `unconfirmed`."""

    notes = document.get("unconfirmed", {})
    notes.get(instance, {}).pop(dataset_urn, None)
    kept = {url: urns for url, urns in notes.items() if urns}
    document.pop("unconfirmed", None)
    if kept:
        document["unconfirmed"] = kept


def _format_problem(raw: object) -> str | None:
    """Pourquoi ce document n'est pas un état de poussée, ou None."""

    if not isinstance(raw, dict):
        return "un objet JSON est attendu"
    if "version" not in raw:
        return f"numéro de version absent ({_FORMAT_VERSION} attendue)"
    if raw["version"] != _FORMAT_VERSION:
        return f"version {raw['version']!r} inconnue ({_FORMAT_VERSION} attendue)"
    if not _is_by_instance(raw.get("instances")) or not _is_by_instance(raw.get("unconfirmed", {})):
        return "structure inattendue"
    return None


def _is_by_instance(value: object) -> bool:
    """`value` est de la forme `{instance: {urn: texte}}`."""

    return isinstance(value, dict) and all(
        isinstance(texts, dict) and all(isinstance(text, str) for text in texts.values())
        for texts in value.values()
    )


def _file_name(text: str) -> str:
    """Nom de fichier court et propre à `text`. L'empreinte distingue deux textes que
    la coupure, les caractères remplacés ou la casse (Windows, macOS) confondraient. Court,
    car Windows limite par défaut le chemin entier à 260 caractères."""

    readable = re.sub(r"[^A-Za-z0-9.]+", "-", text)[-24:].strip("-.")
    return f"{readable}-{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}"
