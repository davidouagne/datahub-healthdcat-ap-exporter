"""Le Catalogue HDH tel que l'exporteur s'en sert, sans rien savoir du client qui le joint :
ce module n'importe pas `httpx`."""

from __future__ import annotations

from typing import Any, Protocol


class HdhCatalogError(Exception):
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


class HdhAuthError(HdhCatalogError):
    """401/403 — clé invalide ou rôle `data-provider` manquant."""


class HdhCatalog(Protocol):
    """Les quatre opérations dont l'exporteur a besoin. `HdhClient` y répond en production,
    `InMemoryHdhCatalog` dans les tests.

    Tout échec du HDH est une `HdhCatalogError`. À l'envoi ou à la relecture, elle ne concerne
    que le jeu en cours ; à la vérification de la clé, elle arrête la commande. `unconfirmed`
    n'est vrai que pour une création dont le résultat est inconnu. Toute autre exception
    arrête la commande."""

    def whoami(self) -> dict[str, Any]:
        """Vérifie la clé, et rend ce que le HDH dit de son titulaire."""
        ...

    def create_dataset(self, turtle: str) -> str:
        """Crée un jeu, et rend l'id que le HDH lui attribue."""
        ...

    def update_dataset(self, original_id: str, turtle: str) -> str:
        """Remplace le jeu `original_id`, et rend son id."""
        ...

    def read_turtle(self, dataset_id: str) -> str:
        """Le jeu tel que le HDH l'a conservé."""
        ...
