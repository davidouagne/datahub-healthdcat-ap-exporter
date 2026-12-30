"""cli.py — corps des commandes `export-file`/`validate`/`push-hdh` une fois
`--config`/la clé résolus (test_cli_push_config.py ne couvre que les sorties
d'erreur *antérieures à tout appel réseau*). `dh_healthdcat.cli.from_env` est
monkeypatché vers `tests/fixtures/fake_datahub.py::build_context` (hors
ligne, pas d'instance DataHub) ; `HdhClient.whoami`/`create_dataset`/
`update_dataset` sont monkeypatchés au niveau classe (pas de réseau HDH) —
jusqu'ici jamais exercés par la suite (issue #79)."""

from __future__ import annotations

import os

import httpx
import pytest
from rdflib import RDF, Graph
from typer.testing import CliRunner

import dh_healthdcat.cli as cli_module
from dh_healthdcat.emit.hdh_client import HdhAuthError, HdhClient, HdhClientError
from dh_healthdcat.emit.push_registry import PushRegistry
from dh_healthdcat.mapping.namespaces import DCAT, DCT
from dh_healthdcat.reader.graph import ReadContext
from dh_healthdcat.validate.shacl import validate_graph
from tests.fixtures.fake_datahub import (
    BASE_URI,
    DATAPRODUCT_URN,
    NONCONFORMING_DATAPRODUCT_URN,
    build_context,
)
from tests.fixtures.full_dataset import export

runner = CliRunner()


def _write_config(tmp_path, content: str = "profiles: {}\n"):
    path = tmp_path / "config.yml"
    path.write_text(content, encoding="utf-8")
    return path


# --------------------------------------------------------------------------
# export-file
# --------------------------------------------------------------------------


def test_export_file_writes_a_valid_dataproduct(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "from_env", build_context)
    output = tmp_path / "out.ttl"

    result = runner.invoke(
        cli_module.app,
        ["export-file", "--base-uri", BASE_URI, "--output", str(output), "--urn", DATAPRODUCT_URN],
    )

    assert result.exit_code == 0, result.output
    assert output.is_file()
    graph = Graph().parse(str(output), format="turtle")
    assert len(graph) > 0
    assert "Écrit" in result.output


CARDIO_URN = "urn:li:dataProduct:cardio:venues"
ONCO_URN = "urn:li:dataProduct:onco:venues"


def _export_cardio_and_onco(output, monkeypatch, *options: str):
    """Deux DataProducts dont les ids ne diffèrent que devant le « : » (#268)."""

    ctx = build_context()
    ctx.source.copy_data_product(CARDIO_URN, title="Cardiologie")
    ctx.source.copy_data_product(ONCO_URN, title="Oncologie")
    monkeypatch.setattr(cli_module, "from_env", lambda: ctx)
    args = ["export-file", "--base-uri", BASE_URI, "--output", str(output), *options]
    result = runner.invoke(cli_module.app, [*args, "--urn", CARDIO_URN, "--urn", ONCO_URN])
    assert result.exit_code == 0, result.output


def _title_by_identifier(graph: Graph) -> dict[str, str]:
    return {
        str(graph.value(node, DCT.identifier)): str(graph.value(node, DCT.title))
        for node in graph.subjects(RDF.type, DCAT.Dataset)
    }


BOTH_DATASETS = {
    "https://example.org/dataset/cardio:venues": "Cardiologie",
    "https://example.org/dataset/onco:venues": "Oncologie",
}


def test_ids_that_differ_before_a_colon_stay_distinct_in_one_file(tmp_path, monkeypatch):
    output = tmp_path / "out.ttl"

    _export_cardio_and_onco(output, monkeypatch)

    graph = Graph().parse(str(output), format="turtle")
    assert _title_by_identifier(graph) == BOTH_DATASETS
    assert validate_graph(graph).conforms is True


def test_ids_that_differ_before_a_colon_get_their_own_file(tmp_path, monkeypatch):
    _export_cardio_and_onco(tmp_path, monkeypatch, "--split-per-dataset")

    files = list(tmp_path.glob("*.ttl"))
    assert len(files) == 2
    graphs = [Graph().parse(str(file), format="turtle") for file in files]
    assert _title_by_identifier(graphs[0]) | _title_by_identifier(graphs[1]) == BOTH_DATASETS


UPPER_URN = "urn:li:dataProduct:Venues"
LOWER_URN = "urn:li:dataProduct:venues"


