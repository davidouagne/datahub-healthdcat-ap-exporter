"""emit/files.py : écriture d'un export, en un fichier ou un par jeu (#271)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from rdflib import RDF, Graph, Literal, URIRef

from dh_healthdcat.emit.files import ExportFormat, FileReport, write_export
from dh_healthdcat.mapping.namespaces import DCAT, DCT
from dh_healthdcat.model import HealthDataset


def _jeu(dataset_id: str, title: str) -> tuple[HealthDataset, Graph]:
    dataset = HealthDataset(
        source_urn=f"urn:li:dataProduct:{dataset_id}",
        dataset_id=dataset_id,
        identifier=f"https://example.org/dataset/{dataset_id}",
        title=title,
        description="",
    )
    graph = Graph()
    node = URIRef(f"urn:test:{title.replace(' ', '-')}")
    graph.add((node, RDF.type, DCAT.Dataset))
    graph.add((node, DCT.title, Literal(title, lang="fr")))
    return dataset, graph


def _write(
    output: Path, *jeux: tuple[HealthDataset, Graph], split: bool, fmt=ExportFormat.TURTLE
) -> list[FileReport]:
    return list(write_export(jeux, output, fmt=fmt, split=split))


def _titles(path: Path, fmt: ExportFormat = ExportFormat.TURTLE) -> set[str]:
    graph = Graph().parse(str(path), format=fmt.rdflib_name)
    return {str(title) for title in graph.objects(None, DCT.title)}


@pytest.mark.parametrize("fmt", ExportFormat)
def test_one_file_holds_every_dataset(tmp_path, fmt):
    output = tmp_path / "sous" / "dossier" / "export"  # dossiers créés au besoin

    [report] = _write(output, _jeu("a", "Jeu A"), _jeu("b", "Jeu B"), split=False, fmt=fmt)

    assert report == FileReport(output, titles=("Jeu A", "Jeu B"), triples=4)
    assert _titles(output, fmt) == {"Jeu A", "Jeu B"}


@pytest.mark.parametrize(
    ("fmt", "extension"),
    [
        (ExportFormat.TURTLE, ".ttl"),
        (ExportFormat.JSON_LD, ".jsonld"),
        (ExportFormat.N_TRIPLES, ".nt"),
    ],
)
def test_split_writes_one_file_per_dataset(tmp_path, fmt, extension):
    reports = _write(tmp_path, _jeu("a", "Jeu A"), _jeu("b", "Jeu B"), split=True, fmt=fmt)

    a, b = tmp_path / f"a{extension}", tmp_path / f"b{extension}"
    assert reports == [
        FileReport(a, titles=("Jeu A",), triples=2),
        FileReport(b, titles=("Jeu B",), triples=2),
    ]
    assert _titles(a, fmt) == {"Jeu A"}
    assert _titles(b, fmt) == {"Jeu B"}


@pytest.mark.parametrize("split", [True, False])
def test_nothing_to_write_creates_no_file(tmp_path, split):
    assert _write(tmp_path / "out", split=split) == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("dataset_id", "name"),
    [
        ("a?b", "a%3Fb"),
        ("a*b", "a%2Ab"),
        ("a:b", "a%3Ab"),
        ("../a", "..%2Fa"),
        ("a%3Ab", "a%253Ab"),
    ],
)
def test_split_escapes_ids_that_are_not_file_names(tmp_path, dataset_id, name):
    output = tmp_path / "out"

    [report] = _write(output, _jeu(dataset_id, "Jeu"), split=True)

    assert report.path == output / f"{name}.ttl"
    assert report.path.is_file()
    assert [p.name for p in tmp_path.iterdir()] == ["out"]  # rien hors du dossier demandé


def test_split_continues_after_a_file_that_cannot_be_written(tmp_path):
    too_long = _jeu("a" * 300, "Nom trop long")

    failed, written = _write(tmp_path, too_long, _jeu("b", "Jeu B"), split=True)

    assert failed.titles == ("Nom trop long",)
    assert failed.error
    assert written.error is None
    assert _titles(tmp_path / "b.ttl") == {"Jeu B"}


def test_one_file_that_cannot_be_written_is_reported(tmp_path):
    """La destination est un dossier existant."""

    [report] = _write(tmp_path, _jeu("a", "Jeu A"), split=False)

    assert report.error == f"{tmp_path} est un dossier, pas un fichier"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("other_id", ["VENUES", "Venues"])
def test_split_refuses_two_datasets_with_the_same_file_name(tmp_path, other_id):
    """Windows et macOS ignorent la casse : le second fichier écraserait le premier."""

    first, second = _write(tmp_path, _jeu("venues", "Cardio"), _jeu(other_id, "Onco"), split=True)

    assert first.error is None
    assert second.titles == ("Onco",)
    assert second.error is not None
    assert '"Cardio"' in second.error
    assert [_titles(p) for p in tmp_path.iterdir()] == [{"Cardio"}]


def test_a_file_that_was_not_written_does_not_keep_its_name(tmp_path, monkeypatch):
    write_bytes = Path.write_bytes
    failures = iter([OSError("disque plein")])

    def fail_once(path: Path, content: bytes) -> int:
        for failure in failures:
            raise failure
        return write_bytes(path, content)

    monkeypatch.setattr(Path, "write_bytes", fail_once)

    first, second = _write(tmp_path, _jeu("venues", "Cardio"), _jeu("VENUES", "Onco"), split=True)

    assert first.error == "disque plein"
    assert second.error is None


def test_split_replaces_the_files_of_a_previous_export(tmp_path):
    _write(tmp_path, _jeu("a", "Ancien titre"), split=True)

    [report] = _write(tmp_path, _jeu("a", "Nouveau titre"), split=True)

    assert report.error is None
    assert _titles(tmp_path / "a.ttl") == {"Nouveau titre"}


def test_same_dataset_selected_twice_is_not_a_conflict(tmp_path):
    reports = _write(tmp_path, _jeu("a", "Jeu A"), _jeu("a", "Jeu A"), split=True)

    assert [r.error for r in reports] == [None, None]


def test_split_writes_each_file_before_reading_the_next_dataset(tmp_path):
    """Un export interrompu garde les jeux déjà traités."""

    def jeux() -> Iterator[tuple[HealthDataset, Graph]]:
        yield _jeu("a", "Jeu A")
        assert (tmp_path / "a.ttl").is_file()
        yield _jeu("b", "Jeu B")

    assert len(list(write_export(jeux(), tmp_path, fmt=ExportFormat.TURTLE, split=True))) == 2
