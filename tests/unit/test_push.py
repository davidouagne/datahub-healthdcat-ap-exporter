"""pipeline.push — docs/specs/feature-export-pipeline.md.

La poussée (créer ou mettre à jour, puis enregistrer l'id) fait partie du
pipeline, pas de la CLI : c'est cette séquence précise qui porte le risque de
duplication en cas d'interruption. `push()` consomme `prepare(strict=True)` —
`push-hdh` n'expose pas de `--no-strict` : ne jamais envoyer de données
invalides au HDH est une propriété de sûreté, pas une préférence."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from dh_healthdcat.emit.hdh_client import HdhClient
from dh_healthdcat.emit.push_registry import PushRegistry
from dh_healthdcat.hdh_catalog import HdhCatalogError
from dh_healthdcat.pipeline import (
    Planned,
    PushAction,
    Pushed,
    PushFailed,
    Rejected,
    Unconfirmed,
    Unreadable,
    Unrecorded,
    push,
)
from tests.fixtures.fake_datahub import (
    BASE_URI,
    DATAPRODUCT_URN,
    NONCONFORMING_DATAPRODUCT_URN,
    UNREADABLE_DATAPRODUCT_URN,
    build_context,
)
from tests.fixtures.fake_hdh import InMemoryHdhCatalog

OTHER_URN = "urn:li:dataProduct:autre"


def _files(folder: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_new_dataproduct_is_created_and_id_recorded(tmp_path):
    ctx = build_context()
    target = InMemoryHdhCatalog()
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")

    [outcome] = list(
        push(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI, target=target, registry=registry)
    )

    assert isinstance(outcome, Pushed)
    assert outcome.action is PushAction.CREATED
    assert len(target.created) == 1
    assert target.updated == []
    assert registry.hdh_id_for(DATAPRODUCT_URN) == outcome.hdh_id


def test_already_known_dataproduct_is_updated_not_recreated(tmp_path):
    ctx = build_context()
    target = InMemoryHdhCatalog()
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")
    registry.send(DATAPRODUCT_URN, "ancien", lambda known: "existing-hdh-id")

    [outcome] = list(
        push(ctx, [DATAPRODUCT_URN], base_uri=BASE_URI, target=target, registry=registry)
    )

    assert isinstance(outcome, Pushed)
    assert outcome.action is PushAction.UPDATED
    assert outcome.hdh_id == "existing-hdh-id"
    assert target.created == []
    assert len(target.updated) == 1
    assert target.updated[0][0] == "existing-hdh-id"


def test_invalid_dataproduct_produces_no_write_call(tmp_path):
    """story 9 : un jeu invalide n'est jamais envoyé au HDH, même sous
    push-hdh qui n'expose pas --no-strict."""

    ctx = build_context()
    target = InMemoryHdhCatalog()
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")

    [outcome] = list(
        push(
            ctx,
            [NONCONFORMING_DATAPRODUCT_URN],
            base_uri=BASE_URI,
            target=target,
            registry=registry,
        )
    )

    assert isinstance(outcome, Rejected)
    assert target.created == []
    assert target.updated == []


def test_unreadable_dataproduct_is_relayed_with_no_write_call(tmp_path):
    ctx = build_context()
    target = InMemoryHdhCatalog()
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")

    [outcome] = list(
        push(ctx, [UNREADABLE_DATAPRODUCT_URN], base_uri=BASE_URI, target=target, registry=registry)
    )

    assert isinstance(outcome, Unreadable)
    assert target.created == []
    assert target.updated == []


def test_dry_run_plans_without_any_write_call_or_state_mutation(tmp_path):
    ctx = build_context()
    target = InMemoryHdhCatalog()
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")

    [outcome] = list(
        push(
            ctx,
            [DATAPRODUCT_URN],
            base_uri=BASE_URI,
            target=target,
            registry=registry,
            dry_run=True,
        )
    )

    assert isinstance(outcome, Planned)
    assert outcome.action is PushAction.CREATED
    assert outcome.existing_id is None
    assert outcome.turtle_bytes > 0
    assert target.created == []
    assert target.updated == []
    assert _files(tmp_path) == {}


def test_dry_run_plans_an_update_when_a_known_id_exists(tmp_path):
    ctx = build_context()
    target = InMemoryHdhCatalog()
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")
    registry.send(DATAPRODUCT_URN, "ancien", lambda known: "existing-hdh-id")

    before = _files(tmp_path)

    [outcome] = list(
        push(
            ctx,
            [DATAPRODUCT_URN],
            base_uri=BASE_URI,
            target=target,
            registry=registry,
            dry_run=True,
        )
    )

    assert isinstance(outcome, Planned)
    assert outcome.action is PushAction.UPDATED
    assert outcome.existing_id == "existing-hdh-id"
    assert _files(tmp_path) == before  # l'ancien Turtle compris