def _search_finds_homonyms(monkeypatch, found: tuple[str, str]) -> None:
    """La recherche DataHub rend ces deux homonymes à la casse près, dans cet ordre."""

    ctx = build_context()
    ctx.source.copy_data_product(UPPER_URN, title="Majuscule")
    ctx.source.copy_data_product(LOWER_URN, title="Minuscule")
    ctx.source.search_results = list(found)
    monkeypatch.setattr(cli_module, "from_env", lambda: ctx)


SEARCH_ORDERS = pytest.mark.parametrize(
    "found", [(UPPER_URN, LOWER_URN), (LOWER_URN, UPPER_URN)], ids=["trie", "inverse"]
)


@SEARCH_ORDERS
def test_same_dataset_keeps_the_file_whatever_the_search_order(tmp_path, monkeypatch, found):
    _search_finds_homonyms(monkeypatch, found)
    args = ["export-file", "--base-uri", BASE_URI, "--output", str(tmp_path)]

    result = runner.invoke(cli_module.app, [*args, "--split-per-dataset"])

    assert result.exit_code == 1  # le second homonyme est refusé
    (file,) = tmp_path.glob("*.ttl")
    assert file.name == "Venues.ttl"
    assert list(_title_by_identifier(Graph().parse(file, format="turtle")).values()) == [
        "Majuscule"
    ]


@SEARCH_ORDERS
def test_push_hdh_sends_in_the_same_order_whatever_the_search_order(tmp_path, monkeypatch, found):
    _search_finds_homonyms(monkeypatch, found)
    sent: list[str] = []

    def create_dataset(self, turtle):
        sent.extend(_title_by_identifier(Graph().parse(data=turtle, format="turtle")).values())
        return f"hdh-{len(sent)}"

    monkeypatch.setattr(HdhClient, "whoami", lambda self: {"role": "data-provider"})
    monkeypatch.setattr(HdhClient, "create_dataset", create_dataset)
    args = ["push-hdh", "--base-uri", BASE_URI, "--hdh-url", "https://hdh.test"]
    args += ["--api-key", "mdc_x", "--config", str(_write_config(tmp_path))]

    result = runner.invoke(cli_module.app, [*args, "--state-file", str(tmp_path / "state.json")])

    assert result.exit_code == 0, result.output
    assert sent == ["Majuscule", "Minuscule"]


def test_export_file_default_selection_mixes_outcomes_and_exits_1(tmp_path, monkeypatch):
    """Sans --urn : les trois DataProducts de build_context() (valide,
    illisible, non conforme) — cf. IGNORÉ/exclu/"Écrit" dans le même run."""

    monkeypatch.setattr(cli_module, "from_env", build_context)
    output = tmp_path / "out.ttl"

    result = runner.invoke(
        cli_module.app, ["export-file", "--base-uri", BASE_URI, "--output", str(output)]
    )

    assert result.exit_code == 1
    assert "IGNORÉ" in result.output  # DataProduct illisible
    assert "non conforme SHACL" in result.output  # DataProduct non conforme
    assert "exclu de l'export" in result.output
    assert output.is_file()  # le jeu valide, lui, a bien été écrit
    assert "2 exclu(s)" in result.output


def test_export_file_nothing_valid_writes_no_file_and_exits_1(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "from_env", build_context)
    output = tmp_path / "out.ttl"

    result = runner.invoke(
        cli_module.app,
        [
            "export-file",
            "--base-uri",
            BASE_URI,
            "--output",
            str(output),
            "--urn",
            NONCONFORMING_DATAPRODUCT_URN,
        ],
    )

    assert result.exit_code == 1
    assert "Export non écrit" in result.output
    assert not output.exists()


def test_export_file_split_per_dataset_writes_one_file(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "from_env", build_context)
    out_dir = tmp_path / "out"
    out_dir.mkdir()

    result = runner.invoke(
        cli_module.app,
        [
            "export-file",
            "--base-uri",
            BASE_URI,
            "--output",
            str(out_dir),
            "--urn",
            DATAPRODUCT_URN,
            "--split-per-dataset",
        ],
    )

    assert result.exit_code == 0, result.output
    written = list(out_dir.glob("*.ttl"))
    assert len(written) == 1
    assert "jeu(x) écrit(s)" in result.output


