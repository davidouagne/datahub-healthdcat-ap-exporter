"""Validation embarquée : les règles SHACL officielles de HealthDCAT-AP Release 8.

Deux niveaux de contrôle, volontairement redondants :

1. `HealthDataset.issues` (ERROR) — accumulé pendant le mapping
   (mapping/dataset.py, mapping/agent.py, mapping/distribution.py), lisible
   sans dépendance à pyshacl et capable de citer la propriété DataHub à
   corriger (G4).
2. `validate_graph()` ci-dessous — les règles du validateur officiel, exécutées
   avec pyshacl, sans réseau ni Docker. `/ingest` côté HDH ne valide PAS à
   l'entrée ; c'est donc notre unique filet avant tout envoi réseau (P0-5/P0-10).

Le validateur officiel reste l'arbitre de la conformité (ADR-0007 § 5) ; la CI
vérifie que les deux relèvent les mêmes violations. Règles et listes sont dans
`release8/`, généré par `scripts/build_embedded_rules.py`.

Le validateur officiel ajoute aux données tous ses vocabulaires avant de les
valider. Ici, seuls les concepts cités par les données sont ajoutés, sur une
copie : le résultat est le même, sans valider 15 000 concepts à chaque jeu.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from rdflib import DCAT, DCTERMS, RDF, SH, Graph, Literal, URIRef
from rdflib.term import Node

from dh_healthdcat.validate.official import load_rules, profile_for, with_vocabularies


@dataclass(frozen=True, slots=True)
class ShaclResult:
    conforms: bool
    report_text: str
    # Résultats de premier niveau (`sh:result`), violations et avertissements.
    report: Graph = field(default_factory=Graph, repr=False, compare=False)


def _run(data: Graph, profile: str) -> Graph:
    """Rapport des règles du profil sur `data`, déjà complété des vocabulaires."""

    import pyshacl

    _conforms, report, _text = pyshacl.validate(
        data,
        shacl_graph=load_rules(profile),
        inference="none",
        advanced=True,
        allow_warnings=True,
        inplace=True,
    )
    # pyshacl décrit aussi les résultats imbriqués (`sh:detail`), que le
    # validateur officiel ne compte pas.
    top = Graph()
    for result in report.objects(None, SH.result):
        for triple in report.triples((result, None, None)):
            top.add(triple)
    return top


def _described_by(data: Graph, owner: Node, owners: set[Node]) -> set[Node]:
    """Nœuds décrits par ce jeu ou ce catalogue, sans traverser les autres."""

    seen, frontier = {owner}, [owner]
    while frontier:
        for node in data.objects(frontier.pop()):
            if node not in seen and node not in owners and not isinstance(node, Literal):
                seen.add(node)
                frontier.append(node)
    return seen


def _results_about(report: Graph, own: set[Node], ignored: set[Node]) -> Graph:
    """Résultats sur les nœuds `own`, ou sur un nœud qui n'est pas dans `ignored`."""

    kept = Graph()
    for result, focus in report.subject_objects(SH.focusNode):
        if focus in own or focus not in ignored:
            for triple in report.triples((result, None, None)):
                kept.add(triple)
    return kept


def _violation_lines(report: Graph) -> list[str]:
    lines: Counter[str] = Counter()
    for result in report.subjects(SH.resultSeverity, SH.Violation):
        path, value = report.value(result, SH.resultPath), report.value(result, SH.value)
        message = report.value(result, SH.resultMessage)
        line = f"- {report.value(result, SH.focusNode)}"
        if isinstance(path, URIRef):
            line += f" · {path}"
        line += f" : {' '.join(str(message).split())}"
        if value is not None:
            line += f" [valeur : {value}]"
        lines[line] += 1
    return sorted(lines)


def _run_by_profile(
    data: Graph, complete: Graph, datasets: list[Node], by_profile: dict[str, list[Node]]
) -> Graph:
    """Chaque jeu avec son profil, et le reste avec un seul.

    Pour les règles officielles, un dcat:Catalog est aussi un dcat:Dataset : il est
    validé avec le profil de son propre droit d'accès ou, à défaut, avec le premier."""

    default = next(iter(by_profile), "public")
    selected = {profile: list(owners) for profile, owners in by_profile.items()}
    catalogues = set(data.subjects(RDF.type, DCAT.Catalog)) - set(datasets)
    for catalogue in catalogues:
        try:
            profile = profile_for(set(data.objects(catalogue, DCTERMS.accessRights)))
        except ValueError:
            profile = default  # sa règle sur dct:accessRights le signale
        selected.setdefault(profile, []).append(catalogue)

    owners = catalogues.union(datasets)
    described = {owner: _described_by(data, owner, owners) for owner in owners}
    all_described = set().union(*described.values())
    report = Graph()
    for profile, members in selected.items():
        found = _run(complete, profile)
        own = set().union(*(described[member] for member in members))
        # Un nœud qu'aucun jeu ne décrit n'est signalé qu'une fois.
        ignored = all_described if profile == default else set(data.all_nodes())
        report += _results_about(found, own, ignored)
    return report


def validate_graph(data: Graph) -> ShaclResult:
    """Violations de la Release 8 dans `data`, qui n'est pas modifié.

    Chaque jeu est validé avec le profil de son `dct:accessRights`. Un
    avertissement n'empêche pas la conformité."""

    datasets = sorted(set(data.subjects(RDF.type, DCAT.Dataset)), key=str)
    problems: list[str] = []
    by_profile: dict[str, list[Node]] = {}
    for dataset in datasets:
        try:
            profile = profile_for(set(data.objects(dataset, DCTERMS.accessRights)))
        except ValueError as exc:
            problems.append(f"- {dataset} : {exc}")
        else:
            by_profile.setdefault(profile, []).append(dataset)
    if not datasets:
        by_profile["public"] = []  # la règle de présence le signale

    complete = with_vocabularies(data)
    if len(by_profile) == 1 and not problems:
        [profile] = by_profile
        report = _run(complete, profile)
    else:
        report = _run_by_profile(data, complete, datasets, by_profile)

    lines = [*problems, *_violation_lines(report)]
    warnings = len(set(report.subjects(SH.resultSeverity, SH.Warning)))
    text = "Conforme à HealthDCAT-AP Release 8."
    if lines:
        text = f"{len(lines)} violation(s) de HealthDCAT-AP Release 8 :\n" + "\n".join(lines)
    if warnings:
        text += f"\n{warnings} avertissement(s), non bloquant(s)."
    return ShaclResult(conforms=not lines, report_text=text, report=report)
