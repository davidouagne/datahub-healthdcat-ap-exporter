"""Sens des dépendances entre les parties du paquet (ADR-0009, #362).

Une partie est un module ou un dossier à la racine du paquet. `ALLOWED` dit de quoi chacune peut
dépendre ; les imports internes à une partie sont libres. Imports différés, relatifs ou réservés
aux types compris."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest
from pytestarch import EvaluableArchitecture, Rule, get_evaluable_architecture

import dh_healthdcat


@dataclass(frozen=True)
class AllBut:
    """Toutes les parties, sauf `names`. Ses permissions inutiles ne sont pas cherchées."""

    names: frozenset[str] = frozenset()


ALL_BUT_COMMANDS = AllBut(frozenset({"cli", "assembly", "config"}))

# `mapping.namespaces` : ce module de `mapping`, et aucun autre. À importer par
# `from dh_healthdcat.mapping.namespaces import …` : `from dh_healthdcat.mapping import
# namespaces` compte aussi comme un import de `mapping`, donc refusé.
ALLOWED: dict[str, set[str] | AllBut] = {
    "model": set(),
    "sp": set(),
    "iri": set(),
    "hdh_catalog": set(),
    "vocabularies": {"model"},
    "sp_definitions": {"sp", "vocabularies"},
    "config": {"iri"},
    "reader": {"model", "sp", "iri", "vocabularies", "sp_definitions"},
    "mapping": {"model", "sp", "vocabularies"},
    "validate": set(),
    "emit": {"model", "config", "mapping.namespaces", "hdh_catalog"},
    "selection": {"reader"},
    "datahub_version": {"reader"},
    "pipeline": ALL_BUT_COMMANDS,
    "verification": ALL_BUT_COMMANDS,
    "assembly": {"reader", "emit", "hdh_catalog"},
    "cli": AllBut(),
}
# Bibliothèque ou module → seul module qui l'importe.
CONFINED = {
    "datahub": "reader.graph",  # ADR-0004 § 4
    "dh_healthdcat.emit.hdh_client": "assembly",  # les autres ne voient que `HdhCatalog`
}


def problems(
    package: Path,
    allowed: Mapping[str, set[str] | AllBut],
    confined: Mapping[str, str] | None = None,
) -> list[str]:
    """Écarts entre les imports de `package` et la liste. Chacun nomme le module fautif et
    l'import refusé."""

    imports = get_evaluable_architecture(package, package, exclude_external_libraries=False)
    parts = _parts(package)
    found = [f"{part} : partie absente de la liste" for part in sorted(parts - set(allowed))]
    found += [f"{part} : partie inconnue du paquet" for part in sorted(set(allowed) - parts)]
    if (package / "__init__.py").read_text(encoding="utf-8").strip():
        found.append("__init__ : doit rester vide")
    for part in sorted(parts & set(allowed)):
        permitted = allowed[part]
        if isinstance(permitted, AllBut):
            permitted = parts - permitted.names
        else:
            found += _unused(imports, package.name, part, permitted)
        found += _refused(imports, package.name, part, parts - {part}, permitted)
    for confined_name, only in (confined or {}).items():
        found += _outside(imports, package.name, confined_name, only)
    return found


def _parts(package: Path) -> set[str]:
    """Modules et dossiers à la racine, même sans `__init__.py`."""

    paths = [path.relative_to(package) for path in package.rglob("*.py")]
    return {path.parts[0].removesuffix(".py") for path in paths} - {"__init__"}


def _refused(
    imports: EvaluableArchitecture, root: str, part: str, others: set[str], permitted: set[str]
) -> Iterator[str]:
    """Une partie dont un seul module est permis est contrôlée en entier, sauf ce module."""

    fine = tuple(f'imports "{root}.{name}".' for name in permitted if "." in name)
    for name in sorted(others - permitted):
        subject = Rule().modules_that().are_named(f"{root}.{part}")
        rule = subject.should_not().import_modules_that().are_named(f"{root}.{name}")
        yield from (failure for failure in _failures(rule, imports) if not failure.endswith(fine))


def _unused(
    imports: EvaluableArchitecture, root: str, part: str, permitted: set[str]
) -> Iterator[str]:
    for name in sorted(permitted):
        if f"{root}.{name}" not in imports.modules:
            yield f"permission inutile : {part} -> {name}, module inconnu"
            continue
        subject = Rule().modules_that().are_named(f"{root}.{part}")
        rule = subject.should().import_modules_that().are_named(f"{root}.{name}")
        for failure in _failures(rule, imports):
            yield f"permission inutile : {failure}"


def _outside(imports: EvaluableArchitecture, root: str, confined: str, only: str) -> Iterator[str]:
    names = [m for m in imports.modules if m == confined or m.startswith(f"{confined}.")]
    inside = [m for m in imports.modules if m.startswith(f"{root}.") and m != f"{root}.{only}"]
    packages = {m.rpartition(".")[0] for m in imports.modules}
    for module in sorted(set(inside) - packages):
        for name in sorted(names):
            subject = Rule().modules_that().are_named(module)
            rule = subject.should_not().import_modules_that().are_named(name)
            yield from _failures(rule, imports)


def _failures(rule: Rule, imports: EvaluableArchitecture) -> Iterator[str]:
    try:
        rule.assert_applies(imports)
    except AssertionError as error:
        yield from dict.fromkeys(str(error).splitlines())


def test_the_package_follows_the_list():
    package = Path(dh_healthdcat.__file__).parent

    assert problems(package, ALLOWED, CONFINED) == []


# --- Ce que le contrôle détecte -------------------------------------------------

