"""`export-file --save-snapshot` et `--from-snapshot` (#306, REQ-402 à 405) : refaire un
export sans DataHub."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from datahub.metadata import schema_classes as dh
from typer.testing import CliRunner

import dh_healthdcat.cli as cli_module
from dh_healthdcat.reader import snapshot as snapshot_module
from dh_healthdcat.reader.graph import DataHubServerSource, DataProductQuery
from tests.fixtures.fake_datahub import (
    ALL_DATAPRODUCT_URNS,
    ASSET_URN,
    BASE_URI,
    DATAPRODUCT_URN,
    SAMPLE_URN,
    build_context,
)

runner = CliRunner()


@pytest.fixture
def ctx(monkeypatch):
    """Le DataHub que lit `export-file`."""

    context = build_context()
    if not hasattr(dh, "DataProductsClass"):  # aspect que le client 1.7.0 écarte
        for urn in (ASSET_URN, SAMPLE_URN):
            context.source.asset(urn).remove_memberships()
    monkeypatch.setattr(cli_module, "from_env", lambda: context)
    return context


@pytest.fixture
def no_datahub(monkeypatch):
    """À appeler avant un rejeu : toute connexion à DataHub échoue."""

    def forbidden():
        raise AssertionError("connexion à DataHub pendant un rejeu")

    return lambda: monkeypatch.setattr(cli_module, "from_env", forbidden)


def _export(output, *options, base_uri: str = BASE_URI):
    args = ["export-file", "--base-uri", base_uri, "--output", str(output), *map(str, options)]
    return runner.invoke(cli_module.app, args)


@pytest.mark.parametrize("fmt", ["turtle", "json-ld", "n-triples"])
def test_a_replayed_export_is_identical_to_the_original(tmp_path, ctx, no_datahub, fmt):
    snapshot = tmp_path / "instantane.json"
    original = _export(tmp_path / "original", "--save-snapshot", snapshot, "--format", fmt)
    no_datahub()

    replays = [
        _export(tmp_path / name, "--from-snapshot", snapshot, "--format", fmt)
        for name in ("rejeu-1", "rejeu-2")
    ]

    # Un jeu illisible et un jeu non conforme : code 1, avec les mêmes messages.
    assert [r.exit_code for r in (original, *replays)] == [1, 1, 1], original.output
    content = (tmp_path / "original").read_bytes()
    assert content
    assert (tmp_path / "rejeu-1").read_bytes() == content
    assert (tmp_path / "rejeu-2").read_bytes() == content
    assert replays[0].stderr == original.stderr


def test_a_split_export_replays_the_same_files(tmp_path, ctx, no_datahub):
    ctx.source.copy_data_product("urn:li:dataProduct:autre", title="Autre jeu")
    ctx.source.search_results = [*ALL_DATAPRODUCT_URNS, "urn:li:dataProduct:autre"]
    snapshot = tmp_path / "instantane.json"
    _export(tmp_path / "a", "--save-snapshot", snapshot, "--split-per-dataset")
    no_datahub()

    _export(tmp_path / "b", "--from-snapshot", snapshot, "--split-per-dataset")

    files = [{p.name: p.read_bytes() for p in (tmp_path / d).iterdir()} for d in ("a", "b")]
    assert len(files[0]) == 2
    assert files[1] == files[0]


def test_the_snapshot_is_sorted_json_with_everything_read(tmp_path, ctx):
    snapshot = tmp_path / "sous-dossier" / "instantane.json"
    # L'ordre de --urn est conservé : l'export en dépend.
    selection = ["urn:li:dataProduct:unreadable", DATAPRODUCT_URN]

    _export(tmp_path / "o.ttl", "--save-snapshot", snapshot, *_repeat("--urn", selection))

    text = snapshot.read_text(encoding="utf-8")
    content = json.loads(text)
    assert text == json.dumps(content, indent=2, sort_keys=True) + "\n"
    assert content["format"] == 1
    assert content["server"]["version"] == "v1.7.0.1"
    assert content["selection"] == selection
    assert set(content["entities"]) == {*selection, ASSET_URN, SAMPLE_URN}
    product = content["entities"][DATAPRODUCT_URN]
    assert product["dataProductProperties"]["name"] == "Venues et sejours des patients"
    assert content["profiles"][ASSET_URN]["sizeInBytes"] == 123456
    assert content["profiles"][SAMPLE_URN] is None
    definition = content["property_definitions"]["healthdcatap.accessRights"]
    assert definition["cardinality"] == "SINGLE"


def test_the_snapshot_has_no_base_uri_and_the_replay_requires_one(tmp_path, ctx, no_datahub):
    snapshot = tmp_path / "instantane.json"
    _export(tmp_path / "a.ttl", "--save-snapshot", snapshot, base_uri="https://mon-entrepot.test")
    assert "mon-entrepot.test" not in snapshot.read_text(encoding="utf-8")
    no_datahub()

    replay = _export(tmp_path / "b.ttl", "--from-snapshot", snapshot, base_uri="https://autre.test")
    without = runner.invoke(
        cli_module.app,
        [
            *("export-file", "--config", _empty_config(tmp_path)),
            *("--from-snapshot", str(snapshot), "--output", str(tmp_path / "c.ttl")),
        ],
    )

    assert "https://autre.test/dataset/" in (tmp_path / "b.ttl").read_text(encoding="utf-8"), (
        replay.output
    )
    assert without.exit_code == 2
    assert not (tmp_path / "c.ttl").exists()


def test_the_snapshot_has_no_connection_secret(tmp_path, ctx):
    """`/config` et la connexion ne sont pas recopiés : seule la version du serveur l'est."""

    config = {
        "versions": {"acryldata/datahub": {"version": "v1.7.0.1"}},
        "telemetry": {"token": "jeton-secret"},
        "gms": "https://datahub.interne.test",
    }
    client = SimpleNamespace(get_config=lambda: config)
    ctx.source.server_info = DataHubServerSource(client).get_server_info()
    snapshot = tmp_path / "instantane.json"

    _export(tmp_path / "o.ttl", "--save-snapshot", snapshot)

    text = snapshot.read_text(encoding="utf-8")
    assert "jeton-secret" not in text
    assert "datahub.interne.test" not in text


