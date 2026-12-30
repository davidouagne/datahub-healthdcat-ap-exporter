"""Registre des envois (emit/push_registry.py) : ids attribués par le HDH et Turtle envoyés,
dans l'ordre qui évite les doublons (#280, #308, #359). Sans DataHub ni pipeline."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from dh_healthdcat.emit.push_registry import PushRegistry, PushRegistryError, StateAccessError

INSTANCE = "https://a.test"
URN = "urn:li:dataProduct:a"


def _open(tmp_path: Path, instance: str = INSTANCE) -> PushRegistry:
    return PushRegistry.open(tmp_path / "etat.json", instance=instance)


def test_the_old_turtle_is_gone_during_the_sending_and_replaced_after(tmp_path):
    _open(tmp_path).send(URN, "ancien", lambda known: "id-1")
    seen = []

    def deliver(known_id):
        reopened = _open(tmp_path)  # ce que trouverait une commande relancée après interruption
        seen.append((known_id, reopened.hdh_id_for(URN), reopened.sent_turtle(URN)))
        return "id-2"

    sent = _open(tmp_path).send(URN, "nouveau", deliver)

    assert seen == [("id-1", "id-1", None)]
    assert (sent.hdh_id, sent.id_error, sent.turtle_error) == ("id-2", None, None)
    reopened = _open(tmp_path)
    assert (reopened.hdh_id_for(URN), reopened.sent_turtle(URN)) == ("id-2", "nouveau")


def test_the_id_is_written_before_the_turtle(tmp_path, monkeypatch):
    """Une interruption entre les deux perd un Turtle, pas un id : aucun doublon."""

    written = []
    replace = os.replace

    def record(src, dst):
        written.append(Path(dst).suffix)
        replace(src, dst)

    monkeypatch.setattr("os.replace", record)
    _open(tmp_path).send(URN, "envoyé", lambda known: "id-1")

    assert written == [".json", ".ttl"]


# --- Échecs autour de l'envoi --------------------------------------------------


def _files(tmp_path: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


def _turtle_file(tmp_path: Path) -> Path:
    [path] = tmp_path.rglob("*.ttl")
    return path


def test_nothing_is_sent_if_the_old_turtle_cannot_be_removed(tmp_path):
    _open(tmp_path).send(URN, "ancien", lambda known: "id-1")
    path = _turtle_file(tmp_path)
    path.unlink()
    path.mkdir()  # un dossier ne se supprime pas comme un fichier
    calls = []

    with pytest.raises(PushRegistryError) as error:
        _open(tmp_path).send(URN, "nouveau", lambda known: calls.append(known) or "id-2")

    assert str(error.value).startswith(f"jeu non envoyé, ancien Turtle {path} impossible")
    assert calls == []
    assert _open(tmp_path).hdh_id_for(URN) == "id-1"


def test_a_failed_sending_goes_through_and_leaves_no_turtle(tmp_path):
    class Refused(Exception):
        pass

    def refuse(known_id):
        raise Refused

    _open(tmp_path).send(URN, "ancien", lambda known: "id-1")

    with pytest.raises(Refused):
        _open(tmp_path).send(URN, "nouveau", refuse)

    reopened = _open(tmp_path)
    assert (reopened.hdh_id_for(URN), reopened.sent_turtle(URN)) == ("id-1", None)


def test_the_id_and_the_turtle_survive_a_state_that_cannot_be_written(tmp_path):
    """Le steward ajoute l'id à la main, et `verify-hdh` a besoin du Turtle."""

    registry = _open(tmp_path)
    (tmp_path / "etat.json").mkdir()

    sent = registry.send(URN, "envoyé", lambda known: "id-1")

    assert sent.hdh_id == "id-1"
    assert str(tmp_path / "etat.json") in sent.id_error
    assert sent.turtle_error is None
    assert registry.sent_turtle(URN) == "envoyé"


def test_an_id_that_cannot_be_encoded_leaves_the_state_as_it_was(tmp_path):
    _open(tmp_path).send("urn:li:dataProduct:b", "b", lambda known: "id-b")
    before = (tmp_path / "etat.json").read_bytes()

    sent = _open(tmp_path).send(URN, "a", lambda known: "\ud800")

    assert sent.id_error is not None
    assert (tmp_path / "etat.json").read_bytes() == before


def test_the_id_is_recorded_even_if_the_turtle_cannot_be_kept(tmp_path):
    (tmp_path / "etat.json.turtle").write_text("un fichier à la place du dossier", encoding="utf-8")

    sent = _open(tmp_path).send(URN, "envoyé", lambda known: "id-1")

    assert (sent.hdh_id, sent.id_error) == ("id-1", None)
    assert "etat.json.turtle" in sent.turtle_error
    assert _open(tmp_path).hdh_id_for(URN) == "id-1"


def test_a_state_replacement_that_fails_keeps_the_file_and_leaves_no_temp_file(
    tmp_path, monkeypatch
):
    _open(tmp_path).send(URN, "a", lambda known: "id-1")
    before = (tmp_path / "etat.json").read_bytes()

    def locked(src, dst):
        raise PermissionError(13, "fichier verrouillé")

    monkeypatch.setattr("os.replace", locked)
    sent = _open(tmp_path).send(URN, "a", lambda known: "id-2")

    assert "verrouillé" in sent.id_error
    assert "verrouillé" in sent.turtle_error
    assert _files(tmp_path) == {tmp_path / "etat.json": before}