def test_export_file_urn_with_tag_triggers_the_precedence_warning(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "from_env", build_context)
    output = tmp_path / "out.ttl"

    result = runner.invoke(
        cli_module.app,
        [
            "export-file",
            "--base-uri",
            BASE_URI,
            "--output",
            str(output),
            "--urn",
            DATAPRODUCT_URN,
            "--tag",
            "eds",
        ],
    )

    assert "--urn est prioritaire" in result.output


def test_export_file_invalid_tag_mode_exits_2(monkeypatch):
    monkeypatch.setattr(cli_module, "from_env", build_context)

    result = runner.invoke(
        cli_module.app,
        [
            "export-file",
            "--base-uri",
            BASE_URI,
            "--output",
            "unused.ttl",
            "--tag",
            "eds",
            "--tag-mode",
            "bogus",
        ],
    )

    assert result.exit_code == 2
    assert "tag_mode invalide" in result.output


def test_export_file_no_match_exits_1_and_writes_nothing(tmp_path, monkeypatch):
    class _EmptyGraph:
        def get_urns_by_filter(self, *, entity_types=None, extra_or_filters=None):
            return []

    monkeypatch.setattr(cli_module, "from_env", lambda: ReadContext(source=_EmptyGraph()))
    output = tmp_path / "out.ttl"

    result = runner.invoke(
        cli_module.app,
        ["export-file", "--base-uri", BASE_URI, "--output", str(output), "--domain", "eds"],
    )

    assert result.exit_code == 1
    assert "Aucun DataProduct ne correspond" in result.output
    assert not output.exists()


# --------------------------------------------------------------------------
# validate
# --------------------------------------------------------------------------


def test_validate_conformant_file_exits_0(tmp_path):
    path = tmp_path / "complet.ttl"
    export("PUBLIC").serialize(path, format="turtle")

    result = runner.invoke(cli_module.app, ["validate", str(path)])

    assert result.exit_code == 0, result.output
    assert "Conforme à HealthDCAT-AP Release 8" in result.output
    assert "avertissement(s), non bloquant(s)" in result.output


def test_validate_empty_file_exits_1(tmp_path):
    path = tmp_path / "vide.ttl"
    path.write_text("# aucun jeu de données\n", encoding="utf-8")

    result = runner.invoke(cli_module.app, ["validate", str(path)])

    assert result.exit_code == 1
    assert "dcat:Dataset" in result.output


def test_validate_nonconformant_file_exits_1(tmp_path):
    path = tmp_path / "invalid.ttl"
    path.write_text(
        "@prefix dcat: <http://www.w3.org/ns/dcat#> .\n<urn:test:dataset> a dcat:Dataset .\n",
        encoding="utf-8",
    )

    result = runner.invoke(cli_module.app, ["validate", str(path)])

    assert result.exit_code == 1
    assert "Non conforme" in result.output


def test_validate_unparseable_file_exits_2(tmp_path):
    path = tmp_path / "broken.ttl"
    path.write_text("ceci n'est pas du turtle valide {{{", encoding="utf-8")

    result = runner.invoke(cli_module.app, ["validate", str(path)])

    assert result.exit_code == 2
    assert "Impossible de lire" in result.output


def test_validate_explicit_format_overrides_extension_based_detection(tmp_path):
    path = tmp_path / "data.export"  # extension non reconnue par rdflib
    path.write_text(
        "<urn:test:dataset> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> "
        "<http://www.w3.org/ns/dcat#Dataset> .\n",
        encoding="utf-8",
    )

    result = runner.invoke(cli_module.app, ["validate", str(path), "--format", "n-triples"])

    assert result.exit_code in (0, 1)  # peu importe la conformité : ce qui compte, c'est le parse
    assert "Impossible de lire" not in result.output


# --------------------------------------------------------------------------
# push-hdh
# --------------------------------------------------------------------------


def test_push_hdh_creates_a_new_dataproduct(tmp_path, monkeypatch):
    config = _write_config(tmp_path)
    monkeypatch.setattr(cli_module, "from_env", build_context)
    monkeypatch.setattr(HdhClient, "whoami", lambda self: {"role": "data-provider"})
    created = []
    monkeypatch.setattr(
        HdhClient,
        "create_dataset",
        lambda self, turtle: created.append(turtle) or "hdh-new-1",
    )

    result = runner.invoke(
        cli_module.app,
        [
            "push-hdh",
            "--base-uri",
            BASE_URI,
            "--hdh-url",
            "https://hdh.test",
            "--api-key",
            "mdc_x",
            "--config",
            str(config),
            "--urn",
            DATAPRODUCT_URN,
            "--state-file",
            str(tmp_path / "state.json"),
        ],
    )

    assert result.exit_code == 0, result.output
    assert len(created) == 1
    assert "créé" in result.output
    assert "Connecté à https://hdh.test" in result.output