def test_a_failed_push_does_not_prevent_the_next_dataproduct(tmp_path):
    """story 13 : un échec réseau sur un jeu n'empêche pas les jeux suivants
    d'être poussés. Le même DataProduct valide est poussé deux fois de suite
    (deux appels indépendants create_dataset) : le premier échoue, le second
    doit tout de même passer."""

    ctx = build_context()
    target = InMemoryHdhCatalog()
    target.fail("create_dataset", HdhCatalogError(500, "échec simulé"))
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")

    outcomes = list(
        push(
            ctx,
            [DATAPRODUCT_URN, DATAPRODUCT_URN],
            base_uri=BASE_URI,
            target=target,
            registry=registry,
        )
    )

    assert len(outcomes) == 2
    assert isinstance(outcomes[0], PushFailed)
    assert isinstance(outcomes[1], Pushed)
    assert len(target.created) == 1
    assert registry.hdh_id_for(DATAPRODUCT_URN) == outcomes[1].hdh_id


def _html_page() -> httpx.Response:
    return httpx.Response(200, text="<html>Portail</html>")


def _timeout() -> httpx.Response:
    raise httpx.ReadTimeout("délai dépassé")


@pytest.mark.parametrize("first_answer", [_html_page, _timeout])
def test_a_creation_with_an_unknown_outcome_only_fails_its_own_dataset(
    tmp_path, monkeypatch, first_answer
):
    """#269, #274 : page HTML reçue avec un statut 200, ou délai dépassé."""

    ctx = build_context()
    ctx.source.copy_data_product(OTHER_URN, title="Autre jeu")
    answers = iter([first_answer, lambda: httpx.Response(200, json={"id": "u2"})])
    monkeypatch.setattr(httpx, "post", lambda url, **kw: next(answers)())
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")

    outcomes = list(
        push(
            ctx,
            [DATAPRODUCT_URN, OTHER_URN],
            base_uri=BASE_URI,
            target=HdhClient(base_url="https://hdh.test", api_key="mdc_x"),
            registry=registry,
        )
    )

    assert [type(o) for o in outcomes] == [PushFailed, Pushed]
    assert "peut-être été créé" in outcomes[0].error
    assert registry.known_ids() == {OTHER_URN: "u2"}
    assert registry.unconfirmed_since(DATAPRODUCT_URN) is not None


def _push_two(target, registry) -> list:
    ctx = build_context()
    ctx.source.copy_data_product(OTHER_URN, title="Autre jeu")
    urns = [DATAPRODUCT_URN, OTHER_URN]
    return list(push(ctx, urns, base_uri=BASE_URI, target=target, registry=registry))


def test_the_turtle_kept_is_the_one_sent(tmp_path):
    target = InMemoryHdhCatalog()
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")

    _push_two(target, registry)

    assert [registry.sent_turtle(urn) for urn in (DATAPRODUCT_URN, OTHER_URN)] == target.created


def test_a_dataset_whose_old_turtle_cannot_be_removed_is_not_sent(tmp_path):
    target = InMemoryHdhCatalog()
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")
    registry.send(DATAPRODUCT_URN, "ancien", lambda known: "id-connu")
    [turtle_file] = tmp_path.rglob("*.ttl")
    turtle_file.unlink()
    turtle_file.mkdir()  # un dossier ne se supprime pas comme un fichier

    outcomes = _push_two(target, registry)

    assert [type(o) for o in outcomes] == [PushFailed, Pushed]
    assert "jeu non envoyé" in outcomes[0].error
    assert target.updated == []
    assert len(target.created) == 1


def test_a_turtle_that_cannot_be_kept_does_not_stop_the_push(tmp_path):
    (tmp_path / "state.json.turtle").write_text(
        "un fichier à la place du dossier", encoding="utf-8"
    )
    registry = PushRegistry.open(tmp_path / "state.json", instance="https://hdh.test")

    outcomes = _push_two(InMemoryHdhCatalog(), registry)

    assert [type(o) for o in outcomes] == [Pushed, Pushed]
    assert all("state.json.turtle" in o.turtle_error for o in outcomes)


