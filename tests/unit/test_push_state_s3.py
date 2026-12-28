"""État de poussée sur S3 (#307, REQ-501 à 504) : `push-hdh` de bout en bout, avec le vrai
boto3 face à un serveur S3 local."""

from __future__ import annotations

import json
import os
import sys

import pytest
from typer.testing import CliRunner

import dh_healthdcat.cli as cli_module
from dh_healthdcat.config import S3Location
from dh_healthdcat.emit.hdh_client import HdhClient
from dh_healthdcat.emit.storage import state_storage
from tests.fixtures.fake_datahub import BASE_URI, DATAPRODUCT_URN, build_context
from tests.fixtures.fake_s3 import FakeS3, fake_s3

OTHER_URN = "urn:li:dataProduct:autre"
STATE_KEY = "etats/catalogue/prod/.dh-healthdcat-state.json"
HDH_URL = "https://hdh.test"


@pytest.fixture
def s3(monkeypatch, tmp_path):
    """Serveur S3, et un environnement AWS qui ne dépend pas du poste."""

    for name in [n for n in os.environ if n.startswith("AWS_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "aws-config"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "aws-credentials"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "CLE-ENV")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret-env")
    with fake_s3() as server:
        yield server


@pytest.fixture
def hdh(monkeypatch):
    """HDH qui accepte tout ; rend la liste des envois."""

    def context():
        ctx = build_context()
        ctx.graph.copy_data_product(OTHER_URN, title="Autre jeu")
        return ctx

    sent: list[str] = []

    def create(self, turtle):
        sent.append("création")
        return f"hdh-{len(sent)}"

    def update(self, original_id, turtle):
        sent.append(f"mise à jour de {original_id}")
        return original_id

    monkeypatch.setattr(cli_module, "from_env", context)
    monkeypatch.setattr(HdhClient, "whoami", lambda self: {"role": "data-provider"})
    monkeypatch.setattr(HdhClient, "create_dataset", create)
    monkeypatch.setattr(HdhClient, "update_dataset", update)
    return sent


def _push(
    tmp_path, s3: FakeS3, *options: str, state_file: str | None = "s3://etats/catalogue/prod"
):
    config = tmp_path / "config.yml"
    profile = {"url": HDH_URL, "base_uri": BASE_URI, "s3_endpoint_url": s3.url}
    if state_file is not None:
        profile["state_file"] = state_file
    config.write_text(json.dumps({"profiles": {"prod": profile}}), encoding="utf-8")
    args = ["push-hdh", "--config", str(config), "--profile", "prod", "--api-key", "mdc_x"]
    args += ["--urn", DATAPRODUCT_URN, "--urn", OTHER_URN, *options]
    return CliRunner().invoke(cli_module.app, args)


def test_second_push_from_another_container_updates_the_datasets(tmp_path, monkeypatch, s3, hdh):
    for container in ("premier", "second"):
        (tmp_path / container).mkdir()
        monkeypatch.chdir(tmp_path / container)
        result = _push(tmp_path / container, s3)
        assert result.exit_code == 0, result.output
        assert [p.name for p in (tmp_path / container).iterdir()] == ["config.yml"]

    assert hdh == ["création", "création", "mise à jour de hdh-1", "mise à jour de hdh-2"]
    assert json.loads(s3.objects[STATE_KEY]) == {
        "version": 2,
        "instances": {HDH_URL: {DATAPRODUCT_URN: "hdh-1", OTHER_URN: "hdh-2"}},
    }


def test_option_wins_over_the_profile(tmp_path, s3, hdh):
    result = _push(tmp_path, s3, "--state-file", "s3://etats")

    assert result.exit_code == 0, result.output
    assert list(s3.objects) == ["etats/.dh-healthdcat-state.json"]


def test_local_path_of_the_profile_is_used(tmp_path, s3, hdh):
    result = _push(tmp_path, s3, state_file=str(tmp_path / "dossier" / "etat.json"))

    assert result.exit_code == 0, result.output
    assert (tmp_path / "dossier" / "etat.json").is_file()
    assert s3.objects == {}


def test_local_file_stays_the_default(tmp_path, monkeypatch, s3, hdh):
    monkeypatch.chdir(tmp_path)

    result = _push(tmp_path, s3, state_file=None)

    assert result.exit_code == 0, result.output
    assert (tmp_path / ".dh-healthdcat-state.json").is_file()
    assert s3.objects == {}


def test_dry_run_reads_the_state_without_writing_it(tmp_path, s3, hdh):
    result = _push(tmp_path, s3, "--dry-run")

    assert result.exit_code == 0, result.output
    assert hdh == []
    assert s3.objects == {}


# --- Identifiants : variables d'environnement seulement (REQ-502) ------------


def test_credentials_come_from_the_environment(tmp_path, s3, hdh):
    (tmp_path / "aws-credentials").write_text(
        "[default]\naws_access_key_id = CLE-FICHIER\naws_secret_access_key = x\n", encoding="utf-8"
    )

    _push(tmp_path, s3)

    assert s3.authorizations
    assert all("Credential=CLE-ENV/" in header for header in s3.authorizations)


@pytest.mark.parametrize("missing", ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"])
def test_credentials_of_the_aws_files_are_not_used(tmp_path, monkeypatch, s3, hdh, missing):
    (tmp_path / "aws-credentials").write_text(
        "[default]\naws_access_key_id = CLE-FICHIER\naws_secret_access_key = x\n", encoding="utf-8"
    )
    monkeypatch.delenv(missing)

    result = _push(tmp_path, s3)

    _assert_nothing_sent(result, hdh)
    assert missing in result.output
    assert s3.authorizations == []


@pytest.mark.parametrize(
    "name", ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"]
)
def test_malformed_credential_is_named_but_not_shown(tmp_path, monkeypatch, s3, hdh, name):
    """Fin de ligne laissée par un secret monté dans un fichier."""

    monkeypatch.setenv(name, "VALEUR-SECRETE\n")

    result = _push(tmp_path, s3)

    _assert_nothing_sent(result, hdh)
    assert name in result.output
    assert "VALEUR-SECRETE" not in result.output


def test_address_of_the_aws_environment_is_not_used(monkeypatch, s3):
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", s3.url)
    storage = state_storage(S3Location("etats", "prod"), env=os.environ)

    assert storage._client.meta.endpoint_url == "https://s3.amazonaws.com"


# --- Rien n'est envoyé sans un état lisible (REQ-503, REQ-504) ---------------


def _assert_nothing_sent(result, hdh) -> None:
    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit)  # pas de trace Python
    assert hdh == []
    assert "Aucun jeu envoyé" in result.output


def test_missing_library_says_what_to_install(tmp_path, monkeypatch, s3, hdh):
    monkeypatch.setitem(sys.modules, "boto3", None)

    result = _push(tmp_path, s3)

    _assert_nothing_sent(result, hdh)
    assert "dh-healthdcat[s3]" in result.output


def test_refused_access_is_not_an_empty_state(tmp_path, s3, hdh):
    s3.refused = {"GET"}

    result = _push(tmp_path, s3)

    _assert_nothing_sent(result, hdh)
    assert "AccessDenied" in result.output
    assert "s3:ListBucket" in result.output  # S3 refuse aussi un objet absent sans ce droit
    assert f"s3://{STATE_KEY}" in result.output


def test_missing_bucket_is_not_an_empty_state(tmp_path, s3, hdh):
    result = _push(tmp_path, s3, "--state-file", "s3://absent/prod")

    _assert_nothing_sent(result, hdh)
    assert "NoSuchBucket" in result.output


def test_unreachable_server_is_not_an_empty_state(tmp_path, monkeypatch, s3, hdh):
    monkeypatch.setenv("AWS_MAX_ATTEMPTS", "1")
    s3.url = "http://127.0.0.1:1"

    _assert_nothing_sent(_push(tmp_path, s3), hdh)


@pytest.mark.parametrize("content", [b"", b"{tronqu", b'{"version": 3, "instances": {}}'])
def test_unusable_state_is_refused_and_left_untouched(tmp_path, s3, hdh, content):
    s3.objects[STATE_KEY] = content

    result = _push(tmp_path, s3)

    _assert_nothing_sent(result, hdh)
    assert f"s3://{STATE_KEY}" in result.output
    assert s3.objects[STATE_KEY] == content


def test_push_stops_at_the_first_id_that_cannot_be_recorded(tmp_path, s3, hdh):
    s3.refused = {"PUT"}

    result = _push(tmp_path, s3)

    assert result.exit_code == 1
    assert hdh == ["création"]
    assert "hdh-1" in result.output
    assert "1 jeu(x) suivant(s) non traité(s)" in result.output


def test_each_id_is_recorded_before_the_next_dataset(tmp_path, s3, hdh):
    s3.writes_before_refusal = 1

    _push(tmp_path, s3)

    assert json.loads(s3.objects[STATE_KEY])["instances"][HDH_URL] == {DATAPRODUCT_URN: "hdh-1"}
