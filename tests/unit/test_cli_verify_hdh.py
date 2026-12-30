"""`verify-hdh` (#309, REQ-506) : ce que le HDH a conservé, comparé au Turtle envoyé."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

import dh_healthdcat.cli as cli_module
from dh_healthdcat import assembly
from dh_healthdcat.emit.push_registry import PushRegistry

READBACKS = Path(__file__).parents[1] / "fixtures" / "hdh_relectures"
HDH_URL = "https://hdh.test"
IDS = {  # URN → id HDH et relecture ; l'id est celui de la capture
    "urn:li:dataProduct:a": "complet",
    "urn:li:dataProduct:b": "textes",
}


def _text(name: str, side: str) -> str:
    return (READBACKS / f"{name}.{side}.ttl").read_text(encoding="utf-8")


def _hdh_id(name: str) -> str:
    return _text(name, "relu").partition("/datasets/")[2].partition('"')[0]


@pytest.fixture
def pushed(tmp_path):
    """Deux jeux envoyés, avec leur Turtle."""

    registry = PushRegistry.open(tmp_path / "etat.json", instance=HDH_URL)
    for urn, name in IDS.items():
        _send(registry, urn, _text(name, "envoye"))
    return registry


def _send(registry: PushRegistry, urn: str, turtle: str) -> None:
    registry.send(urn, turtle, lambda known: _hdh_id(IDS[urn]))


@pytest.fixture
def hdh(monkeypatch):
    """HDH en lecture seule : id → réponse. Tout autre appel réseau, DataHub compris, échoue."""

    answers = {
        _hdh_id(name): httpx.Response(200, json=_text(name, "relu")) for name in IDS.values()
    }
    calls: list[tuple[str, dict]] = []

    def get(url, **options):
        calls.append((url, options.get("headers", {})))
        answer = answers[url.removeprefix(f"{HDH_URL}/turtle/")]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def forbidden(*args, **kwargs):
        raise AssertionError("verify-hdh ne doit rien écrire, ni lire DataHub")

    monkeypatch.setattr(httpx, "get", get)
    for method in ("post", "put", "delete"):
        monkeypatch.setattr(httpx, method, forbidden)
    monkeypatch.setattr(assembly, "open_datahub", forbidden)
    monkeypatch.setattr(PushRegistry, "send", forbidden)
    answers["calls"] = calls
    return answers


def _kept_turtle(tmp_path: Path) -> Path:
    """Turtle gardé de `urn:li:dataProduct:a`."""

    [path] = [p for p in tmp_path.rglob("*.ttl") if "dataProduct-a-" in p.name]
    return path


def _verify(tmp_path, *options: str):
    config = tmp_path / "config.yml"
    config.write_text(f"profiles: {{p: {{url: '{HDH_URL}'}}}}", encoding="utf-8")
    args = ["verify-hdh", "--config", str(config), "--state-file", str(tmp_path / "etat.json")]
    return CliRunner().invoke(cli_module.app, [*args, *options])


def _files(folder: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file() and p.name != "config.yml"}


def test_known_changes_are_information(tmp_path, pushed, hdh):
    before = _files(tmp_path)

    result = _verify(tmp_path)

    assert result.exit_code == 0, result.output
    assert '"Jeu complet"' in result.output
    assert "dcat:landingPage" in result.output
    assert "sans champ dans le modèle du HDH" in result.output
    assert "ÉCART" not in result.output
    assert _files(tmp_path) == before


def test_another_loss_gives_exit_code_1(tmp_path, pushed, hdh):
    kept = [line for line in _text("complet", "relu").splitlines() if "numberOfRecords" not in line]
    hdh[_hdh_id("complet")] = httpx.Response(200, json="\n".join(kept))

    result = _verify(tmp_path)

    assert result.exit_code == 1
    assert result.output.count("ÉCART") == 1
    assert "healthdcatap:numberOfRecords : '1000' perdu" in result.output


def test_dataset_without_a_kept_turtle_is_a_warning(tmp_path, pushed, hdh):
    _kept_turtle(tmp_path).unlink()

    result = _verify(tmp_path)

    assert result.exit_code == 0, result.output
    assert "non vérifiable" in result.output
    assert "urn:li:dataProduct:a" in result.output
    assert len(hdh["calls"]) == 1  # inutile de lire le HDH pour ce jeu


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (httpx.Response(404, json={"detail": "Dataset not found"}), "Dataset not found"),
        (httpx.Response(500, text="panne"), "panne"),
        (httpx.ReadTimeout("délai dépassé"), "délai dépassé"),
        (httpx.Response(200, text="<html>Portail</html>"), "illisible"),
        (httpx.Response(200, json="ceci n'est pas du Turtle"), "illisible"),
        (httpx.Response(200, json=""), "dcat:Dataset"),
    ],
)
def test_a_dataset_that_cannot_be_read_does_not_stop_the_others(
    tmp_path, pushed, hdh, answer, message
):
    hdh[_hdh_id("complet")] = answer

    result = _verify(tmp_path)

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)  # pas de trace Python
    assert message in result.output
    assert f"({_hdh_id('textes')}) : conforme" in result.output


def test_an_unreadable_kept_turtle_does_not_stop_the_others(tmp_path, pushed, hdh):
    _kept_turtle(tmp_path).write_text("tronqué <", encoding="utf-8")

    result = _verify(tmp_path)

    assert result.exit_code == 1
    assert "Turtle envoyé illisible" in result.output
    assert f"({_hdh_id('textes')}) : conforme" in result.output


def test_datasets_of_another_instance_are_not_read(tmp_path, pushed, hdh):
    result = _verify(tmp_path, "--hdh-url", "https://autre.test")

    assert result.exit_code == 1
    assert "Aucun jeu à vérifier" in result.output
    assert hdh["calls"] == []


def test_an_unusable_state_is_refused(tmp_path, hdh):
    (tmp_path / "etat.json").write_text("{tronqué", encoding="utf-8")

    result = _verify(tmp_path)

    assert result.exit_code == 1
    assert "etat.json" in result.output
    assert "envoyé" not in result.output  # cette commande n'envoie rien


def test_the_key_is_optional_and_sent_when_known(tmp_path, monkeypatch, pushed, hdh):
    _verify(tmp_path)
    assert all("X-API-Key" not in headers for _, headers in hdh["calls"])
    hdh["calls"].clear()

    monkeypatch.setenv("HDH_API_KEY", "mdc_x")
    _verify(tmp_path)

    assert all(headers["X-API-Key"] == "mdc_x" for _, headers in hdh["calls"])
