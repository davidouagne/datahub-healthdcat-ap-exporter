"""Hermétisme de la suite vis-à-vis de l'environnement du poste (REQ-011,
docs/specs/feature-catalogue-instance-config.md) : un développeur ayant
exporté `HDH_API_KEY`/`HDH_URL`/`HDH_PROFILE`/`HDH_CONFIG` dans son shell ne
doit obtenir aucun résultat différent de `uv run pytest`."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import pytest
from hypothesis import settings

from dh_healthdcat import assembly
from dh_healthdcat.reader.graph import ReadContext
from tests.fixtures.fake_datahub import build_context
from tests.fixtures.fake_hdh import InMemoryHdhCatalog

# Une même commande tire les mêmes entrées générées, en CI comme sur un poste ; un échec
# affiche de quoi le reproduire. Pas de délai par exemple : il dépendrait de la machine.
settings.register_profile(
    "reproductible", derandomize=True, database=None, deadline=None, print_blob=True
)
settings.load_profile("reproductible")

_HDH_ENV_VARS = ("HDH_API_KEY", "HDH_URL", "HDH_PROFILE", "HDH_CONFIG")


@pytest.fixture(autouse=True)
def _hermetic_hdh_env(monkeypatch):
    for name in _HDH_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@dataclass
class Adapters:
    """Ce que la CLI obtient de `assembly`, à changer par un test avant de lancer une commande."""

    open_datahub: Callable[[], ReadContext] = build_context
    hdh: InMemoryHdhCatalog = field(default_factory=InMemoryHdhCatalog)
    hdh_opened: list[tuple[str, str]] = field(default_factory=list)  # (URL, clé)

    def open_hdh(self, url: str, api_key: str) -> InMemoryHdhCatalog:
        self.hdh_opened.append((url, api_key))
        return self.hdh


@pytest.fixture
def adapters(monkeypatch) -> Adapters:
    """DataHub et HDH en mémoire, à la place de ceux que construit `assembly`."""

    doubles = Adapters()
    # Lu à l'appel : un test remplace souvent `open_datahub` après cette fixture.
    monkeypatch.setattr(assembly, "open_datahub", lambda: doubles.open_datahub())  # noqa: PLW0108
    monkeypatch.setattr(assembly, "open_hdh", doubles.open_hdh)
    return doubles