def test_push_hdh_dry_run_never_calls_create_dataset(tmp_path, monkeypatch):
    config = _write_config(tmp_path)
    monkeypatch.setattr(cli_module, "from_env", build_context)
    monkeypatch.setattr(HdhClient, "whoami", lambda self: {"role": "data-provider"})

    def _fail(self, *a, **kw):
        raise AssertionError("create_dataset ne doit pas être appelé en --dry-run")

    monkeypatch.setattr(HdhClient, "create_dataset", _fail)

    result = runner.invoke(
        cli_module.app,
        [
            "push-hdh",
            "--base-uri",
            BASE_URI,
            "--hdh-url",
            "https://hdh.test",
            "--api-key",
            "mdc_x",
            "--config",
            str(config),
            "--urn",
            DATAPRODUCT_URN,
            "--state-file",
            str(tmp_path / "state.json"),
            "--dry-run",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "[dry-run]" in result.output


def _known_dataset(state_path, hdh_id: str) -> None:
    registry = PushRegistry.open(state_path, instance="https://hdh.test")
    registry.send(DATAPRODUCT_URN, "ancien", lambda known: hdh_id)


def test_push_hdh_updates_a_known_dataproduct(tmp_path, monkeypatch):
    config = _write_config(tmp_path)
    state_path = tmp_path / "state.json"
    _known_dataset(state_path, "existing-id")
    monkeypatch.setattr(cli_module, "from_env", build_context)
    monkeypatch.setattr(HdhClient, "whoami", lambda self: {"role": "data-provider"})
    monkeypatch.setattr(HdhClient, "update_dataset", lambda self, original_id, turtle: original_id)

    result = runner.invoke(
        cli_module.app,
        [
            "push-hdh",
            "--base-uri",
            BASE_URI,
            "--hdh-url",
            "https://hdh.test",
            "--api-key",
            "mdc_x",
            "--config",
            str(config),
            "--urn",
            DATAPRODUCT_URN,
            "--state-file",
            str(state_path),
        ],
    )

    assert result.exit_code == 0, result.output
    assert "mis à jour" in result.output


def test_push_hdh_default_selection_reports_unreadable_and_rejected(tmp_path, monkeypatch):
    config = _write_config(tmp_path)
    monkeypatch.setattr(cli_module, "from_env", build_context)
    monkeypatch.setattr(HdhClient, "whoami", lambda self: {"role": "data-provider"})
    monkeypatch.setattr(HdhClient, "create_dataset", lambda self, turtle: "hdh-new-1")

    result = runner.invoke(
        cli_module.app,
        [
            "push-hdh",
            "--base-uri",
            BASE_URI,
            "--hdh-url",
            "https://hdh.test",
            "--api-key",
            "mdc_x",
            "--config",
            str(config),
            "--state-file",
            str(tmp_path / "state.json"),
        ],
    )

    assert result.exit_code == 1
    assert "IGNORÉ" in result.output  # DataProduct illisible
    assert "invalide" in result.output  # DataProduct non conforme rejeté


def test_push_hdh_push_failure_does_not_abort_and_exits_1(tmp_path, monkeypatch):
    config = _write_config(tmp_path)
    monkeypatch.setattr(cli_module, "from_env", build_context)
    monkeypatch.setattr(HdhClient, "whoami", lambda self: {"role": "data-provider"})

    def _fail(self, turtle):
        raise HdhClientError(500, "échec simulé")

    monkeypatch.setattr(HdhClient, "create_dataset", _fail)

    result = runner.invoke(
        cli_module.app,
        [
            "push-hdh",
            "--base-uri",
            BASE_URI,
            "--hdh-url",
            "https://hdh.test",
            "--api-key",
            "mdc_x",
            "--config",
            str(config),
            "--urn",
            DATAPRODUCT_URN,
            "--state-file",
            str(tmp_path / "state.json"),
        ],
    )

    assert result.exit_code == 1
    assert "ÉCHEC" in result.output


def test_push_hdh_invalid_api_key_exits_1_before_any_selection(tmp_path, monkeypatch):
    config = _write_config(tmp_path)

    def _unauthorized(self):
        raise HdhAuthError(401, "clé invalide")

    monkeypatch.setattr(HdhClient, "whoami", _unauthorized)

    result = runner.invoke(
        cli_module.app,
        [
            "push-hdh",
            "--base-uri",
            BASE_URI,
            "--hdh-url",
            "https://hdh.test",
            "--api-key",
            "mdc_bad",
            "--config",
            str(config),
            "--state-file",
            str(tmp_path / "state.json"),
        ],
    )

    assert result.exit_code == 1
    assert "Clé API invalide" in result.output


# --------------------------------------------------------------------------
# main()
# --------------------------------------------------------------------------


def test_main_runs_the_typer_app(monkeypatch):
    import pytest

    monkeypatch.setattr("sys.argv", ["dh-healthdcat", "--help"])

    with pytest.raises(SystemExit) as exc_info:
        cli_module.main()
    assert exc_info.value.code == 0


def test_push_hdh_unreadable_whoami_does_not_blame_the_key(tmp_path, monkeypatch):
    """#269 : une page HTML à la place du JSON, par exemple servie par un proxy."""

    config = _write_config(tmp_path)
    monkeypatch.setattr(
        httpx, "get", lambda url, **kw: httpx.Response(200, text="<html>Portail</html>")
    )
    options = {
        "--base-uri": BASE_URI,
        "--hdh-url": "https://hdh.test",
        "--api-key": "mdc_x",
        "--config": str(config),
        "--urn": DATAPRODUCT_URN,
    }

    result = runner.invoke(cli_module.app, ["push-hdh", *(x for kv in options.items() for x in kv)])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)  # pas de trace Python
    assert "Vérification de la clé API impossible" in result.output
    assert "réponse illisible" in result.output
    assert "Clé API invalide" not in result.output


# --- Format et écriture (#271) -------------------------------------------------


@pytest.mark.parametrize("options", [(), ("--split-per-dataset",)])
def test_export_file_refuses_an_unknown_format_before_reading_datahub(
    tmp_path, monkeypatch, options
):
    def never_called():
        raise AssertionError("DataHub ne doit pas être appelé")

    monkeypatch.setattr(cli_module, "from_env", never_called)
    args = ["export-file", "--base-uri", BASE_URI, "--output", str(tmp_path / "out")]

    result = runner.invoke(cli_module.app, [*args, "--format", "rdfxml", *options])

    assert result.exit_code == 2
    assert isinstance(result.exception, SystemExit)  # pas de trace Python
    for accepted in ("turtle", "json-ld", "n-triples"):
        assert accepted in result.output


def test_validate_refuses_an_unknown_format(tmp_path):
    path = tmp_path / "jeu.ttl"
    export("PUBLIC").serialize(str(path), format="turtle")

    result = runner.invoke(cli_module.app, ["validate", str(path), "--format", "rdfxml"])

    assert result.exit_code == 2
    assert "n-triples" in result.output


@pytest.mark.parametrize("strict", ["--strict", "--no-strict"])
def test_export_file_that_cannot_be_written_is_an_error_without_a_traceback(
    tmp_path, monkeypatch, strict
):
    """`--output` désigne un dossier existant : un fichier unique ne peut pas y être écrit."""

    monkeypatch.setattr(cli_module, "from_env", build_context)
    args = ["export-file", "--base-uri", BASE_URI, "--output", str(tmp_path), strict]

    result = runner.invoke(cli_module.app, [*args, "--urn", DATAPRODUCT_URN])

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "Export non écrit" in result.output
    assert list(tmp_path.iterdir()) == []


def _push_two(tmp_path, monkeypatch, state_path, *options):
    """Envoi de deux jeux valides, avec un HDH qui accepte tout."""

    other_urn = "urn:li:dataProduct:autre"

    def context():
        ctx = build_context()
        ctx.source.copy_data_product(other_urn, title="Autre jeu")
        return ctx

    monkeypatch.setattr(cli_module, "from_env", context)
    monkeypatch.setattr(HdhClient, "whoami", lambda self: {"role": "data-provider"})
    created = []
    monkeypatch.setattr(
        HdhClient, "create_dataset", lambda self, turtle: created.append(turtle) or "hdh-new-1"
    )
    monkeypatch.setattr(HdhClient, "update_dataset", lambda self, original_id, turtle: original_id)
    args = ["push-hdh", "--base-uri", BASE_URI, "--hdh-url", "https://hdh.test"]
    args += ["--api-key", "mdc_x", "--config", str(_write_config(tmp_path))]
    args += [
        "--urn",
        DATAPRODUCT_URN,
        "--urn",
        other_urn,
        "--state-file",
        str(state_path),
        *options,
    ]
    return runner.invoke(cli_module.app, args), created


def _lock_state(monkeypatch, *, writes_before: int = 0):
    replace, writes = os.replace, []

    def locked(src, dst):
        if len(writes) == writes_before:
            raise PermissionError(13, "fichier verrouillé")
        writes.append(dst)
        replace(src, dst)

    monkeypatch.setattr("os.replace", locked)


def test_push_hdh_shows_the_id_that_could_not_be_recorded(tmp_path, monkeypatch):
    _lock_state(monkeypatch, writes_before=1)  # la note de la création

    result, created = _push_two(tmp_path, monkeypatch, tmp_path / "state.json")

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)  # pas de trace Python
    assert len(created) == 1
    # Recopié tel quel, l'exemple affiché est un état de poussée valide.
    start, end = result.output.index("{\n"), result.output.rindex("}") + 1
    repaired = tmp_path / "repare.json"
    repaired.write_text(result.output[start:end], encoding="utf-8")
    registry = PushRegistry.open(repaired, instance="https://hdh.test")
    assert registry.hdh_id_for(DATAPRODUCT_URN) == "hdh-new-1"
    assert "fichier verrouillé" in result.output
    assert "double" not in result.output  # la création reste notée : rien ne la refera
    assert "1 jeu(x) suivant(s) non traité(s)" in result.output


