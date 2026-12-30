"""Où garder un fichier de l'exporteur : disque local, ou S3 (#307, #308, REQ-501 à 505).

Un contenu absent se lit `None`. Un emplacement inaccessible est une `StorageError`, en local
comme sur S3, jamais un contenu absent : l'état de poussée serait pris pour un état vide, et
tous les jeux seraient recréés.

La bibliothèque S3 est l'extra `s3` du paquet, importée seulement pour une URL `s3://`."""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from functools import cache
from pathlib import Path
from typing import Any, Protocol

from dh_healthdcat.config import DEFAULT_STATE_PATH, S3Location

_KEY_VARIABLES = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
_TOKEN_VARIABLE = "AWS_SESSION_TOKEN"


class StorageError(Exception):
    """Emplacement inaccessible. Le message ne nomme pas l'emplacement : c'est à l'appelant."""


class Storage(Protocol):
    """Un fichier, local ou distant. `str()` donne son emplacement, pour les messages.

    Un échec est une `StorageError`."""

    def read(self) -> bytes | None: ...

    def write(self, content: bytes) -> None:
        """Remplace le contenu en une fois : un échec laisse l'ancien."""

    def delete(self) -> None:
        """Supprime le fichier. Déjà absent : ce n'est pas un échec."""

    def beside(self, suffix: str) -> Storage:
        """Autre fichier, dont l'emplacement est celui-ci suivi de `suffix`. Un `/` dans
        `suffix` ouvre un dossier, créé à l'écriture."""


@contextmanager
def _local_errors() -> Iterator[None]:
    try:
        yield
    except (OSError, ValueError) as exc:  # ValueError : chemin impossible, avec un octet nul
        raise StorageError(str(exc)) from exc


class LocalFile:
    def __init__(self, path: Path) -> None:
        self._path = path

    def __str__(self) -> str:
        return str(self._path)

    def read(self) -> bytes | None:
        with _local_errors():
            try:
                return self._path.read_bytes()
            except FileNotFoundError:
                return None

    def write(self, content: bytes) -> None:
        with _local_errors():
            tmp_path = self._path.with_name(self._path.name + ".tmp")
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                with tmp_path.open("wb") as fh:
                    fh.write(content)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp_path, self._path)
            except OSError:
                with suppress(OSError):
                    tmp_path.unlink(missing_ok=True)
                raise

    def delete(self) -> None:
        # NotADirectoryError : un parent est un fichier, donc celui-ci n'existe pas.
        with _local_errors(), suppress(FileNotFoundError, NotADirectoryError):
            self._path.unlink()

    def beside(self, suffix: str) -> LocalFile:
        return LocalFile(self._path.parent / f"{self._path.name}{suffix}")


class _S3Client(Protocol):
    """Ce que l'exporteur utilise du client boto3, qui n'est pas typé."""

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]: ...

    def put_object(self, *, Bucket: str, Key: str, Body: bytes) -> object: ...

    def delete_object(self, *, Bucket: str, Key: str) -> object: ...


class S3Object:
    """Un objet S3. `connect` rend le client ; il n'est appelé qu'au premier accès."""

    def __init__(self, bucket: str, key: str, connect: Callable[[], _S3Client]) -> None:
        self._bucket = bucket
        self._key = key
        self._connect = connect

    def __str__(self) -> str:
        return f"s3://{self._bucket}/{self._key}"

    @property
    def _client(self) -> _S3Client:
        return self._connect()

    def beside(self, suffix: str) -> S3Object:
        return S3Object(self._bucket, f"{self._key}{suffix}", self._connect)

    def read(self) -> bytes | None:
        client = self._client
        from botocore.exceptions import (  # type: ignore[import-untyped]
            BotoCoreError,
            ClientError,
        )

        try:
            answer = client.get_object(Bucket=self._bucket, Key=self._key)
            content: bytes = answer["Body"].read()
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code == "NoSuchKey":
                return None
            hint = (
                ". S3 répond aussi ainsi pour un fichier absent, sans le droit s3:ListBucket"
                if code == "AccessDenied"
                else ""
            )
            raise StorageError(f"{exc}{hint}") from exc
        except BotoCoreError as exc:
            raise StorageError(str(exc)) from exc
        return content

    def write(self, content: bytes) -> None:
        client = self._client
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            client.put_object(Bucket=self._bucket, Key=self._key, Body=content)
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(str(exc)) from exc

    def delete(self) -> None:
        client = self._client
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            client.delete_object(Bucket=self._bucket, Key=self._key)
        except ClientError as exc:
            # AWS accepte de supprimer un objet absent ; d'autres S3 répondent 404, que
            # botocore nomme « 404 » si la réponse est sans corps.
            if exc.response.get("Error", {}).get("Code") not in ("NoSuchKey", "404"):
                raise StorageError(str(exc)) from exc
        except BotoCoreError as exc:
            raise StorageError(str(exc)) from exc


def _s3_client(endpoint_url: str | None, env: Mapping[str, str]) -> _S3Client:
    """`env` porte les identifiants : boto3 les chercherait sinon aussi dans `~/.aws` ou dans
    le rôle de la machine, ce que la spec exclut (REQ-502)."""

    try:
        import boto3  # type: ignore[import-untyped]
        from botocore.config import Config  # type: ignore[import-untyped]
        from botocore.exceptions import BotoCoreError
    except ImportError as exc:
        raise StorageError(
            "bibliothèque S3 absente, à installer avec : pip install 'dh-healthdcat[s3]'"
        ) from exc

    if missing := [name for name in _KEY_VARIABLES if not env.get(name)]:
        raise StorageError(
            f"variable(s) d'environnement {' et '.join(missing)} non définie(s) ; les "
            "identifiants S3 ne sont lus nulle part ailleurs"
        )
    # boto3 reprendrait la valeur dans son message d'erreur.
    for name in (*_KEY_VARIABLES, _TOKEN_VARIABLE):
        if re.search(r"\s", env.get(name, "")):
            raise StorageError(
                f"la variable d'environnement {name} contient une espace ou une fin de ligne"
            )
    # L'adresse vient du profil seulement, pas de AWS_ENDPOINT_URL ni de `~/.aws/config`.
    options: dict[str, Any] = {"ignore_configured_endpoint_urls": True}
    if endpoint_url:
        # Hors AWS : nom du bucket dans le chemin, et pas des sommes de contrôle
        # ajoutées par défaut depuis boto3 1.36, que tous les S3 n'acceptent pas.
        options |= {
            "s3": {"addressing_style": "path"},
            "request_checksum_calculation": "when_required",
            "response_checksum_validation": "when_required",
        }
    try:
        client: _S3Client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION"),
            aws_access_key_id=env["AWS_ACCESS_KEY_ID"],
            aws_secret_access_key=env["AWS_SECRET_ACCESS_KEY"],
            aws_session_token=env.get(_TOKEN_VARIABLE) or None,
            config=Config(**options),
        )
    except (BotoCoreError, ValueError) as exc:  # ValueError : adresse refusée par boto3
        raise StorageError(str(exc)) from exc
    return client


def state_storage(location: Path | S3Location, *, env: Mapping[str, str]) -> Storage:
    """Stockage de l'état de poussée. Aucun accès avant la première lecture."""

    if isinstance(location, S3Location):
        filename = DEFAULT_STATE_PATH.name
        key = f"{location.prefix}/{filename}" if location.prefix else filename
        # Un seul client pour l'état et les Turtle : le créer est lent.
        connect = cache(lambda: _s3_client(location.endpoint_url, env))
        return S3Object(location.bucket, key, connect)
    return LocalFile(location)
