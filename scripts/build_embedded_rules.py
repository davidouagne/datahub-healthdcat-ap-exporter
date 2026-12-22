"""Génère les règles et les listes de la validation embarquée (#221, ADR-0007 § 5).

    python scripts/build_embedded_rules.py <cache> [--check]

Source : les fichiers officiels de la Release 8, aux sommes vérifiées par
`scripts/official_validator.py fetch <cache>`. Écrit dans
`src/dh_healthdcat/validate/release8/`, jamais modifié à la main ; `--check` compare
sans écrire et sort en 1 si un fichier n'est pas à jour.

- `rules/` : les fichiers de règles tels quels, à une adaptation près (`adapt`).
- `vocabularies.json` : ce que les règles demandent aux vocabulaires, et rien d'autre.
  Pour chaque concept, son code et ses vocabulaires, sans libellé ni définition ; les
  sous-classes et les instances des classes citées par les règles.
"""

from __future__ import annotations

import json
import re
import sys
import textwrap
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from rdflib import OWL, RDF, RDFS, SH, SKOS, Graph, URIRef

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "src" / "dh_healthdcat" / "validate" / "release8"
PROFILES = ("public", "restricted", "non-public")
RULE_FOLDERS = ("shapes/", "ranges/", "controlled-vocabularies/", "recommended/", "deprecated/")
DCAT_AP_RULES = ("catalogue/shapes.ttl", "catalogue/range.ttl", "catalogue/shapes_recommended.ttl")
HEADER = """\
# Généré par scripts/build_embedded_rules.py, ne pas modifier.
# Source : HealthDCAT-AP Release 8 (Commission européenne), {name}
# Licence CC BY 4.0, voir ../NOTICE.md. {change}

"""

# La règle sur hasStructuredData est une `sh:property` sans `sh:path` : pyshacl la
# refuse. Une forme à part, sur la même cible, donne le même résultat.
MALFORMED = re.compile(
    r"    \], \[\n(        sh:or \(\n.+?healthdcatap:hasVariables\.\")\n    \] ?;\n"
    r"(    sh:targetClass dcat:Dataset \.\n)",
    re.DOTALL,
)
ADAPTED = r"""    ] ;
\2
:StructuredData_Shape
    a sh:NodeShape ;
\1 ;
\2"""


class OfficialConfig:
    """Fichiers que le validateur officiel charge pour chaque profil."""

    def __init__(self, folder: Path) -> None:
        config = (folder / "config.properties").read_text(encoding="utf-8")
        uris = dict(re.findall(r"owlImportMapping\.(\d+)\.uri = (\S+)", config))
        files = dict(re.findall(r"owlImportMapping\.(\d+)\.file = (\S+)", config))
        self.folder = folder
        self.imports = {uris[n]: files[n] for n in uris}
        self.shape_files = {
            profile: re.search(rf"shaclFile\.{profile} = (.*)", config)[1].split(", ")  # type: ignore[index]
            for profile in PROFILES
        }

    def closure(self) -> tuple[list[str], list[str]]:
        """(fichiers de règles, autres fichiers), imports `owl:imports` suivis."""

        queue = [name.strip() for names in self.shape_files.values() for name in names]
        seen: dict[str, None] = {}
        while queue:
            name = queue.pop(0)
            if name in seen:
                continue
            seen[name] = None
            # Les listes n'importent rien ; les relire ici coûterait une minute.
            if name.endswith(".ttl"):
                imported = Graph().parse(self.folder / name).objects(None, OWL.imports)
                queue += [self.imports[str(uri)] for uri in imported if str(uri) in self.imports]
        rules = [n for n in seen if n.startswith(RULE_FOLDERS) or n in DCAT_AP_RULES]
        return rules, [n for n in seen if n not in rules]


def adapt(text: str) -> str:
    """Rend lisible par pyshacl la règle mal formée d'un fichier de profil."""

    adapted, count = MALFORMED.subn(ADAPTED, text)
    if count != 1:
        raise SystemExit("règle hasStructuredData introuvable : relire le fichier officiel")
    return adapted


def rule_file(folder: Path, name: str) -> str:
    text = (folder / name).read_text(encoding="utf-8").replace("\r\n", "\n")
    change = "Copie sans autre modification que les espaces de fin de ligne."
    if re.fullmatch(r"shapes/(public|restricted|non-public)-shapes\.ttl", name):
        text = adapt(text)
        change = "Une règle adaptée pour pyshacl : StructuredData_Shape."
    lines = (line.rstrip() for line in text.rstrip().splitlines())
    return HEADER.format(name=name, change=change) + "\n".join(lines) + "\n"


