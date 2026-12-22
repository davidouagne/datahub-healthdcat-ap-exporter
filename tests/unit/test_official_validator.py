"""Contrôle par le validateur officiel (#230) : logique pure, sans Docker ni réseau."""

from __future__ import annotations

import hashlib
import io
from collections import Counter
from pathlib import Path

import pytest
import yaml
from rdflib import Graph

from scripts import official_validator as ov

ACCESS = "http://publications.europa.eu/resource/authority/access-right/"
TITLE = ov.Violation("column:*", "http://www.w3.org/ns/csvw#title", "MinCount", "")


def _residual(count: int = 1) -> ov.Residual:
    return ov.Residual(TITLE, count, 222, ("datahub-1.10.ttl",))


def _dataset(*rights: str) -> str:
    return "".join(
        f"<urn:d{i}> <http://purl.org/dc/terms/accessRights> <{ACCESS}{right}> .\n"
        for i, right in enumerate(rights)
    )


def _report(*results: str) -> Graph:
    body = "".join(
        f"[] a sh:ValidationResult ; sh:resultSeverity {result} .\n" for result in results
    )
    return Graph().parse(
        data="@prefix sh: <http://www.w3.org/ns/shacl#> .\n"
        f"[] a sh:ValidationReport ; sh:conforms {str(not results).lower()} .\n{body}",
        format="turtle",
    )


@pytest.mark.parametrize(
    ("right", "profile"),
    [("PUBLIC", "public"), ("RESTRICTED", "restricted"), ("NON_PUBLIC", "non-public")],
)
def test_profil_choisi_d_apres_access_rights(right: str, profile: str) -> None:
    assert ov.select_profile(_dataset(right)) == profile


@pytest.mark.parametrize("rights", [(), ("PUBLIC", "NON_PUBLIC"), ("CONFIDENTIAL",)])
def test_profil_indeterminable(rights: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match="accessRights"):
        ov.select_profile(_dataset(*rights))


def test_violations_regroupees_sans_identifiants_de_noeuds() -> None:
    result = (
        "sh:Violation ; sh:focusNode <column:{}> ; sh:resultPath <urn:p> ; sh:value [] ; "
        "sh:sourceConstraintComponent sh:ClassConstraintComponent"
    )
    report = _report(
        result.format("8b718cc1-fdb3-541b-ad66-9d095d096c5d"),
        result.format("ceb67f31-0f78-5bd2-b36c-5c278f8dc07c"),
        "sh:Warning ; sh:focusNode <urn:d>",
    )
    assert ov.violations(report) == {ov.Violation("column:*", "urn:p", "Class", "_:*"): 2}


def test_violations_connues_sans_difference() -> None:
    assert ov.compare(Counter({TITLE: 4}), [_residual(4)]) == []


@pytest.mark.parametrize("residuals", [[], [_residual(1)]])
def test_violation_absente_ou_plus_nombreuse(residuals: list[ov.Residual]) -> None:
    (problem,) = ov.compare(Counter({TITLE: 2}), residuals)
    assert "violation nouvelle" in problem
    assert "csvw#title" in problem


@pytest.mark.parametrize("found", [Counter(), Counter({TITLE: 1})])
def test_entree_inutile_nommee_avec_son_ticket(found: Counter[ov.Violation]) -> None:
    (problem,) = ov.compare(found, [_residual(2)])
    assert "entrée inutile (#222" in problem
    assert "csvw#title" in problem


def test_ecart_residuel_en_double_refuse() -> None:
    entry = {"issue": 1, "focus": "f", "path": "p", "constraint": "Class"}
    with pytest.raises(ov.ControlError, match="double"):
        ov.load_residuals(yaml.safe_dump([entry, {**entry, "issue": 2}]), ["a.ttl"])


def test_ecart_residuel_d_un_export_inconnu_refuse() -> None:
    entry = {"issue": 1, "focus": "f", "path": "p", "constraint": "Class", "exports": ["b.ttl"]}
    with pytest.raises(ov.ControlError, match="inconnus"):
        ov.load_residuals(yaml.safe_dump([entry]), ["a.ttl"])


def test_listes_versionnees_lisibles() -> None:
    names = [p.name for p in ov.REFERENCE_DIR.glob("*.ttl")]
    ov.load_residuals(ov.RESIDUALS.read_text(encoding="utf-8"), names)
    manifest = yaml.safe_load(ov.MANIFEST.read_text(encoding="utf-8"))
    files = ov.official_files(manifest, Path("cache"))
    assert all(url.startswith("https://") and len(digest) == 64 for url, _, digest in files)


