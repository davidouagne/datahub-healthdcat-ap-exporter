"""Échecs du Catalogue HDH, sans rien savoir du client qui le joint."""

from __future__ import annotations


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