def test_the_snapshot_leaves_out_the_values_sampled_by_profiling(tmp_path, ctx):
    """Le profil d'une colonne contient des valeurs réelles, que l'export ne lit pas."""

    profile = ctx.source.get_dataset_profile(ASSET_URN)
    profile.fieldProfiles = [
        dh.DatasetFieldProfileClass(fieldPath="nom", sampleValues=["Dupont, né en 1950"])
    ]
    snapshot = tmp_path / "instantane.json"

    _export(tmp_path / "o.ttl", "--save-snapshot", snapshot)

    assert "Dupont" not in snapshot.read_text(encoding="utf-8")


def _repeat(option: str, values: list[str]) -> list[str]:
    return [word for value in values for word in (option, value)]


def _empty_config(tmp_path) -> str:
    path = tmp_path / "config.yml"
    path.write_text("profiles: {}\n", encoding="utf-8")
    return str(path)


@pytest.fixture
def snapshot(tmp_path, ctx, no_datahub):
    """Instantané valide, DataHub devenu injoignable."""

    path = tmp_path / "instantane.json"
    _export(tmp_path / "original.ttl", "--save-snapshot", path)
    no_datahub()
    return path


@pytest.mark.parametrize("option", ["--urn", "--domain", "--tag", "--exclude-tag"])
def test_a_replay_refuses_selection_options(tmp_path, snapshot, option):
    output = tmp_path / "rejeu.ttl"

    result = _export(output, "--from-snapshot", snapshot, option, DATAPRODUCT_URN)

    assert result.exit_code == 2
    assert option in result.stderr
    assert not output.exists()


def test_a_replay_does_not_save_another_snapshot(tmp_path, snapshot):
    copy = tmp_path / "copie.json"

    result = _export(tmp_path / "r.ttl", "--from-snapshot", snapshot, "--save-snapshot", copy)

    assert result.exit_code == 2
    assert not copy.exists()