def test_a_kept_turtle_that_cannot_be_read_is_an_error(tmp_path):
    _open(tmp_path).send(URN, "a", lambda known: "id-1")
    _turtle_file(tmp_path).write_bytes(b"\xff")

    with pytest.raises(PushRegistryError, match=r"Turtle envoyé .* illisible"):
        _open(tmp_path).sent_turtle(URN)


# --- État de poussée -----------------------------------------------------------


def _write_state(tmp_path: Path, content: bytes) -> Path:
    path = tmp_path / "etat.json"
    path.write_bytes(content)
    return path


def test_no_state_yet_means_no_known_dataset(tmp_path):
    registry = _open(tmp_path)

    assert (registry.known_ids(), registry.hdh_id_for(URN)) == ({}, None)
    assert registry.location == str(tmp_path / "etat.json")
    assert list(tmp_path.iterdir()) == []  # ouvrir n'écrit rien


def test_files_written_by_the_0_10_0_are_read(tmp_path):
    """Emplacements et formats figés : les changer ferait recréer les jeux en double."""

    _write_state(
        tmp_path,
        b'{\n  "instances": {\n    "https://a.test": {\n      "urn:li:dataProduct:a": "id-1"\n'
        b'    }\n  },\n  "version": 2\n}',
    )
    folder = tmp_path / "etat.json.turtle" / "https-a.test-93fb074e7b13b635"
    folder.mkdir(parents=True)
    (folder / "urn-li-dataProduct-a-282662753de60cff.ttl").write_text("envoyé", encoding="utf-8")

    registry = _open(tmp_path)

    assert registry.known_ids() == {URN: "id-1"}
    assert registry.sent_turtle(URN) == "envoyé"


def test_the_state_has_one_sorted_and_readable_section_per_instance(tmp_path):
    _open(tmp_path).send("urn:li:dataProduct:é", "x", lambda known: "id-2")
    _open(tmp_path).send(URN, "x", lambda known: "id-1")
    _open(tmp_path, "https://b.test").send(URN, "y", lambda known: "id-b")

    expected = """{
  "instances": {
    "https://a.test": {
      "urn:li:dataProduct:a": "id-1",
      "urn:li:dataProduct:é": "id-2"
    },
    "https://b.test": {
      "urn:li:dataProduct:a": "id-b"
    }
  },
  "version": 2
}"""
    assert (tmp_path / "etat.json").read_bytes().decode("utf-8") == expected


def test_instances_share_neither_ids_nor_turtles(tmp_path):
    _open(tmp_path).send(URN, "pour a", lambda known: "id-a")
    other = _open(tmp_path, "https://a.test/autre")
    assert (other.hdh_id_for(URN), other.sent_turtle(URN)) == (None, None)

    other.send(URN, "pour b", lambda known: "id-b")

    first = _open(tmp_path)
    assert (first.hdh_id_for(URN), first.sent_turtle(URN)) == ("id-a", "pour a")


@pytest.mark.parametrize(
    "urns",
    [
        pytest.param(["urn:li:dataProduct:essai", "urn:li:dataProduct:ESSAI"], id="casse"),
        pytest.param(["urn:li:dataProduct:" + "x" * 300 + end for end in "ab"], id="très longs"),
    ],
)
def test_urns_that_look_alike_do_not_share_a_file(tmp_path, urns):
    """Windows et macOS ignorent la casse des noms de fichiers, et limitent leur longueur."""

    registry = _open(tmp_path)
    for urn in urns:
        sent = registry.send(urn, urn, lambda known: "id")
        assert sent.turtle_error is None

    assert [registry.sent_turtle(urn) for urn in urns] == urns
    assert len({str(p).casefold() for p in tmp_path.rglob("*.ttl")}) == 2


def test_a_state_edited_with_a_windows_editor_is_accepted(tmp_path):
    """Certains éditeurs ajoutent une marque BOM, et l'id se corrige à la main."""

    content = '{"version": 2, "instances": {"https://a.test": {"urn:li:dataProduct:a": "id-1"}}}'
    _write_state(tmp_path, content.encode("utf-8-sig"))

    assert _open(tmp_path).hdh_id_for(URN) == "id-1"


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"", id="vide"),
        pytest.param(b'{"version": 2, "inst', id="JSON tronqué"),
        pytest.param(b"\xff\xfe", id="pas de l'UTF-8"),
        pytest.param(b"[]", id="pas un objet"),
        pytest.param(b'{"version": 3, "instances": {}}', id="version inconnue"),
        pytest.param(b'{"version": 2}', id="sans instances"),
        pytest.param(b'{"version": 2, "instances": []}', id="instances mal formées"),
        pytest.param(b'{"version": 2, "instances": {"x": 1}}', id="instance mal formée"),
        pytest.param(b'{"version": 2, "instances": {"x": {"urn": 1}}}', id="id mal formé"),
        pytest.param(b'{"urn:li:dataProduct:a": "id-1"}', id="sans version"),
        pytest.param(b"{}", id="objet vide"),
    ],
)
def test_an_unusable_state_is_refused_and_left_untouched(tmp_path, content):
    path = _write_state(tmp_path, content)

    with pytest.raises(PushRegistryError) as error:
        _open(tmp_path)

    assert not isinstance(error.value, StateAccessError)
    assert str(path) in str(error.value)
    assert _files(tmp_path) == {path: content}


def test_a_state_that_cannot_be_read_is_inaccessible_not_unusable(tmp_path):
    (tmp_path / "etat.json").mkdir()

    with pytest.raises(StateAccessError, match="inaccessible"):
        _open(tmp_path)
