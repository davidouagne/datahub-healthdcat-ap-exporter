"""Écriture d'un export sur le disque (#271) : formats, noms de fichiers, un fichier ou
un par jeu, échecs du disque. La CLI affiche les `FileReport` et choisit le code de sortie."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from rdflib import Graph

from dh_healthdcat.mapping.namespaces import bind_prefixes
from dh_healthdcat.model import HealthDataset


class ExportFormat(StrEnum):
    """Valeurs de `--format`."""

    TURTLE = "turtle"
    JSON_LD = "json-ld"
    N_TRIPLES = "n-triples"

    @property
    def rdflib_name(self) -> str:
        return "nt" if self is ExportFormat.N_TRIPLES else self.value

    @property
    def extension(self) -> str:
        return _EXTENSIONS[self]


_EXTENSIONS = {
    ExportFormat.TURTLE: ".ttl",
    ExportFormat.JSON_LD: ".jsonld",
    ExportFormat.N_TRIPLES: ".nt",
}


@dataclass(frozen=True, slots=True)
class FileReport:
    """Un fichier écrit, ou qui n'a pas pu l'être (`error`)."""

    path: Path
    titles: tuple[str, ...]  # des jeux qu'il contient
    triples: int
    error: str | None = None


def write_export(
    datasets: Iterable[tuple[HealthDataset, Graph]],
    output: Path,
    *,
    fmt: ExportFormat,
    split: bool,
) -> Iterator[FileReport]:
    """Écrit les jeux dans le fichier `output` ou, avec `split`, chacun dans son fichier
    du dossier `output`. Sans aucun jeu, rien n'est écrit.

    Avec `split`, chaque fichier est écrit avant de demander le jeu suivant : un export
    interrompu garde les précédents. Un échec n'empêche pas d'écrire les suivants."""

    if split:
        return _write_each(datasets, output, fmt)
    return _write_together(datasets, output, fmt)


def _write_together(
    datasets: Iterable[tuple[HealthDataset, Graph]], output: Path, fmt: ExportFormat
) -> Iterator[FileReport]:
    merged = Graph()
    titles: list[str] = []
    for dataset, graph in datasets:
        merged += graph
        titles.append(dataset.title)
    if titles:
        bind_prefixes(merged)
        yield _write(merged, output, fmt, tuple(titles))


def _write_each(
    datasets: Iterable[tuple[HealthDataset, Graph]], folder: Path, fmt: ExportFormat
) -> Iterator[FileReport]:
    # Nom de fichier sans la casse, que Windows et macOS ignorent → jeu qui y est écrit.
    owners: dict[str, HealthDataset] = {}
    for dataset, graph in datasets:
        path = folder / f"{_file_stem(dataset.dataset_id)}{fmt.extension}"
        key = path.name.casefold()
        owner = owners.get(key, dataset)
        if owner.source_urn != dataset.source_urn:
            error = (
                f'{path.name} est déjà le fichier de "{owner.title}" dans cet export, '
                "à la casse près"
            )
            yield FileReport(path, (dataset.title,), len(graph), error)
            continue
        report = _write(graph, path, fmt, (dataset.title,))
        if report.error is None:
            owners[key] = dataset
        yield report


def _serialize(graph: Graph, fmt: ExportFormat) -> bytes:
    """Mêmes triplets, mêmes octets (#306) : rdflib trie le Turtle, mais écrit les autres
    formats dans un ordre qui change d'un processus Python à l'autre."""

    content = graph.serialize(format=fmt.rdflib_name, encoding="utf-8")
    if fmt is ExportFormat.N_TRIPLES:
        lines = sorted(line for line in content.split(b"\n") if line)
        return b"".join(line + b"\n" for line in lines)
    if fmt is ExportFormat.JSON_LD:
        document = _sort_json_ld(json.loads(content))
        return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return content


def _sort_json_ld(value: Any) -> Any:  # noqa: ANN401
    """Trie les tableaux, sans ordre en JSON-LD, sauf ceux de `@list`."""

    if isinstance(value, dict):
        return {
            key: [_sort_json_ld(item) for item in child] if key == "@list" else _sort_json_ld(child)
            for key, child in value.items()
        }
    if isinstance(value, list):
        return sorted(
            (_sort_json_ld(item) for item in value),
            key=lambda item: json.dumps(item, sort_keys=True),
        )
    return value


def _write(graph: Graph, path: Path, fmt: ExportFormat, titles: tuple[str, ...]) -> FileReport:
    content = _serialize(graph, fmt)
    error = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    except OSError as exc:  # nom trop long, droits, disque plein…
        # Pour un dossier, Windows ne dit que « Permission denied ». Pas `path.is_dir()` : il
        # lève à son tour une OSError si le nom est trop long.
        error = f"{path} est un dossier, pas un fichier" if os.path.isdir(path) else str(exc)
    return FileReport(path, titles, len(graph), error)


def _file_stem(dataset_id: str) -> str:
    """`dataset_id` utilisable comme nom de fichier, sans sortir du dossier
    demandé : les caractères réservés (Windows compris) sont encodés en `%XX`."""

    return re.sub(r'[<>:"/\\|?*%]', lambda m: f"%{ord(m.group()):02X}", dataset_id)