def test_the_export_never_overwrites_the_snapshot_it_replays(snapshot):
    before = snapshot.read_bytes()

    result = _export(snapshot, "--from-snapshot", snapshot)

    assert result.exit_code == 2
    assert snapshot.read_bytes() == before


def test_the_export_and_its_snapshot_need_two_files(tmp_path, ctx):
    output = tmp_path / "meme-fichier"

    result = _export(output, "--save-snapshot", output)

    assert result.exit_code == 2
    assert not output.exists()


@pytest.mark.parametrize("fmt", [2, "1", None])
def test_an_unknown_snapshot_format_is_refused(tmp_path, snapshot, fmt):
    content = json.loads(snapshot.read_text(encoding="utf-8"))
    content["format"] = fmt
    snapshot.write_text(json.dumps(content), encoding="utf-8")
    output = tmp_path / "rejeu.ttl"

    result = _export(output, "--from-snapshot", snapshot)

    assert result.exit_code == 2
    assert "format attendu : 1" in result.stderr
    assert not output.exists()


@pytest.mark.parametrize(
    "content",
    [b"pas du JSON", b"\xff\xfe", b"[]", b'{"format": 1}', b'{"format": 1, "entities": []}', None],
)
def test_an_unreadable_snapshot_is_refused(tmp_path, content):
    path = tmp_path / "instantane.json"
    if content is not None:  # None : fichier absent
        path.write_bytes(content)

    result = _export(tmp_path / "rejeu.ttl", "--from-snapshot", path)

    assert result.exit_code == 2
    assert str(path) in result.stderr


def test_a_failing_export_still_leaves_a_snapshot_that_reproduces_it(
    tmp_path, ctx, no_datahub, monkeypatch
):
    """Un bug qui arrête la commande est justement ce qu'on veut rejouer."""

    def bug(graph, urn):
        raise RuntimeError("bug de l'exporteur")

    monkeypatch.setattr("dh_healthdcat.pipeline.check_output", bug)
    path = tmp_path / "instantane.json"
    original = _export(tmp_path / "a.ttl", "--save-snapshot", path)
    no_datahub()

    replay = _export(tmp_path / "b.ttl", "--from-snapshot", path)

    assert str(original.exception) == str(replay.exception) == "bug de l'exporteur"


@pytest.mark.parametrize("reading", ["get_entity", "get_dataset_profile"])
def test_a_failed_reading_is_replayed_as_such(tmp_path, ctx, no_datahub, monkeypatch, reading):
    """Une réponse illisible de DataHub n'exclut que son jeu, au rejeu aussi."""

    other = "urn:li:dataProduct:zzz"
    ctx.source.copy_data_product(other, title="Autre jeu").replace_asset(ASSET_URN, SAMPLE_URN)
    ctx.source.search_results = [DATAPRODUCT_URN, other]
    read = getattr(ctx.source, reading)

    def failing(urn, *args, **kwargs):
        if urn == ASSET_URN:
            raise ValueError("réponse illisible")
        return read(urn, *args, **kwargs)

    monkeypatch.setattr(ctx.source, reading, failing)
    path = tmp_path / "instantane.json"
    original = _export(tmp_path / "a.ttl", "--save-snapshot", path, "--no-strict")
    no_datahub()

    replay = _export(tmp_path / "b.ttl", "--from-snapshot", path, "--no-strict")

    assert f"IGNORÉ {DATAPRODUCT_URN} : réponse illisible" in original.stderr
    assert replay.stderr == original.stderr
    assert (tmp_path / "b.ttl").read_bytes() == (tmp_path / "a.ttl").read_bytes()