def _wrap(codes: list[str]) -> list[str]:
    return textwrap.wrap(" ".join(codes), 96, break_long_words=False, break_on_hyphens=False)


def _facts(path: Path) -> Graph:
    """Types, vocabulaires et sous-classes d'un fichier officiel, sans le reste."""

    source, facts = Graph().parse(path), Graph()
    for predicate in (RDF.type, SKOS.inScheme, RDFS.subClassOf):
        for triple in source.triples((None, predicate, None)):
            facts.add(triple)
    return facts


def reduce_vocabularies(folder: Path, files: list[str], rules: Graph) -> dict[str, object]:
    with ProcessPoolExecutor(4) as pool:
        graphs = list(pool.map(_facts, [folder / name for name in files]))
    wanted = {o for p in (SH["class"], SH.targetClass) for o in rules.objects(None, p)}
    subclasses = {
        (str(sub), str(sup))
        for graph in graphs
        for sub, sup in graph.subject_objects(RDFS.subClassOf)
        if isinstance(sub, URIRef) and isinstance(sup, URIRef) and sub != sup
    }
    # Seulement les sous-classes qui mènent à une classe citée par les règles.
    kept: set[tuple[str, str]] = set()
    frontier = {str(c) for c in wanted}
    while frontier:
        step = {(sub, sup) for sub, sup in subclasses - kept if sup in frontier}
        kept |= step
        frontier = {sub for sub, _ in step}
    classes = {str(c) for c in wanted} | {sub for sub, _ in kept}

    all_schemes = {s for graph in graphs for s in graph.subjects(RDF.type, SKOS.ConceptScheme)}
    groups: dict[tuple[str, tuple[str, ...]], set[str]] = defaultdict(set)
    instances: dict[str, set[str]] = defaultdict(set)
    for graph in graphs:
        for node in {s for s in graph.subjects(RDF.type) if isinstance(s, URIRef)}:
            types = {str(t) for t in graph.objects(node, RDF.type)} & classes
            schemes = {str(s) for s in graph.objects(node, SKOS.inScheme)}
            if str(SKOS.Concept) in types and schemes:
                extra = tuple(sorted(types - {str(SKOS.Concept)}))
                for scheme in schemes:
                    # `language/0003` est une subdivision de `language`.
                    if not any(scheme.startswith(other + "/") for other in schemes):
                        groups[scheme, extra].add(str(node))
            elif str(SKOS.ConceptScheme) not in types:
                for rdf_class in types:
                    instances[rdf_class].add(str(node))

    concepts = []
    for (scheme, extra), members in sorted(groups.items()):
        base = re.match(r".*[/#]", min(members))[0]  # type: ignore[index]
        while not all(m.startswith(base) for m in members):
            base = re.match(r".*[/#]", base[:-1])[0]  # type: ignore[index]
        codes = sorted(m.removeprefix(base) for m in members)
        concepts.append({"scheme": scheme, "classes": extra, "base": base, "codes": _wrap(codes)})
    return {
        "schemes": sorted(str(scheme) for scheme in all_schemes),
        "concepts": concepts,
        "instances": {c: sorted(nodes) for c, nodes in sorted(instances.items())},
        "subclasses": sorted(kept),
    }


def build(cache: Path) -> dict[str, str]:
    """Contenu de chaque fichier généré, par chemin relatif à `TARGET`."""

    folder = cache / "resources" / "ehds"
    config = OfficialConfig(folder)
    rule_names, other_names = config.closure()
    generated = {f"rules/{name}": rule_file(folder, name) for name in rule_names}
    rules = Graph()
    for text in generated.values():
        rules.parse(data=text, format="turtle")
    reduced = reduce_vocabularies(folder, other_names, rules)
    generated["vocabularies.json"] = json.dumps(reduced, ensure_ascii=False, indent=1) + "\n"
    return generated


def main(argv: list[str]) -> int:
    match argv:
        case [cache]:
            check = False
        case [cache, "--check"]:
            check = True
        case _:
            print(__doc__, file=sys.stderr)
            return 2
    generated = build(Path(cache))
    if check:
        present = {
            path.relative_to(TARGET).as_posix()
            for path in [*TARGET.glob("rules/**/*.ttl"), *TARGET.glob("*.json")]
        }
        stale = [
            name
            for name in sorted(present | generated.keys())
            if name not in present
            or (TARGET / name).read_text(encoding="utf-8") != generated.get(name)
        ]
        for name in stale:
            print(f"à régénérer : {name}")
        return int(bool(stale))
    for name, text in generated.items():
        path = TARGET / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(generated)} fichiers écrits dans {TARGET.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
