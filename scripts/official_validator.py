"""Contrôle d'exports Turtle par le validateur officiel HealthDCAT-AP (ADR-0007 § 5).

    python scripts/official_validator.py fetch <cache>
    python scripts/official_validator.py check <cache> <url> [fichier.ttl ...]

`fetch` télécharge les fichiers officiels du manifeste et vérifie leurs sommes.
`check` valide l'exemple officiel, puis les fichiers donnés (par défaut, les
exports de référence, les exports complets et les exports non conformes). Il
compare les violations aux écarts résiduels, et à celles que relève la validation
embarquée (#221).
Appelé par scripts/validate-official.sh, qui démarre le validateur.

Sortie : 0 conforme aux écarts connus, 1 écart nouveau, entrée inutile ou
validation embarquée en désaccord, 2 défaut du contrôle lui-même (fichier
officiel modifié, exemple refusé…).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.request
from collections import Counter
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

import yaml
from rdflib import Graph
from rdflib.namespace import DCTERMS, SH
from rdflib.term import BNode, Node

from dh_healthdcat.validate.official import profile_for
from dh_healthdcat.validate.shacl import validate_graph

ROOT = Path(__file__).resolve().parent.parent
REFERENCE_DIR = ROOT / "tests" / "integration" / "expected"
CONFORMANCE_DIR = ROOT / "tests" / "integration" / "conformance"
MANIFEST = CONFORMANCE_DIR / "manifest.yml"
COMPLETE_DIR = CONFORMANCE_DIR / "exports"
NON_CONFORMING_DIR = CONFORMANCE_DIR / "non-conformes"
RESIDUALS = CONFORMANCE_DIR / "residual-violations.yml"

UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


class ControlError(Exception):
    """Le contrôle est en cause, pas l'export."""


class Violation(NamedTuple):
    """Ce qui identifie une violation d'un passage à l'autre."""

    focus: str
    path: str
    constraint: str
    value: str


@dataclass(frozen=True)
class Residual:
    """Écart résiduel : violation connue, suivie par un ticket."""

    violation: Violation
    count: int
    issue: int
    exports: tuple[str, ...]


# --- Fichiers officiels -----------------------------------------------------


def official_files(manifest: dict[str, Any], cache: Path) -> list[tuple[str, Path, str]]:
    """(URL, emplacement local, SHA-256) de chaque fichier du manifeste."""
    base, example = manifest["base_url"], manifest["example"]
    files = [(base + example["path"], example_path(cache), example["sha256"])]
    for name, digest in manifest["config"].items():
        url = base + manifest["config_path"] + name
        files.append((url, cache / "resources" / "ehds" / name, digest))
    return files


def example_path(cache: Path) -> Path:
    return cache / "example.ttl"


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:
        content: bytes = response.read()
    return content


def ensure_file(url: str, path: Path, digest: str) -> None:
    """Garantit que `path` a la somme attendue, en le téléchargeant au besoin."""
    if path.exists() and _sha256(path.read_bytes()) == digest:
        return
    try:
        content = _download(url)
    except OSError as error:
        raise ControlError(f"téléchargement impossible : {url} ({error})") from error
    actual = _sha256(content)
    if actual != digest:
        raise ControlError(
            f"fichier officiel modifié : {url}\n  attendu {digest}\n  obtenu  {actual}"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def fetch(cache: Path) -> None:
    files = official_files(yaml.safe_load(MANIFEST.read_text(encoding="utf-8")), cache)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda file: ensure_file(*file), files))
    print(f"{len(files)} fichiers officiels vérifiés.")


# --- Validation -------------------------------------------------------------


def select_profile(turtle: str) -> str:
    """Profil du validateur d'après `dct:accessRights`."""
    graph = Graph().parse(data=turtle, format="turtle")
    return profile_for(set(graph.objects(None, DCTERMS.accessRights)))