@pytest.mark.parametrize("option", [[], ["--dry-run"]])
def test_push_hdh_says_how_to_solve_an_unconfirmed_creation(tmp_path, monkeypatch, option):
    """#364 : la commande précédente a été interrompue pendant la création."""

    def interrupted(known_id):
        raise KeyboardInterrupt

    state_path = tmp_path / "state.json"
    registry = PushRegistry.open(state_path, instance="https://hdh.test")
    with pytest.raises(KeyboardInterrupt):
        registry.send(DATAPRODUCT_URN, "envoyé", interrupted)
    before = state_path.read_bytes()

    result, created = _push_two(tmp_path, monkeypatch, state_path, *option)

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert len(created) == (0 if option else 1)  # l'autre jeu
    assert "Venues et sejours des patients" in result.output
    assert registry.unconfirmed_since(DATAPRODUCT_URN) in result.output
    assert str(state_path) in result.output
    # Recopié tel quel, l'exemple affiché lève le blocage.
    start, end = result.output.index("{\n"), result.output.index("\n}\n") + 2
    repaired = tmp_path / "repare.json"
    repaired.write_text(result.output[start:end], encoding="utf-8")
    assert PushRegistry.open(repaired, instance="https://hdh.test").hdh_id_for(DATAPRODUCT_URN)
    assert f"S'il n'existe pas, retirez \"{DATAPRODUCT_URN}\"" in result.output
    if option:
        assert state_path.read_bytes() == before