def test_fichier_officiel_modifie_refuse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ov, "_download", lambda url: b"nouveau")
    target = tmp_path / "f.ttl"
    with pytest.raises(ov.ControlError, match="fichier officiel modifié"):
        ov.ensure_file("https://example.org/f.ttl", target, hashlib.sha256(b"ancien").hexdigest())
    assert not target.exists()


def test_cache_corrompu_remplace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ov, "_download", lambda url: b"bon")
    target = tmp_path / "ehds" / "f.ttl"
    digest = hashlib.sha256(b"bon").hexdigest()
    ov.ensure_file("https://example.org/f.ttl", target, digest)
    target.write_bytes(b"tronque")
    ov.ensure_file("https://example.org/f.ttl", target, digest)
    assert target.read_bytes() == b"bon"


def test_exemple_officiel_refuse_met_en_cause_le_controle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ov.example_path(tmp_path).write_text(_dataset("NON_PUBLIC"), encoding="utf-8")
    monkeypatch.setattr(
        ov, "request_report", lambda *args: _report("sh:Violation ; sh:focusNode <urn:d>")
    )
    assert ov.main(["check", str(tmp_path), "http://validateur"]) == 2
    assert "le contrôle est en cause" in capsys.readouterr().err


def test_fichier_hors_reference_sans_ecart_tolere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ov.example_path(tmp_path).write_text(_dataset("NON_PUBLIC"), encoding="utf-8")
    export = tmp_path / "datahub-1.10.ttl"
    export.write_text(_dataset("PUBLIC"), encoding="utf-8")
    reports = {
        "non-public": _report(),
        "public": _report("sh:Violation ; sh:focusNode <urn:d>"),
    }
    monkeypatch.setattr(ov, "request_report", lambda url, turtle, profile: reports[profile])
    assert ov.main(["check", str(tmp_path), "http://validateur", str(export)]) == 1


def test_reponse_sans_rapport_n_est_pas_un_succes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ov.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(b""))
    with pytest.raises(ov.ControlError, match="rapport illisible"):
        ov.request_report("http://validateur", "", "public")


def test_rapport_conforme_accepte(monkeypatch: pytest.MonkeyPatch) -> None:
    body = _report().serialize(format="turtle").encode()
    monkeypatch.setattr(ov.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(body))
    assert not ov.violations(ov.request_report("http://validateur", "", "public"))


def test_les_trois_profils_sont_valides_par_defaut() -> None:
    files = ov.default_files()
    profiles = {ov.select_profile(path.read_text(encoding="utf-8")) for path in files}

    assert profiles == {"public", "restricted", "non-public"}
    assert {path.parent for path in files} == {
        ov.REFERENCE_DIR,
        ov.COMPLETE_DIR,
        ov.NON_CONFORMING_DIR,
    }


def test_desaccord_de_la_validation_embarquee_signale_dans_les_deux_sens() -> None:
    turtle = _dataset("PUBLIC").replace(" .\n", " ; a <http://www.w3.org/ns/dcat#Dataset> .\n")
    embedded = ov.violations(ov.validate_graph(Graph().parse(data=turtle)).report)
    assert embedded
    assert ov.compare_embedded(turtle, embedded) == []

    [missed] = ov.compare_embedded(turtle, embedded + Counter({TITLE: 1}))
    assert missed.startswith("violation manquée par la validation embarquée (1)")

    first = next(iter(embedded))
    [extra] = ov.compare_embedded(turtle, embedded - Counter({first: 1}))
    assert extra.startswith("violation relevée par la validation embarquée seule (1)")


def test_export_non_conforme_sans_violation_ne_prouve_rien(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ov.example_path(tmp_path).write_text(_dataset("NON_PUBLIC"), encoding="utf-8")
    monkeypatch.setattr(ov, "request_report", lambda *args: _report())
    monkeypatch.setattr(ov, "compare_embedded", lambda *args: [])
    export = ov.NON_CONFORMING_DIR / "vide.ttl"
    assert ov.main(["check", str(tmp_path), "http://validateur", str(export)]) == 1
    assert "ne prouve plus rien" in capsys.readouterr().out
