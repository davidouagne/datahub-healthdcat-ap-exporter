"""Réglages d'une commande, obtenus en une seule fois avant toute lecture de DataHub et tout
appel réseau (#363). `--config` est toujours explicite, sauf pour vérifier l'absence de
fichier : aucun fichier du poste ne doit compter (REQ-011)."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from dh_healthdcat import config as config_module
from dh_healthdcat.cli import app
from dh_healthdcat.hdh_catalog import HdhAuthError
from tests.fixtures.fake_datahub import BASE_URI, DATAPRODUCT_URN

HDH_URL = "https://hdh.test"


def _config(tmp_path, content: str = f"profiles: {{prod: {{url: '{HDH_URL}'}}}}") -> list[str]:
    path = tmp_path / "config.yml"
    path.write_text(content, encoding="utf-8")
    return ["--config", str(path)]


def _command(name: str, tmp_path) -> list[str]:
    """La commande avec ses options propres, sans rien de ce que la configuration donne."""

    if name == "export-file":
        return [name, "--output", str(tmp_path / "o.ttl"), "--urn", DATAPRODUCT_URN]
    return [name, "--state-file", str(tmp_path / "etat.json")]


@pytest.mark.parametrize("name", ["export-file", "push-hdh", "verify-hdh"])
def test_a_command_reads_the_file_and_selects_the_profile_once(
    tmp_path, monkeypatch, adapters, name
):
    calls = []
    for function in ("load_config", "select_profile"):
        original = getattr(config_module, function)

        def counted(*args, _name=function, _original=original, **kwargs):
            calls.append(_name)
            return _original(*args, **kwargs)

        monkeypatch.setattr(config_module, function, counted)
    monkeypatch.setenv("HDH_API_KEY", "mdc_x")
    config = _config(tmp_path, f"profiles: {{prod: {{url: '{HDH_URL}', base_uri: '{BASE_URI}'}}}}")

    result = CliRunner().invoke(app, [*_command(name, tmp_path), *config])

    assert result.exit_code != 2, result.output
    assert calls == ["load_config", "select_profile"]


def test_only_the_first_error_is_shown_in_a_fixed_order(tmp_path, adapters):
    """Tout manque ou est faux ; chaque erreur est corrigée avant de relancer."""

    adapters.open_datahub = _unreachable
    config = _config(tmp_path, "profiles: {a: {}, b: {}}")
    given = {
        "--config": str(tmp_path / "absent.yml"),
        "--profile": "inconnu",
        "--state-file": "gs://ailleurs",
    }
    fixes = [
        ("Fichier de configuration introuvable", {"--config": config[1]}),
        ("Profil 'inconnu' inconnu", {"--profile": "a"}),
        ("Aucune URL de catalogue", {"--hdh-url": HDH_URL}),
        ("Aucune URI de base", {"--base-uri": BASE_URI}),
        ("--state-file doit être", {"--state-file": str(tmp_path / "etat.json")}),
        ("Aucune clé API", {}),
    ]

    for message, fix in fixes:
        options = [word for option in given.items() for word in option]
        result = CliRunner().invoke(app, ["push-hdh", *options])
        assert result.output.startswith(message)
        assert len(result.output.splitlines()) == 1
        given |= fix
    assert adapters.hdh_opened == []


def _unreachable():
    raise AssertionError("DataHub ne doit pas être lu")


@pytest.mark.parametrize("source", ["option", "environnement"])
def test_the_api_key_is_not_in_the_output_of_a_failing_command(
    tmp_path, monkeypatch, adapters, source
):
    monkeypatch.setenv("HDH_API_KEY", "mdc_SECRET" if source == "environnement" else "")
    key = ["--api-key", "mdc_SECRET"] if source == "option" else []
    args = ["push-hdh", *_config(tmp_path), *key, "--base-uri", BASE_URI]
    adapters.hdh.fail("whoami", HdhAuthError(401, "clé invalide"))

    refused = CliRunner().invoke(app, [*args, "--state-file", str(tmp_path / "etat.json")])
    misconfigured = CliRunner().invoke(app, [*args, "--state-file", "gs://ailleurs"])

    assert [refused.exit_code, misconfigured.exit_code] == [1, 2]
    assert adapters.hdh_opened == [(HDH_URL, "mdc_SECRET")]
    assert "SECRET" not in refused.output + misconfigured.output


@pytest.mark.parametrize("source", ["option", "environnement"])
def test_export_refuses_an_unknown_profile_even_with_a_base_uri(
    tmp_path, monkeypatch, adapters, source
):
    adapters.open_datahub = _unreachable
    args = [*_command("export-file", tmp_path), "--base-uri", BASE_URI]
    args += _config(tmp_path, "profiles: {dev: {}, prod: {}}")
    if source == "option":
        args += ["--profile", "inconnu"]
    else:
        monkeypatch.setenv("HDH_PROFILE", "inconnu")

    result = CliRunner().invoke(app, args)

    assert result.exit_code == 2
    assert "Profil 'inconnu' inconnu" in result.output
    assert "profils déclarés : dev, prod" in result.output


def test_export_refuses_the_profile_of_the_environment_without_a_file(
    tmp_path, monkeypatch, adapters
):
    adapters.open_datahub = _unreachable
    monkeypatch.setattr(config_module, "find_config_file", lambda **options: None)
    monkeypatch.setenv("HDH_PROFILE", "inconnu")

    result = CliRunner().invoke(app, [*_command("export-file", tmp_path), "--base-uri", BASE_URI])

    assert result.exit_code == 2
    assert "Profil 'inconnu' inconnu — profils déclarés : aucun" in result.output
