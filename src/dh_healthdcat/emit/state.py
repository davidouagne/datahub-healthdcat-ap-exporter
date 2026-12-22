"""État de poussée : correspondance URN DataHub -> id HDH, pour l'idempotence
des poussées (G3/P0-8), cloisonnée par instance de catalogue —
docs/specs/feature-catalogue-instance-config.md, REQ-008/009. L'alternative
"écrite dans DataHub via structured property" (P1-4, --write-back) n'est pas
ce module — voir cli.py.

`PushState` possède son chemin et sa politique de persistance : `record()`
écrit sur disque immédiatement, en écriture atomique (fichier temporaire puis
`os.replace`), plutôt que de laisser l'appelant décider quand sauvegarder.
Une poussée interrompue en cours de lot ne perd donc que le jeu en cours, pas
les ids déjà attribués (spec-feature-export-pipeline.md, stories 8/12/18).

Le document en mémoire (et sur disque) porte tous les compartiments
(`{"version": 2, "instances": {url normalisée: {urn: id}}}`), pas seulement
celui de l'instance courante : `record()` ne réécrit que son propre
compartiment, jamais celui d'une autre instance qui partagerait le même
fichier (REQ-102 — relecture-fusion concurrente — reste hors périmètre : ce
n'est sûr qu'en l'absence d'écriture concurrente entre `open()` et
`record()`).

Tout échec est une `PushStateError` (#280) : un fichier inutilisable est refusé
à l'ouverture, sans être modifié, plutôt que pris pour un état vide, qui ferait
recréer tous les jeux."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_STATE_PATH = Path(".dh-healthdcat-state.json")
_FORMAT_VERSION = 2


class PushStateError(Exception):
    """Fichier d'état inutilisable à l'ouverture, ou impossible à écrire (#280)."""


def _is_ids(value: object) -> bool:
    """`value` est une correspondance `{urn: id}`."""

    return isinstance(value, dict) and all(isinstance(v, str) for v in value.values())


def _format_problem(raw: object) -> str | None:
    """Pourquoi ce document n'est pas un état de poussée, ou None."""

    if not isinstance(raw, dict):
        return "un objet JSON est attendu"
    if "version" not in raw:  # format historique (REQ-009)
        return None if _is_ids(raw) else "structure inattendue"
    if raw["version"] != _FORMAT_VERSION:
        return f"version {raw['version']!r} inconnue ({_FORMAT_VERSION} attendue)"
    instances = raw.get("instances")
    if not isinstance(instances, dict) or not all(_is_ids(ids) for ids in instances.values()):
        return "structure inattendue"
    return None


@dataclass(slots=True)
class PushState:
    path: Path
    instance: str
    _document: dict[str, Any] = field(
        default_factory=lambda: {"version": _FORMAT_VERSION, "instances": {}}
    )

    @classmethod
    def open(
        cls,
        path: Path = DEFAULT_STATE_PATH,
        *,
        instance: str,
        on_warning: Callable[[str], None] | None = None,
    ) -> PushState:
        """`instance` doit être l'URL normalisée par
        `dh_healthdcat.config.normalize_url` — c'est elle qui cloisonne les
        ids d'une instance à l'autre. `PushStateError` si le fichier existe mais
        n'est pas utilisable."""

        try:  # utf-8-sig : accepte la marque BOM d'un fichier corrigé à la main
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return cls(path=path, instance=instance)
        except (OSError, ValueError) as exc:  # ValueError : JSON ou UTF-8 invalide
            raise PushStateError(f"état de poussée {path} illisible ({exc})") from exc
        if (problem := _format_problem(raw)) is not None:
            raise PushStateError(f"état de poussée {path} inutilisable : {problem}")

        if "version" in raw:
            return cls(path=path, instance=instance, _document=raw)

        # Format historique plat {urn: id} (REQ-009) : repris en mémoire sous
        # l'instance courante, sans aucune écriture ici — le fichier reste
        # octet pour octet identique tant que record() n'a pas eu lieu, donc
        # un --dry-run ne le modifie pas.
        if on_warning is not None and raw:
            on_warning(
                f"État de poussée au format historique repris sous l'instance "
                f"{instance!r} ({len(raw)} id(s))."
            )
        document = {"version": _FORMAT_VERSION, "instances": {instance: dict(raw)}}
        return cls(path=path, instance=instance, _document=document)

    def hdh_id_for(self, dataset_urn: str) -> str | None:
        bucket: dict[str, str] = self._document["instances"].get(self.instance, {})
        return bucket.get(dataset_urn)

    def record(self, dataset_urn: str, hdh_id: str) -> None:
        """Enregistre l'id et persiste immédiatement sur disque — uniquement
        le compartiment de l'instance courante ; les autres compartiments déjà
        chargés en mémoire depuis `open()` sont réécrits tels quels.
        `PushStateError` si l'écriture échoue : le fichier garde son contenu."""

        bucket = self._document["instances"].setdefault(self.instance, {})
        bucket[dataset_urn] = hdh_id

        tmp_path = self.path.with_name(self.path.name + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tmp_path.open("w", encoding="utf-8") as fh:
                json.dump(self._document, fh, indent=2, sort_keys=True, ensure_ascii=False)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self.path)
        except (OSError, ValueError) as exc:  # ValueError : id impossible à encoder
            with suppress(OSError):
                tmp_path.unlink(missing_ok=True)
            raise PushStateError(
                f"état de poussée {self.path} impossible à écrire ({exc})"
            ) from exc