def request_report(url: str, turtle: str, profile: str) -> Graph:
    body = json.dumps(
        {
            "contentToValidate": turtle,
            "embeddingMethod": "STRING",
            "contentSyntax": "text/turtle",
            "validationType": profile,
            "reportSyntax": "text/turtle",
        }
    ).encode()
    request = urllib.request.Request(
        f"{url}/shacl/ehds/api/validate", body, {"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            report = Graph().parse(data=response.read(), format="turtle")
    except OSError as error:
        raise ControlError(f"le validateur n'a pas répondu : {error}") from error
    # Sans ce garde-fou, une réponse vide passerait pour un export conforme.
    if (None, SH.conforms, None) not in report:
        raise ControlError("réponse du validateur sans sh:conforms : rapport illisible")
    return report


def _label(node: Node | None) -> str:
    """Texte stable d'un nœud : ni identifiant anonyme, ni UUID de nœud interne."""
    if node is None:
        return ""
    return "_:*" if isinstance(node, BNode) else UUID.sub("*", str(node))


def violations(report: Graph) -> Counter[Violation]:
    found: Counter[Violation] = Counter()
    for result in report.subjects(SH.resultSeverity, SH.Violation):
        constraint = _label(report.value(result, SH.sourceConstraintComponent))
        found[
            Violation(
                focus=_label(report.value(result, SH.focusNode)),
                path=_label(report.value(result, SH.resultPath)),
                constraint=constraint.removeprefix(str(SH)).removesuffix("ConstraintComponent"),
                value=_label(report.value(result, SH.value)),
            )
        ] += 1
    return found


# --- Écarts résiduels -------------------------------------------------------


def load_residuals(text: str, references: Iterable[str]) -> list[Residual]:
    """Écarts résiduels ; sans `exports`, une entrée vaut pour toutes les références."""
    names = tuple(references)
    residuals = [
        Residual(
            violation=Violation(
                entry["focus"], entry["path"], entry["constraint"], entry.get("value", "")
            ),
            count=entry.get("count", 1),
            issue=entry["issue"],
            exports=tuple(entry.get("exports", names)),
        )
        for entry in yaml.safe_load(text) or []
    ]
    keys = Counter((export, r.violation) for r in residuals for export in r.exports)
    if unknown := {export for export, _ in keys} - set(names):
        raise ControlError(f"écarts résiduels d'exports inconnus : {sorted(unknown)}")
    if duplicates := [key for key, count in keys.items() if count > 1]:
        raise ControlError(f"écarts résiduels en double : {duplicates}")
    return residuals


def compare(found: Counter[Violation], residuals: Iterable[Residual]) -> list[str]:
    """Différences entre les violations relevées et les écarts attendus."""
    expected = {r.violation: r for r in residuals}
    problems = []
    for violation in sorted(found.keys() | expected.keys()):
        actual = found[violation]
        residual = expected.get(violation)
        known = residual.count if residual else 0
        if actual == known:
            continue
        label = " | ".join(part or "-" for part in violation)
        if actual > known:
            problems.append(f"violation nouvelle ({actual}, connue(s) : {known}) : {label}")
        else:
            assert residual is not None
            problems.append(
                f"entrée inutile (#{residual.issue}, {residual.count} attendue(s), "
                f"{actual} relevée(s)) : {label}"
            )
    return problems


def compare_embedded(turtle: str, official: Counter[Violation]) -> list[str]:
    """Désaccords entre la validation embarquée et le validateur officiel (#221)."""
    result = validate_graph(Graph().parse(data=turtle, format="turtle"))
    embedded = violations(result.report)
    problems = []
    for only, found in (
        ("manquée par la validation embarquée", official - embedded),
        ("relevée par la validation embarquée seule", embedded - official),
    ):
        for violation, count in sorted(found.items()):
            label = " | ".join(part or "-" for part in violation)
            problems.append(f"violation {only} ({count}) : {label}")
    return problems


def default_files() -> list[Path]:
    """Exports de référence, complets (#222), puis non conformes (#221)."""
    folders = (REFERENCE_DIR, COMPLETE_DIR, NON_CONFORMING_DIR)
    return [path for folder in folders for path in sorted(folder.glob("*.ttl"))]


def check(cache: Path, url: str, files: list[Path]) -> int:
    example = example_path(cache).read_text(encoding="utf-8")
    if refused := violations(request_report(url, example, select_profile(example))):
        raise ControlError(
            f"l'exemple officiel de la spec a {refused.total()} violation(s) : "
            "le contrôle est en cause, pas les exports"
        )
    print("Exemple officiel : 0 violation.")
    failed = False
    for problem in compare_embedded(example, Counter()):
        print(f"  - {problem}")
        failed = True

    references = sorted(REFERENCE_DIR.glob("*.ttl"))
    residuals = load_residuals(
        RESIDUALS.read_text(encoding="utf-8"), (path.name for path in references)
    )

    for path in files or default_files():
        turtle = path.read_text(encoding="utf-8")
        try:
            profile = select_profile(turtle)
        except ValueError as error:
            print(f"{path.name} : {error}")
            failed = True
            continue
        report = request_report(url, turtle, profile)
        found = violations(report)
        warnings = len(set(report.subjects(SH.resultSeverity, SH.Warning)))
        # Les écarts résiduels ne valent que pour les exports de référence.
        is_reference = path.resolve().parent == REFERENCE_DIR
        known = [r for r in residuals if is_reference and path.name in r.exports]
        if path.resolve().parent == NON_CONFORMING_DIR:
            problems = [] if found else ["aucune violation : ce fichier ne prouve plus rien"]
        else:
            problems = compare(found, known)
        problems += compare_embedded(turtle, found)
        print(
            f"{path.name} ({profile}) : {found.total()} violation(s), "
            f"{warnings} avertissement(s), {len(problems)} différence(s)."
        )
        for problem in problems:
            print(f"  - {problem}")
        failed = failed or bool(problems)
    return int(failed)


def main(argv: list[str]) -> int:
    try:
        match argv:
            case ["fetch", cache]:
                fetch(Path(cache))
                return 0
            case ["check", cache, url, *files]:
                return check(Path(cache), url, [Path(f) for f in files])
    except ControlError as error:
        print(f"ERREUR DU CONTRÔLE : {error}", file=sys.stderr)
        return 2
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
