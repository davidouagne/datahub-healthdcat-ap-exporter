"""Turtle gardé à côté de l'état de poussée (#308, REQ-505), en local. Sur S3 :
test_push_state_s3.py."""

from __future__ import annotations

from pathlib import Path

from dh_healthdcat.emit.state import PushState, PushStateError
from dh_healthdcat.pipeline import Pushed, PushFailed, Unrecorded, push
from tests.fixtures.fake_datahub import BASE_URI, DATAPRODUCT_URN, build_context
from tests.fixtures.fake_hdh import InMemoryHdhCatalog

OTHER_URN = "urn:li:dataProduct:autre"
HDH_URL = "https://hdh.test"


def _push(tmp_path: Path, target, *urns: str, instance: str = HDH_URL, **options) -> list:
    ctx = build_context()
    ctx.graph.copy_data_product(OTHER_URN, title="Autre jeu")
    state = PushState.open(tmp_path / "etat.json", instance=instance)
    urns = urns or (DATAPRODUCT_URN, OTHER_URN)
    return list(push(ctx, urns, base_uri=BASE_URI, target=target, state=state, **options))


def _kept(tmp_path: Path) -> dict[Path, str]:
    return {p: p.read_bytes().decode("utf-8") for p in tmp_path.rglob("*.ttl")}


def test_the_turtle_of_each_dataset_is_kept_as_sent(tmp_path):
    target = InMemoryHdhCatalog()

    _push(tmp_path, target)

    assert len(target.created) == 2
    assert sorted(_kept(tmp_path).values()) == sorted(target.created)


def test_a_new_push_replaces_the_turtle(tmp_path):
    target = InMemoryHdhCatalog()
    _push(tmp_path, target, DATAPRODUCT_URN)
    [path] = _kept(tmp_path)
    path.write_text("ancien", encoding="utf-8")

    _push(tmp_path, target, DATAPRODUCT_URN)

    assert _kept(tmp_path) == {path: target.updated[0][1]}


def test_each_instance_keeps_its_own_turtle(tmp_path):
    for instance in (HDH_URL, "https://hdh.test/autre"):
        _push(tmp_path, InMemoryHdhCatalog(), DATAPRODUCT_URN, instance=instance)

    assert len(_kept(tmp_path)) == 2


def test_urns_that_differ_only_by_case_do_not_share_a_file(tmp_path):
    """Windows et macOS ignorent la casse des noms de fichiers."""

    ctx = build_context()
    urns = ["urn:li:dataProduct:essai", "urn:li:dataProduct:ESSAI"]
    for urn in urns:
        ctx.graph.copy_data_product(urn, title=urn)
    state = PushState.open(tmp_path / "etat.json", instance=HDH_URL)

    outcomes = list(push(ctx, urns, base_uri=BASE_URI, target=InMemoryHdhCatalog(), state=state))

    assert [type(o) for o in outcomes] == [Pushed, Pushed]
    assert len({str(p).casefold() for p in _kept(tmp_path)}) == 2


def test_a_very_long_urn_gives_a_valid_file_name(tmp_path):
    ctx = build_context()
    urn = "urn:li:dataProduct:" + "x" * 300
    ctx.graph.copy_data_product(urn, title="Long")
    state = PushState.open(tmp_path / "etat.json", instance=HDH_URL)

    list(push(ctx, [urn], base_uri=BASE_URI, target=InMemoryHdhCatalog(), state=state))

    assert len(_kept(tmp_path)) == 1


def test_the_old_turtle_is_gone_when_the_dataset_is_sent(tmp_path):
    """Même une commande interrompue pendant l'envoi ne laisse pas de version périmée."""

    _push(tmp_path, InMemoryHdhCatalog(), DATAPRODUCT_URN)
    kept_during_update = []

    class Target(InMemoryHdhCatalog):
        def update_dataset(self, original_id, turtle):
            kept_during_update.append(_kept(tmp_path))
            return super().update_dataset(original_id, turtle)

    _push(tmp_path, Target(), DATAPRODUCT_URN)

    assert kept_during_update == [{}]


def test_a_failed_push_leaves_no_turtle(tmp_path):
    _push(tmp_path, InMemoryHdhCatalog(), DATAPRODUCT_URN)

    [outcome] = _push(tmp_path, InMemoryHdhCatalog(fail_next_updates=1), DATAPRODUCT_URN)

    assert isinstance(outcome, PushFailed)
    assert _kept(tmp_path) == {}


def test_a_dataset_whose_old_turtle_cannot_be_removed_is_not_sent(tmp_path):
    _push(tmp_path, InMemoryHdhCatalog(), DATAPRODUCT_URN)
    [path] = _kept(tmp_path)
    path.unlink()
    path.mkdir()  # un dossier ne se supprime pas comme un fichier
    target = InMemoryHdhCatalog()

    outcomes = _push(tmp_path, target)

    assert [type(o) for o in outcomes] == [PushFailed, Pushed]
    assert str(path) in outcomes[0].error
    assert target.updated == []
    assert len(target.created) == 1


def test_a_turtle_that_cannot_be_written_does_not_stop_the_push(tmp_path):
    (tmp_path / "etat.json.turtle").write_text("un fichier à la place du dossier", encoding="utf-8")

    outcomes = _push(tmp_path, InMemoryHdhCatalog())

    assert [type(o) for o in outcomes] == [Pushed, Pushed]
    assert all("etat.json.turtle" in o.turtle_error for o in outcomes)
    state = PushState.open(tmp_path / "etat.json", instance=HDH_URL)
    assert state.hdh_id_for(DATAPRODUCT_URN) == outcomes[0].hdh_id


def test_the_turtle_is_kept_even_if_the_id_cannot_be_recorded(tmp_path, monkeypatch):
    """Le jeu a été envoyé, et le steward ajoute l'id à la main."""

    def refuse(self, urn, hdh_id):
        raise PushStateError("disque plein")

    monkeypatch.setattr(PushState, "record", refuse)
    target = InMemoryHdhCatalog()

    [outcome] = _push(tmp_path, target)

    assert isinstance(outcome, Unrecorded)
    assert list(_kept(tmp_path).values()) == target.created


def test_dry_run_neither_writes_nor_removes(tmp_path):
    _push(tmp_path, InMemoryHdhCatalog(), DATAPRODUCT_URN)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    _push(tmp_path, InMemoryHdhCatalog(), dry_run=True)

    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
