"""Client HTTP pour `/ingest/datasets` du catalogue HDH (Lot 3).

Contrat confirmé par lecture de `api/app/ingest/routes.py` et
`api/app/tests/ingest/test_routes.py` côté
`hdh/catalogue-de-metadonnees/api` :

| Méthode | Chemin | Corps | 200 |
|---|---|---|---|
| POST | /ingest/datasets | text/turtle | {"id": uuid} |
| PUT | /ingest/datasets/origin?originalId={id} | text/turtle | {"id": id} |
| DELETE | /ingest/datasets/{id} | — | {"status": "deleted", "id": id} |
| GET | /turtle/{id} | — | Turtle, dans une chaîne JSON (sans authentification) |

Auth : en-tête `X-API-Key`, rôle Keycloak `data-provider` requis. Erreurs :
400 corps vide, 403 rôle absent ou jeu appartenant à un autre fournisseur,
404 jeu non ingéré via cette API (`assert_owner` échoue si aucun
`source_provider` n'est enregistré).

Modèle repris de `api/app/core/parent_connexion.py::ParentCatalogService`,
le client Python déjà utilisé côté HDH pour le même usage (un catalogue
enfant qui pousse vers un catalogue parent) — même en-têtes, même
enchaînement des trois verbes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Protocol
from urllib.parse import quote

import httpx

_EXCERPT_LENGTH = 200  # d'une réponse illisible, citée dans le message d'erreur

# Échecs survenus avant l'envoi de la requête : le HDH n'a rien pu créer.
_NOTHING_SENT = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.ProxyError,
    httpx.UnsupportedProtocol,
)
# Un proxy peut répondre ainsi alors que le HDH a reçu la requête et la traite.
_PROXY_ERRORS = (
    HTTPStatus.BAD_GATEWAY,
    HTTPStatus.SERVICE_UNAVAILABLE,
    HTTPStatus.GATEWAY_TIMEOUT,
)
_UNCONFIRMED_WARNING = (
    " — le jeu a peut-être été créé : le vérifier dans le Catalogue. D'ici là, il ne sera pas "
    "renvoyé"
)
_DUPLICATE_WARNING = (
    " — le jeu a peut-être été créé : le vérifier dans le Catalogue avant de relancer, "
    "pour ne pas le créer en double"
)


class HdhClientError(Exception):
    """Échec d'un appel au HDH (statut d'erreur, transport, réponse illisible),
    avec assez de contexte pour agir sans relire le code. `unconfirmed` : une création dont
    rien ne dit si elle a réussi, à ne pas refaire (#364)."""

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        self.unconfirmed = False
        super().__init__(status_code, detail)

    def __str__(self) -> str:
        return f"HDH a répondu {self.status_code} : {self.detail}"


class HdhAuthError(HdhClientError):
    """401/403 — clé invalide ou rôle `data-provider` manquant."""


class HdhNotFoundError(HdhClientError):
    """404 — jeu non ingéré via /ingest (PUT/DELETE sur un id inconnu)."""


class HdhTransportError(HdhClientError):
    """Échec de transport (connexion, timeout...) sans réponse HTTP exploitable —
    distinct d'un statut d'erreur renvoyé par le HDH. Un jeu en échec réseau
    ne doit pas faire échouer les jeux suivants du lot (story 13)."""

    def __init__(self, detail: str) -> None:
        super().__init__(status_code=0, detail=detail)

    def __str__(self) -> str:
        return f"échec de la communication avec le HDH : {self.detail}"


class HdhTarget(Protocol):
    """Le seam que `pipeline.push()` traverse : créer ou mettre à jour un
    jeu. Satisfait structurellement par `HdhClient` (production) et par
    `tests/fixtures/fake_hdh.py::InMemoryHdhCatalog` (tests, hors ligne)."""

    def create_dataset(self, turtle: str) -> str: ...

    def update_dataset(self, original_id: str, turtle: str) -> str: ...


@dataclass(frozen=True, slots=True)
class HdhClient:
    base_url: str
    api_key: str
    timeout: float = 60.0

    def _headers(self) -> dict[str, str]:
        return {"X-API-Key": self.api_key, "Content-Type": "text/turtle"}

    @staticmethod
    def _send(request: Callable[[], httpx.Response]) -> httpx.Response:
        """Enveloppe les échecs de transport (connexion, timeout...) sans
        réponse HTTP exploitable — sans quoi ils échappent à `except HdhClientError`
        côté appelant et avortent tout un lot de poussée (story 13)."""

        try:
            return request()
        except httpx.HTTPError as exc:
            raise HdhTransportError(str(exc)) from exc

    def whoami(self) -> dict[str, Any]:
        """Vérifie la clé avant toute boucle d'envoi (P0-9) — endpoint de
        test documenté côté HDH pour une clé fraîchement générée."""

        response = self._send(
            lambda: httpx.get(
                f"{self.base_url}/api-keys/whoami",
                headers={"X-API-Key": self.api_key},
                timeout=self.timeout,
            )
        )
        self._raise_for_status(response)
        return _json_object(response)

    def create_dataset(self, turtle: str) -> str:
        try:
            return self._post_dataset(turtle)
        except HdhClientError as exc:
            if _is_unconfirmed(exc):
                exc.unconfirmed = True
                exc.detail += _UNCONFIRMED_WARNING
            elif httpx.codes.is_server_error(exc.status_code):
                # Ni confirmée, ni bloquée : le HDH crée le jeu avant d'enregistrer son
                # propriétaire, mais répond aussi 500 à des jeux qu'il ne crée pas (#354).
                exc.detail += _DUPLICATE_WARNING
            raise

    def _post_dataset(self, turtle: str) -> str:
        response = self._send(
            lambda: httpx.post(
                f"{self.base_url}/ingest/datasets",
                headers=self._headers(),
                content=turtle.encode("utf-8"),
                timeout=self.timeout,
            )
        )
        self._raise_for_status(response)
        return _dataset_id(response)

    def update_dataset(self, original_id: str, turtle: str) -> str:
        response = self._send(
            lambda: httpx.put(
                f"{self.base_url}/ingest/datasets/origin",
                params={"originalId": original_id},
                headers=self._headers(),
                content=turtle.encode("utf-8"),
                timeout=self.timeout,
            )
        )
        self._raise_for_status(response)
        return _dataset_id(response)

    def delete_dataset(self, dataset_id: str) -> None:
        response = self._send(
            lambda: httpx.delete(
                f"{self.base_url}/ingest/datasets/{dataset_id}",
                headers={"X-API-Key": self.api_key},
                timeout=self.timeout,
            )
        )
        self._raise_for_status(response)

    def read_turtle(self, dataset_id: str) -> str:
        """Le jeu tel que le HDH l'a conservé. Le HDH ne demande pas de clé ici ; elle est
        envoyée si elle est connue, au cas où une instance l'exigerait."""

        response = self._send(
            lambda: httpx.get(
                f"{self.base_url}/turtle/{quote(dataset_id, safe='')}",
                headers={"X-API-Key": self.api_key} if self.api_key else {},
                timeout=self.timeout,
            )
        )
        self._raise_for_status(response)
        try:
            turtle = response.json()
        except ValueError:
            turtle = None
        if not isinstance(turtle, str):
            raise _unreadable(response, "Turtle dans une chaîne JSON attendu")
        return turtle

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.is_success:
            return
        detail = _extract_detail(response)
        if response.status_code in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            raise HdhAuthError(response.status_code, detail)
        if response.status_code == HTTPStatus.NOT_FOUND:
            raise HdhNotFoundError(response.status_code, detail)
        raise HdhClientError(response.status_code, detail)


def _is_unconfirmed(exc: HdhClientError) -> bool:
    """Le HDH n'a pas donné de résultat à la création : réponse 2xx illisible, échec de
    transport après l'envoi, ou erreur d'un proxy."""

    if isinstance(exc, HdhTransportError):
        return not isinstance(exc.__cause__, _NOTHING_SENT)
    return httpx.codes.is_success(exc.status_code) or exc.status_code in _PROXY_ERRORS


def _json_object(response: httpx.Response) -> dict[str, Any]:
    """Corps d'une réponse de succès. Illisible (page HTML d'un proxy, corps vide…), il
    donne une `HdhClientError` : toute autre exception arrêterait l'envoi du lot (#269)."""

    try:
        payload = response.json()
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        raise _unreadable(response, "objet JSON attendu")
    return payload


def _dataset_id(response: httpx.Response) -> str:
    dataset_id = _json_object(response).get("id")
    if not isinstance(dataset_id, str) or not dataset_id.strip():
        raise _unreadable(response, "« id » absent ou invalide")
    return dataset_id


def _unreadable(response: httpx.Response, reason: str) -> HdhClientError:
    excerpt = response.text[:_EXCERPT_LENGTH]
    return HdhClientError(response.status_code, f"réponse illisible, {reason} : {excerpt!r}")


def _extract_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text
    return str(body.get("detail", body)) if isinstance(body, dict) else response.text