def test_push_hdh_does_not_mention_duplicates_after_an_update(tmp_path, monkeypatch):
    state_path = tmp_path / "state.json"
    _known_dataset(state_path, "id-connu")
    _lock_state(monkeypatch)

    result, created = _push_two(tmp_path, monkeypatch, state_path)

    assert result.exit_code == 1
    assert created == []
    assert "id-connu" in result.output
    assert DATAPRODUCT_URN in result.output
    assert "fichier verrouillé" in result.output
    assert "double" not in result.output


def test_push_hdh_refuses_an_unusable_state_before_sending(tmp_path, monkeypatch):
    state_path = tmp_path / "state.json"
    state_path.write_text("{tronqué", encoding="utf-8")

    result, created = _push_two(tmp_path, monkeypatch, state_path)

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert created == []
    assert str(state_path) in result.output
    assert state_path.read_text(encoding="utf-8") == "{tronqué"


def test_push_hdh_does_not_advise_repairing_a_state_it_cannot_read(tmp_path, monkeypatch):
    """#359 : le fichier n'est pas en cause, comme pour un S3 inaccessible."""

    (tmp_path / "state.json").mkdir()

    result, created = _push_two(tmp_path, monkeypatch, tmp_path / "state.json")

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert created == []
    assert "Aucun jeu envoyé" in result.output
    assert "inaccessible" in result.output
    assert "Corrigez ce fichier" not in result.output
