"""Exports complets validés par le validateur officiel (tests/fixtures/full_dataset.py)."""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from typing import Any

import pytest
from rdflib import Graph
from rdflib.compare import isomorphic

from tests.fixtures.full_dataset import ACCESS_RIGHTS, export, export_path, full_dataset

# Champs vides à dessein : jamais émis, ou propres à un autre rôle.
NOT_EXPORTED = {
    "HealthDataset.issues",
    "Distribution.data_products",
    "publisher.country",
    "creator.country",
    "creator.publisher_type",
    "creator.publisher_note",
    "hdab.country",
    "hdab.publisher_type",
    "hdab.publisher_note",
}


def _collect(value: Any, label: str, seen: dict[str, bool]) -> None:
    """Note dans `seen` chaque champ rencontré, et s'il est renseigné au moins une fois."""

    for field in fields(value):
        item = getattr(value, field.name)
        key = f"{label}.{field.name}"
        seen[key] = seen.get(key, False) or not (item is None or item in ((), [], ""))
        for child in item if isinstance(item, tuple) else (item,):
            if is_dataclass(child):
                is_agent = type(child).__name__ == "Agent"
                _collect(child, field.name if is_agent else type(child).__name__, seen)


def test_every_property_of_the_pivot_model_is_filled():
    """Un champ ajouté au modèle doit l'être ici, sinon le validateur officiel ne le voit pas."""

    seen: dict[str, bool] = {}
    _collect(full_dataset("PUBLIC"), "HealthDataset", seen)

    assert "Column.description" in seen
    assert {key for key, filled in seen.items() if not filled} == NOT_EXPORTED


@pytest.mark.parametrize("access_right", ACCESS_RIGHTS)
def test_committed_export_is_up_to_date(access_right):
    committed = Graph().parse(export_path(access_right), format="turtle")

    assert isomorphic(committed, export(access_right)), (
        "à régénérer : uv run python -m tests.fixtures.full_dataset"
    )
