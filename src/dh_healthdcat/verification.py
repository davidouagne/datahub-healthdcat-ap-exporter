"""Ce que le HDH a conservé des jeux envoyés (#309, REQ-506) : relit chaque jeu connu de
l'état de poussée et le compare au Turtle envoyé. N'écrit rien et ne lit pas DataHub.

Un outcome par jeu ; `cli.py` les affiche et choisit le code de sortie."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

from rdflib import Graph

from dh_healthdcat.emit.hdh_client import HdhClientError
from dh_healthdcat.emit.hdh_comparison import (
    ComparisonError,
    Difference,
    compare,
    dataset_title,
)
from dh_healthdcat.emit.sent_turtle import SentTurtleError, SentTurtles
from dh_healthdcat.emit.state import PushState


class HdhSource(Protocol):
    """Ce que la vérification lit au HDH. Satisfait par `HdhClient`."""

    def read_turtle(self, dataset_id: str) -> str: ...


@dataclass(frozen=True, slots=True)
class Compared:
    urn: str
    hdh_id: str
    title: str | None
    differences: tuple[Difference, ...]

    @property
    def known(self) -> tuple[Difference, ...]:
        return tuple(d for d in self.differences if d.reason is not None)

    @property
    def unknown(self) -> tuple[Difference, ...]:
        return tuple(d for d in self.differences if d.reason is None)


@dataclass(frozen=True, slots=True)
class Unverifiable:
    """Aucun Turtle conservé : envoyé avant #308, ou Turtle impossible à garder."""

    urn: str
    hdh_id: str


@dataclass(frozen=True, slots=True)
class CheckFailed:
    """Turtle envoyé ou rendu par le HDH impossible à lire. Les autres jeux continuent."""

    urn: str
    hdh_id: str
    error: str


Outcome = Compared | Unverifiable | CheckFailed


def verify(state: PushState, source: HdhSource) -> Iterator[Outcome]:
    sent_turtles = SentTurtles(state.storage, instance=state.instance)
    for urn, hdh_id in state.known_ids().items():
        try:
            sent_text = sent_turtles.read(urn)
            if sent_text is None:
                yield Unverifiable(urn, hdh_id)
                continue
            sent = _parse(sent_text, "envoyé")
            received = _parse(source.read_turtle(hdh_id), "rendu par le HDH")
            differences = compare(sent, received, hdh_id=hdh_id)
        except (SentTurtleError, HdhClientError, ComparisonError) as exc:
            yield CheckFailed(urn, hdh_id, str(exc))
            continue
        yield Compared(urn, hdh_id, dataset_title(sent), tuple(differences))


def _parse(turtle: str, which: str) -> Graph:
    try:
        return Graph().parse(data=turtle, format="turtle")
    except Exception as exc:  # rdflib lève des exceptions de plusieurs familles
        raise ComparisonError(f"Turtle {which} illisible ({exc})") from exc