LIST: dict[str, set[str] | AllBut] = {"bas": set(), "milieu": {"bas"}, "haut": {"milieu.permis"}}


@pytest.fixture
def package(tmp_path):
    """Petit paquet qui suit `LIST`."""

    root = tmp_path / "paquet"
    sources = {
        "__init__.py": "",
        "bas.py": "",
        "milieu/__init__.py": "",
        "milieu/permis.py": "from paquet.bas import a",
        "milieu/autre.py": "from paquet.milieu import permis",
        "haut.py": "from paquet.milieu.permis import a",
    }
    for name, source in sources.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return root


def test_a_package_that_follows_the_list_has_no_problem(package):
    assert problems(package, LIST) == []


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("from paquet.milieu.permis import a", id="direct"),
        pytest.param("import paquet.milieu.permis", id="import du module"),
        pytest.param("def f():\n    from paquet.milieu.permis import a", id="différé"),
        pytest.param(
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n    from paquet.milieu.permis import a",
            id="réservé aux types",
        ),
        pytest.param("from paquet import milieu", id="depuis le paquet"),
        pytest.param("from .milieu import permis", id="relatif"),
        pytest.param("from . import milieu", id="relatif, depuis le paquet"),
    ],
)
def test_a_refused_import_names_the_module_and_the_import(package, source):
    (package / "bas.py").write_text(source, encoding="utf-8")

    found = problems(package, LIST)

    assert found
    assert all(problem.startswith('"paquet.bas" imports "paquet.milieu') for problem in found)


@pytest.mark.parametrize(
    "source", ["from paquet.milieu.autre import a", "from paquet.milieu import autre"]
)
def test_only_the_listed_module_of_a_part_can_be_imported(package, source):
    with (package / "haut.py").open("a", encoding="utf-8") as file:
        file.write(f"\n{source}\n")

    assert '"paquet.haut" imports "paquet.milieu.autre".' in problems(package, LIST)


def test_a_part_cannot_be_imported_whole_when_only_one_module_is_listed(package):
    with (package / "haut.py").open("a", encoding="utf-8") as file:
        file.write("\nfrom paquet import milieu\n")

    assert problems(package, LIST) == ['"paquet.haut" imports "paquet.milieu".']


def test_a_permission_must_name_a_module_of_the_package(package):
    listed = {**LIST, "milieu": {"bas", "ancien"}}

    assert problems(package, listed) == ["permission inutile : milieu -> ancien, module inconnu"]


def test_a_part_must_be_in_the_list(package):
    (package / "nouveau.py").write_text("", encoding="utf-8")

    assert problems(package, LIST) == ["nouveau : partie absente de la liste"]


def test_a_folder_without_init_is_a_part_too(package):
    (package / "nouveau").mkdir()
    (package / "nouveau" / "module.py").write_text("", encoding="utf-8")

    assert problems(package, LIST) == ["nouveau : partie absente de la liste"]


def test_the_root_of_the_package_must_stay_empty(package):
    """Sinon une partie pourrait y prendre ce qu'elle n'a pas le droit d'importer."""

    (package / "__init__.py").write_text("from paquet.haut import a", encoding="utf-8")

    assert "__init__ : doit rester vide" in problems(package, LIST)


def test_a_listed_part_must_exist(package):
    assert problems(package, {**LIST, "ancien": set()}) == ["ancien : partie inconnue du paquet"]


def test_a_permission_must_be_used(package):
    (package / "milieu" / "permis.py").write_text("", encoding="utf-8")

    assert problems(package, LIST) == [
        'permission inutile : "paquet.milieu" does not import "paquet.bas".'
    ]


@pytest.mark.parametrize("name", ["cli", "assembly", "config"])
def test_an_open_part_cannot_import_the_commands(package, name):
    (package / f"{name}.py").write_text("", encoding="utf-8")
    (package / "pipeline.py").write_text(
        f"from paquet import {name}\nfrom paquet.bas import a", encoding="utf-8"
    )

    listed = {**LIST, name: set(), "pipeline": ALL_BUT_COMMANDS}

    assert problems(package, listed) == [f'"paquet.pipeline" imports "paquet.{name}".']


@pytest.mark.parametrize(
    "source", ["import datahub", "def f():\n    from datahub.metadata import schema_classes"]
)
def test_a_confined_library_is_refused_elsewhere(package, source):
    confined = {"datahub": "milieu.autre"}
    (package / "milieu" / "autre.py").write_text(source, encoding="utf-8")
    assert problems(package, LIST, confined) == []

    (package / "bas.py").write_text(source, encoding="utf-8")

    found = problems(package, LIST, confined)
    assert found
    assert all(problem.startswith('"paquet.bas" imports "datahub') for problem in found)


def test_a_confined_library_is_refused_in_the_init_of_a_part(package):
    (package / "milieu" / "autre.py").write_text("import datahub", encoding="utf-8")
    (package / "milieu" / "__init__.py").write_text("import datahub", encoding="utf-8")

    assert problems(package, LIST, {"datahub": "milieu.autre"}) != []


def test_a_module_of_the_package_can_be_confined_too(package):
    confined = {"paquet.milieu.permis": "haut"}
    (package / "milieu" / "autre.py").write_text("", encoding="utf-8")
    assert problems(package, LIST, confined) == []

    (package / "pipeline.py").write_text("import paquet.milieu.permis", encoding="utf-8")

    found = problems(package, {**LIST, "pipeline": ALL_BUT_COMMANDS}, confined)
    assert found == ['"paquet.pipeline" imports "paquet.milieu.permis".']