@pytest.mark.parametrize(
    ("known_id", "action"), [(None, PushAction.CREATED), ("id-connu", PushAction.UPDATED)]
)
def test_an_id_that_cannot_be_recorded_is_given_and_stops_the_push(tmp_path, known_id, action):
    """#280 : l'id attribué par le HDH ne doit pas se perdre, ni un autre jeu être créé."""

    path = tmp_path / "state.json"
    registry = PushRegistry.open(path, instance="https://hdh.test")
    if known_id:
        registry.send(DATAPRODUCT_URN, "ancien", lambda known: known_id)

    class Target(InMemoryHdhCatalog):
        """Après l'envoi, l'état ne peut plus être écrit."""

        def create_dataset(self, turtle):
            path.unlink()
            path.mkdir()
            return super().create_dataset(turtle)

        def update_dataset(self, original_id, turtle):
            path.unlink()
            path.mkdir()
            return super().update_dataset(original_id, turtle)

    target = Target()
    [outcome] = _push_two(target, registry)

    assert isinstance(outcome, Unrecorded)
    assert (outcome.urn, outcome.action) == (DATAPRODUCT_URN, action)
    assert outcome.hdh_id == known_id or outcome.hdh_id.startswith("hdh-")
    assert str(path) in outcome.error
    assert outcome.not_sent == (OTHER_URN,)
    assert len(target.created) + len(target.updated) == 1


# --- Création non confirmée (#364) ----------------------------------------------


class _Interrupted(InMemoryHdhCatalog):
    """Le jeu est créé, mais la commande s'arrête avant de recevoir son id."""

    def create_dataset(self, turtle):
        super().create_dataset(turtle)
        raise KeyboardInterrupt


@pytest.fixture
def interrupted(tmp_path) -> Path:
    """État laissé par une création interrompue."""

    path = tmp_path / "state.json"
    with pytest.raises(KeyboardInterrupt):
        _push_two(_Interrupted(), PushRegistry.open(path, instance="https://hdh.test"))
    return path


def test_an_interrupted_creation_is_not_sent_again_and_the_others_are(interrupted):
    target = InMemoryHdhCatalog()
    registry = PushRegistry.open(interrupted, instance="https://hdh.test")

    blocked, other = _push_two(target, registry)

    assert isinstance(blocked, Unconfirmed)
    assert blocked.urn == DATAPRODUCT_URN
    assert blocked.since == registry.unconfirmed_since(DATAPRODUCT_URN)
    assert isinstance(other, Pushed)
    assert target.created == [registry.sent_turtle(OTHER_URN)]


def test_dry_run_announces_the_unconfirmed_creation_without_writing(tmp_path, interrupted):
    registry = PushRegistry.open(interrupted, instance="https://hdh.test")
    before = _files(tmp_path)

    [outcome] = list(
        push(
            build_context(),
            [DATAPRODUCT_URN],
            base_uri=BASE_URI,
            target=InMemoryHdhCatalog(),
            registry=registry,
            dry_run=True,
        )
    )

    assert isinstance(outcome, Unconfirmed)
    assert _files(tmp_path) == before


def test_nothing_is_created_once_a_creation_cannot_be_noted(tmp_path):
    path = tmp_path / "state.json"
    registry = PushRegistry.open(path, instance="https://hdh.test")
    path.mkdir()  # l'état ne peut pas être écrit
    target = InMemoryHdhCatalog()

    [outcome] = _push_two(target, registry)

    assert isinstance(outcome, PushFailed)
    assert "jeu non envoyé" in outcome.error
    assert str(path) in outcome.error
    assert outcome.not_sent == (OTHER_URN,)
    assert target.created == []


@pytest.mark.parametrize(
    ("answer", "unconfirmed"),
    [
        pytest.param(httpx.ReadTimeout("délai dépassé"), True, id="délai dépassé"),
        pytest.param(httpx.Response(200, text="<html>"), True, id="2xx illisible"),
        pytest.param(httpx.Response(502, text="?"), True, id="502"),
        pytest.param(httpx.Response(503, text="?"), True, id="503"),
        pytest.param(httpx.Response(504, text="?"), True, id="504"),
        pytest.param(httpx.ConnectError("connexion refusée"), False, id="rien d'envoyé"),
        pytest.param(httpx.Response(400, text="?"), False, id="400"),
        pytest.param(httpx.Response(403, text="?"), False, id="403"),
        pytest.param(httpx.Response(500, text="?"), False, id="500"),
    ],
)
def test_only_a_creation_without_a_clear_answer_is_blocked(
    tmp_path, monkeypatch, answer, unconfirmed
):
    """Avec le vrai client HDH, de la réponse reçue jusqu'à l'envoi suivant."""

    def post(url, **options):
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(httpx, "post", post)
    path = tmp_path / "state.json"

    def send() -> list:
        return list(
            push(
                build_context(),
                [DATAPRODUCT_URN],
                base_uri=BASE_URI,
                target=HdhClient(base_url="https://hdh.test", api_key="mdc_x"),
                registry=PushRegistry.open(path, instance="https://hdh.test"),
            )
        )

    [first] = send()
    [second] = send()

    assert isinstance(first, PushFailed)
    assert isinstance(second, Unconfirmed if unconfirmed else PushFailed)
