"""Double en mémoire du Catalogue HDH (`HdhCatalog`), sans réseau. Il ne vérifie pas ce qu'il
reçoit et n'imite pas les changements du HDH : la relecture rend le Turtle reçu, et la mise à
jour d'un id inconnu est acceptée."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from dh_healthdcat.hdh_catalog import HdhCatalogError

Operation = Literal["whoami", "create_dataset", "update_dataset", "read_turtle"]


@dataclass
class InMemoryHdhCatalog:
    """`created` et `updated` notent chaque envoi accepté, pour affirmer qu'aucune écriture
    n'a lieu pour un jeu invalide ou en `--dry-run`."""

    created: list[str] = field(default_factory=list)  # Turtle
    updated: list[tuple[str, str]] = field(default_factory=list)  # (id, Turtle)
    id_prefix: str = "hdh-"  # suivi du rang de la création
    _kept: dict[str, str] = field(default_factory=dict)  # id → Turtle
    _failures: defaultdict[Operation, list[Exception]] = field(
        default_factory=lambda: defaultdict(list)
    )

    def fail(self, operation: Operation, *errors: Exception) -> None:
        """Les prochains appels d'`operation` lèvent ces erreurs, une par appel."""

        self._failures[operation].extend(errors)

    def _raise_next_failure(self, operation: Operation) -> None:
        if self._failures[operation]:
            raise self._failures[operation].pop(0)

    def whoami(self) -> dict[str, Any]:
        self._raise_next_failure("whoami")
        return {"role": "data-provider"}

    def create_dataset(self, turtle: str) -> str:
        self._raise_next_failure("create_dataset")
        self.created.append(turtle)
        hdh_id = f"{self.id_prefix}{len(self.created)}"
        self._kept[hdh_id] = turtle
        return hdh_id

    def update_dataset(self, original_id: str, turtle: str) -> str:
        self._raise_next_failure("update_dataset")
        self.updated.append((original_id, turtle))
        self._kept[original_id] = turtle
        return original_id

    def read_turtle(self, dataset_id: str) -> str:
        self._raise_next_failure("read_turtle")
        if dataset_id not in self._kept:
            raise HdhCatalogError(404, f"jeu {dataset_id} inconnu")
        return self._kept[dataset_id]


if TYPE_CHECKING:
    from dh_healthdcat.hdh_catalog import HdhCatalog

    _conforms: HdhCatalog = InMemoryHdhCatalog()