def test_a_reading_that_fails_once_is_replayed_as_such(tmp_path, ctx, no_datahub, monkeypatch):
    """Le premier jeu est illisible ; le suivant, qui relit le même asset, est exporté."""

    other = "urn:li:dataProduct:zzz"
    ctx.source.copy_data_product(other, title="Autre jeu")
    ctx.source.search_results = [DATAPRODUCT_URN, other]
    read = ctx.source.get_entity
    failures = [ValueError("réponse illisible")]

    def failing_once(urn, *args, **kwargs):
        if urn == ASSET_URN and failures:
            raise failures.pop()
        return read(urn, *args, **kwargs)

    monkeypatch.setattr(ctx.source, "get_entity", failing_once)
    path = tmp_path / "instantane.json"
    original = _export(tmp_path / "a.ttl", "--save-snapshot", path)
    no_datahub()

    replay = _export(tmp_path / "b.ttl", "--from-snapshot", path)

    assert replay.stderr == original.stderr
    assert (tmp_path / "b.ttl").read_bytes() == (tmp_path / "a.ttl").read_bytes()


def test_a_replay_says_which_reading_is_missing(tmp_path, snapshot):
    content = json.loads(snapshot.read_text(encoding="utf-8"))
    del content["entities"][ASSET_URN]
    snapshot.write_text(json.dumps(content), encoding="utf-8")
    output = tmp_path / "rejeu.ttl"

    result = _export(output, "--from-snapshot", snapshot)

    assert result.exit_code == 1
    assert f"{ASSET_URN} absent de l'instantané" in result.stderr
    assert not output.exists()


def test_a_search_in_a_snapshot_is_an_error(snapshot):
    """L'instantané ne garde pas les filtres d'origine : il ne peut pas y répondre."""

    replayed, _ = snapshot_module.load(snapshot.read_bytes())

    with pytest.raises(snapshot_module.SnapshotError, match="recherche DataHub absent"):
        replayed.find_data_product_urns(DataProductQuery())


def test_a_urn_the_exporter_cannot_read_is_replayed_as_such(tmp_path, ctx, no_datahub):
    """Refusée avant toute lecture : l'instantané n'en garde que la sélection."""

    urns = ["urn:li:corpuser:jdoe", "pas-une-urn"]
    path = tmp_path / "instantane.json"
    original = _export(tmp_path / "a.ttl", "--save-snapshot", path, *_repeat("--urn", urns))
    no_datahub()

    replay = _export(tmp_path / "b.ttl", "--from-snapshot", path)

    assert all(f"IGNORÉ {urn}" in original.stderr for urn in urns)
    assert replay.stderr == original.stderr
    assert json.loads(path.read_text(encoding="utf-8"))["entity_failures"] == {}


def test_a_snapshot_that_cannot_be_written_fails_the_command(tmp_path, ctx):
    output = tmp_path / "o.ttl"

    result = _export(output, "--save-snapshot", tmp_path, "--urn", DATAPRODUCT_URN)

    assert result.exit_code == 1
    assert "non écrit" in result.stderr
    assert output.is_file()


def test_a_text_without_utf8_form_is_kept(tmp_path, ctx, no_datahub):
    """Un jeu impossible à écrire en RDF se rejoue aussi."""

    ctx.source.data_product().set_title("Venues \ud800")
    path = tmp_path / "instantane.json"
    original = _export(tmp_path / "a.ttl", "--save-snapshot", path, "--urn", DATAPRODUCT_URN)
    no_datahub()

    replay = _export(tmp_path / "b.ttl", "--from-snapshot", path)

    assert "texte sans forme UTF-8" in original.stderr
    assert replay.stderr == original.stderr


_REPLAY = """
import sys
from dh_healthdcat.cli import app
app(["export-file", *sys.argv[1:]])
"""


@pytest.mark.parametrize("fmt", ["turtle", "json-ld", "n-triples"])
def test_the_replay_is_identical_in_another_process(tmp_path, snapshot, fmt):
    """D'un processus à l'autre, Python change l'ordre de parcours des ensembles, donc celui
    des triplets que rend rdflib."""

    contents = []
    for seed in ("1", "2"):
        output = tmp_path / f"rejeu-{seed}"
        subprocess.run(
            [
                *(sys.executable, "-c", _REPLAY, "--base-uri", BASE_URI, "--format", fmt),
                *("--from-snapshot", str(snapshot), "--output", str(output)),
            ],
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            check=False,  # code 1 : la sélection contient des jeux exclus
        )
        contents.append(output.read_bytes())

    assert contents[0] == contents[1]
