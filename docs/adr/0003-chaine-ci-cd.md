# Chaîne CI/CD : intégration continue, release automatisée, dépendances, sécurité

Status: accepted

Contexte : carte wayfinder [#17](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/17),
tickets [#18](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/18) (CI),
[#20](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/20) (sécurité),
[#24](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/24) (dépendances),
[#25](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/25) (release-please),
[#26](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/26) (publication PyPI).

Ambition retenue : « **standard Python complet** » — lint + typage + couverture +
audit en CI, publication PyPI automatisée — **sans** durcissement supply-chain
avancé. Modèle de référence : `davidouagne/sashimi`, dépassé côté versioning
(release-please) et publication (PyPI). Voir aussi ADR-0002 (politique de commits).

## 1. Intégration continue (`.github/workflows/ci.yml`)

Jobs parallèles, `permissions: {}` au niveau workflow, élévation minimale par job :

| Job | Contenu |
|---|---|
| `lint` | `ruff check` + `ruff format --check` *(`pip-audit` advisory retiré le 2026-12-27, #312)* |
| `typecheck` | `mypy` strict sur `src/dh_healthdcat` et le double de test de DataHub (`tests/` allégé) |
| `test` | matrice résolution × Python : `highest` (lock, maintenu au plus haut par Dependabot) sur 3.11, 3.12 et 3.13, `lowest` (`--resolution lowest-direct`, planchers déclarés) sur 3.11 seulement *(3.10 retiré le 2026-10-26, fin de vie ; axe résolution ajouté le 2026-10-29, ADR-0004 ; 3.13 ajouté le 2026-12-21, #211)* ; `pytest` + `pytest-cov` → `coverage.xml` (upload Codecov depuis `highest`/3.13) |
| `build` | `uv build` + fumée du wheel non-éditable (job existant, conservé) |

Chaque job de chaque workflow porte un `timeout-minutes` *(2026-12-27, #312)* :
5 minutes pour les contrôles courts, 10 à 15 pour les autres, contre 6 heures par
défaut. Les jobs réussis observés durent moins de 3 minutes.

**Écart au standard §6** *(2026-12-27, #315)* : la fumée du job `build` n'installe
pas depuis `uv.lock`. Elle installe le wheel comme un utilisateur, avec les dernières
versions que ses contraintes acceptent. Une nouvelle version d'une dépendance peut
donc faire échouer ce job sans changement dans le dépôt : c'est aussi ce que
verrait un utilisateur.

Axe de résolution (#127, ADR-0004 §3) : `lowest` vérifie que les planchers
déclarés dans `pyproject.toml` fonctionnent réellement (il a révélé
`typer>=0.12` faux face à `click` ≥ 8.2, relevé à `>=0.16`). Il ne croise que
Python 3.11 : la combinaison la plus ancienne de chaque axe est celle qui casse
la première, et doubler le leg ne couvrirait rien de plus. Les jobs portent
des noms `test (<résolution>, <python>)` ; le ruleset `main` n'exige que
l'agrégat `CI status`, qui dépend de tous les legs — aucune mise à jour du
ruleset n'est donc nécessaire quand la matrice change.

Pré-versions : aucun rc d'`acryl-datahub` n'entre dans le lock. La politique
par défaut d'uv (`if-necessary-or-explicit`) n'en retient une que si la
contrainte la nomme ou si aucune version stable ne la satisfait, et
Dependabot ne propose pas de pré-version tant que la version courante n'en est
pas une. `prerelease = "disallow"` a été écarté : il rétrogradait une
transitive (`mixpanel` 5.3 → 5.0, qui dépend d'une alpha `json-logic`) sans
rien ajouter pour `acryl-datahub`.

Dependabot : une montée `1.7.0.x → 1.7.0.y` est classée `semver-patch` par
`fetch-metadata` (vérifié sur #122, 1.7.0.16 → 1.7.0.17) et reste en
auto-merge ; l'élargissement `<1.8 → <1.9` est une mineure de dépendance de
production, donc en revue humaine (ADR-0004 §2).

`dependency-review` a été extrait dans son propre workflow,
`.github/workflows/dependency-review.yml` — voir §1bis — alignement sur
`datahub-yaml-source` ([#83](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/83)).

Config `ruff` : `select = [E, F, W, I, UP, B, SIM, C4, RUF, PL, ANN]`, `line-length = 100`,
`target-version = "py311"`, `per-file-ignores` (`tests/**` → `PLR2004`,
`**/__init__.py` → `F401`). Remplace flake8 + isort + black. `ANN` *(ajouté le
2026-12-27, #312)* ne vaut que pour `src` (`!src/**` → `ANN`). `mypy --strict`
exigeait déjà les annotations ; `ANN` refuse en plus `Any` en paramètre ou en
retour. Le reader emploie donc les types d'`acryl-datahub`, nommés dans
`reader/graph.py` et importés sous `TYPE_CHECKING` : rien de plus n'est chargé à l'exécution.

Config `mypy` : `strict = true`, `python_version = "3.11"`, périmètre
`src/dh_healthdcat`, plus le double de test de DataHub *(ajouté le 2026-12-30, #360 : il doit
respecter `DataHubSource`)* ; override `tests/**` (`disallow_untyped_defs = false`,
`disallow_untyped_calls = false`) ;
`implicit_reexport` pour `rdflib`. Aucun `ignore_missing_imports` *(retiré le
2026-12-27 pour `acryl-datahub` et `pyshacl`, qui fournissent leurs types)* : un
module déplacé par une nouvelle version fait échouer mypy, au lieu de changer
ses types en `Any` sans avertissement.
CI uniquement (pas de hook pre-commit).

Outils de dev déplacés de `[project.optional-dependencies].dev` vers
`[dependency-groups].dev` (PEP 735, natif `uv`).

Le plafond de la matrice Python est calé sur la fourchette supportée par
`acryl-datahub` — à rouvrir quand la CLI DataHub monte à 3.13. *(Résolu le
2026-12-21, [#211](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/211) :
`acryl-datahub` déclare Python 3.13, la matrice et les jobs d'outillage y
passent ; le plancher reste 3.11.)*

**Couverture** *(révisé par [#65](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/65) /
[#69](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/69), alignement sur
`datahub-yaml-source` ; seuil monté à 90% par
[#79](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/79))* :
la barrière réelle est `pytest --cov-fail-under=90` dans le job `test` (les
quatre legs de la matrice). Codecov redevient **purement informatif** —
`project` et `patch` en `informational: true` dans `codecov.yml` (`patch`
aligné sur 90% par cohérence) — pour qu'une panne Codecov ou une PR de fork
sans jeton OIDC ne puisse plus faire échouer la CI. `ignore: ["tests/**"]`
inchangé. L'upload Codecov (`fail_ci_if_error: false`, `if: always()`) tente
toujours d'envoyer le rapport, y compris quand `pytest` a déjà fait échouer
le job sur la barrière de couverture.

**Audit** : workflow dédié `.github/workflows/audit.yml` *(l'étape advisory de
`ci.yml` est retirée le 2026-12-27, #312 : `continue-on-error` la laissait
toujours verte, et `dependency-review` bloque déjà une PR qui introduit une
vulnérabilité haute)* (cron hebdomadaire lundi 06:00 UTC). Le job
`audit` reste **vert** tant que `pip-audit` s'exécute correctement ; une
vulnérabilité connue est un constat, pas un échec de CI, et ouvre une issue
`dependencies` dédoublonnée par titre (job `open-issue` conditionné au nombre
de vulnérabilités du rapport JSON, `issues: write` isolé). Le job ne rougit
que si `pip-audit` lui-même échoue (réseau, résolution, rapport illisible).

`.pre-commit-config.yaml` de base fourni (`ruff` en `language: system` via
`uv run` pour aligner les versions sur `uv.lock` ; `mypy` exclu), **non imposé**
en CI.

## 1bis. Revue de dépendances (`.github/workflows/dependency-review.yml`)

*(Extrait de `ci.yml` par [#83](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/83),
alignement sur `datahub-yaml-source`, qui l'a en workflow dédié plutôt qu'en
job de `ci.yml`.)* `actions/dependency-review-action`, `fail-on-severity: high`
+ contrôle de licences (refuse GPL/AGPL, incompatibles avec la licence
Apache-2.0 du dépôt), déclenché sur PR vers `main`. Le nom du job
(`dependency-review`) est inchangé — c'est lui, indépendamment du fichier qui
le porte, que référence le contexte requis dans le ruleset `main` (voir
*Conséquences*).

**Noms des workflows** *(alignés sur `datahub-yaml-source` par
[#83](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/83))* :
`audit.yml` (« Audit dependencies »), `commit-policy.yml` (« Commit policy »)
et `release.yml` (« Release ») portaient un `name:` différent du dépôt
jumeau ; `ci.yml` (« CI ») et `dependabot-auto-merge.yml` (« Dependabot
auto-merge ») étaient déjà alignés. Contenu des jobs inchangé.

## 2. Versioning et changelog : release-please

Mode **manifeste** (`release-please-config.json` +
`.release-please-manifest.json`), paquet racine `"."`, `release-type: simple`
*(`python` jusqu'au 2026-12-27)*,
`package-name: "dh-healthdcat"`, action `googleapis/release-please-action@v4`.

- *Révisé le 2026-12-27* ([#314](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/314)) :
  la version vient du **tag Git**, lue à la construction par `hatch-vcs`
  (`dynamic = ["version"]`). Elle n'est plus écrite dans `pyproject.toml` ni dans
  `uv.lock`, que release-please ne savait pas mettre à jour : l'étape qui
  recalait `uv.lock` sur chaque PR de release disparaît. release-please ne
  modifie plus que `CHANGELOG.md` et son manifeste, d'où il tire la dernière
  version ; il pose le tag au merge de la PR.
  - Sur le tag, la version est exactement celle du tag. Ailleurs, c'est une
    version de développement (`0.8.1.dev15+g…`), jamais publiée : `release.yml`
    refuse des artefacts qui ne portent pas la version du tag.
  - Un job qui construit ou installe le paquet récupère tout l'historique et les
    tags (`fetch-depth: 0`), sinon la version calculée est fausse.
  - `fallback-version = "0.0.0"` sert hors dépôt Git, ou de base quand aucun tag
    n'est accessible (`0.0.1.dev…`). Dependabot recalcule
    `uv.lock` dans un dossier sans Git et construit pour cela les métadonnées du
    paquet : sans repli, `hatch-vcs` échoue et les PR `uv` s'arrêtent.
  - Pas de `__version__` dans le code.
- `bootstrap-sha` figé au HEAD d'adoption → aucun changelog rétroactif.
- Pré-1.0 : `bump-minor-pre-major: true` (un breaking bumpe le minor, pas
  `1.0.0`), `bump-patch-for-minor-pre-major: false`. Passage à `1.0.0` =
  pied de commit `Release-As: 1.0.0`.
- *Précisé le 2026-12-27* ([#223](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/223)) :
  la 1.0.0 attend une validation avec l'**API d'ingestion documentée de la PDS**
  (ex-HDH), que celle-ci prévoit d'ouvrir après la Release 9 de HealthDCAT-AP.
  - Condition : de vrais jeux sont envoyés par cette API, puis relus par
    `verify-hdh` (#309) sans perte inconnue. Ni un Catalogue local ni la
    préproduction actuelle n'en tiennent lieu.
  - Raison : une 1.0.0 promet une interface stable, alors que `push-hdh` utilise
    une API non documentée, repérée dans le code publié du Catalogue.
  - C'est une condition de release, pas de conformité : le validateur européen
    reste l'arbitre (ADR-0007 § 5).
- Sections de changelog : clé `changelog-sections`, qui remplace en entier le
  défaut de la stratégie. Visibles : `feat`, `fix`, `perf`, `revert`.
  Masqués : `docs`, `deps`, `build`, `ci`, `chore`, `refactor`, `style`, `test`.
  Ce sont exactement les types qu'accepte `commitlint` (ADR-0002 §2).
- *Révisé le 2026-12-27* ([#311](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/311)) :
  une release ne sort que si le paquet publié change pour ses utilisateurs.
  release-please propose une release dès qu'un commit a une section visible, et
  le défaut `python` d'alors montrait `docs` et `deps` : 12 des 23 releases publiées
  jusqu'à la 0.8.0 ne contenaient que de la documentation ou des dépendances.
  Remplace la révision du 2026-10-26, qui faisait de `deps` un type déclenchant
  une release patch pour dater la version de DataHub testée. Cette version se
  lit dans `uv.lock`, qui ne change pas ce qu'installe un utilisateur.
  - Un breaking change (`!` ou pied `BREAKING CHANGE:`) déclenche toujours une
    release et figure au changelog, même avec un type masqué.
  - Changer une contrainte des `dependencies` de `pyproject.toml`, ou d'un extra
    (`[project.optional-dependencies]`, *ajouté le 2026-12-28 avec l'extra `s3`,
    #307*), change le paquet : c'est un commit `feat` ou `fix`. Le groupe `dev` et `uv.lock` seul
    ne le changent pas.
  - Relever le plancher à chaque montée (`versioning-strategy: increase`) reste
    écarté : il imposerait le dernier client DataHub, qui doit suivre la version
    du serveur de l'utilisateur.
  - Dependabot garde le préfixe `deps` pour la prod (§4), type désormais masqué.
    S'il modifie les `dependencies` ou un extra, sa PR n'est pas auto-mergée, même pour un
    patch (§4), et son commit est à réécrire en `fix` ou `feat` avant le merge.
    Seul `rdflib`, épinglé par `==`, est concerné par un patch aujourd'hui.
  - Release exceptionnelle, sans type visible : pied de commit `Release-As:`
    (`CONTRIBUTING.md`, « Ce qui déclenche une release »). Préféré à la clé
    `release-as` de la configuration, à retirer ensuite à la main.
- `include-component-in-tag: false` → tags `vX.Y.Z`.
- Option `signoff` activée (ADR-0002 §4).

## 3. Publication PyPI (`.github/workflows/release.yml`)

Un seul workflow, `on: push: branches: [main]` (+ `workflow_dispatch`),
`permissions: {}`, `concurrency: { group: release, cancel-in-progress: false }`.
Quatre jobs enchaînés, `build` → `publish` → `smoke` gardés par
`if: needs.release-please.outputs.release_created == 'true' || inputs.publish_tag` :

`release-please` → `build` → `publish` → `smoke`.

- **Pas de PAT ni de GitHub App** pour release-please (le PAT de l'auto-merge
  Dependabot, §4, sert seulement à ce que ses merges déclenchent ce workflow) :
  le tag posé par `GITHUB_TOKEN` ne déclenchant
  aucun workflow, le job `publish` vit dans le même workflow, gardé par la sortie
  `release_created` (et non par un trigger `on: release` ou `on: push: tags`).
- **Rattrapage** : `workflow_dispatch` avec input `publish_tag` (ex. `v0.1.3`)
  rejoue `build` → `publish` → `smoke` sur un tag déjà posé, pour le cas où le
  run automatique a échoué *après* le tag (job `release-please` rouge). Sans
  ce filet, une version tagguée mais non publiée n'a aucun chemin de reprise
  (`release_created` n'est vrai qu'au run qui crée la release).
- `build` (`contents: write`) : checkout du tag (`ref: tag_name`, `fetch-depth: 0`,
  `persist-credentials: false`), `uv build --no-sources`, contrôle que les
  artefacts correspondent au tag, `uvx twine check --strict`,
  `gh release upload --clobber` des artefacts sur la Release créée par
  release-please (un rattrapage remplace les fichiers déjà attachés ;
  *révisé le 2026-12-27, [#312](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/312)*),
  `upload-artifact`.
- `publish` (`id-token: write` seul, `environment: pypi`) : deux steps —
  `download-artifact` puis `pypa/gh-action-pypi-publish` via **Trusted
  Publishing** (OIDC, aucun token). `attestations: true` par défaut (PEP 740).
- `smoke` (`permissions: {}`, `continue-on-error: true`) : `pip install` depuis
  PyPI + `dh-healthdcat --help`, avec retry (propagation CDN). Advisory : une
  release publiée n'est pas annulable.
- Pas de TestPyPI.

Setup PyPI : *pending publisher* (`davidouagne` /
`datahub-healthdcat-ap-exporter` / `release.yml` / env `pypi`) — le projet
`dh-healthdcat` est créé automatiquement à la première publication.

## 4. Gestion des dépendances (`.github/dependabot.yml`)

**Dependabot** (pas Renovate — support `uv` natif depuis mars 2025, aucun manque
bloquant ; Renovate ne se justifierait que pour `lockFileMaintenance`
multi-dépôts). Écosystèmes `uv` et `github-actions` à la racine, hebdomadaire le
lundi, `open-pull-requests-limit: 5`.

Groupes : `dev-dependencies` (tout le dev en une PR), `prod-patch` et
`prod-minor` *(séparés le 2026-12-27, #313 : une minor à relire ne retient plus
les patchs)*,
`actions` ; les majors de prod restent en PR individuelles à revue humaine.
`commit-message.prefix: "build"` *(révisé le 2026-10-26 : `deps` pour la prod
`uv` ; type masqué depuis le 2026-12-27, voir §2 ; `ci`, sans scope, pour
`github-actions` depuis le 2026-12-27, #312)*, `cooldown.default-days: 3`,
`labels: [dependencies]`, `assignees: [davidouagne]`.

Auto-merge via `.github/workflows/dependabot-auto-merge.yml`
(`dependabot/fetch-metadata` + `gh pr merge --auto --rebase`, ADR-0002 §1) : `semver-patch`
partout + `semver-minor` pour les dev-deps et, *(révisé le 2026-10-13, #110)*,
pour les transitives (`dependency-type: indirect`). *(Révisé le 2026-12-27, #313)* :
chaque dépendance d'une PR groupée est jugée, et une seule non éligible bloque
la PR. *(Ajouté le 2026-12-27, [#321](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/321))* :
une PR qui modifie `[project].dependencies` attend une revue, quelle que soit la
montée, car elle change le paquet (§2). *(Étendu le 2026-12-28, #307)* : de même pour
un extra (`[project.optional-dependencies]`). Le workflow compare la liste entre le
point de départ de la branche et la PR, lue par l'API sans extraire le code ; si
la lecture échoue, la PR n'est pas auto-mergée. Quand une PR n'est pas ou plus
éligible, un auto-merge activé par un passage précédent est désactivé, car
Dependabot peut mettre à jour une PR ouverte. **Écart au standard §6**
*(2026-12-27, #315)* : le job ne s'exécute que pour `dependabot[bot]`. Si le
mainteneur pousse lui-même sur la PR, un auto-merge déjà activé le reste : à lui
de le désactiver s'il veut encore relire. *(Révisé le 2026-10-05, voir
Conséquences)* : `gh pr merge` s'authentifie avec le secret **Dependabot**
`AUTO_MERGE_TOKEN` (PAT fine-grained) plutôt qu'avec `GITHUB_TOKEN`, et le
déclencheur est borné à `pull_request: branches: [main]`.

`uv.lock` est désormais **versionné** (retiré de `.gitignore`) — préalable à
l'écosystème `uv` de Dependabot, à `pip-audit`, et aux builds reproductibles.

**Transitives** *(révisé le 2026-12-27, [#313](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/313))* :
`allow: dependency-type: all` les met à jour chaque semaine, comme les
dépendances déclarées. Dependabot les classe en « production » : elles arrivent
dans `prod-patch` ou `prod-minor`. Les majors restent en PR individuelles, comme
une montée du seul quatrième composant (`1.9.0.6 → 1.9.0.8`), qu'aucun groupe ne
retient. Avant,
seules les Dependabot *security updates* (§5) les corrigeaient, donc rien ne
bougeait si GitHub n'émettait pas d'alerte. Le `pip-audit` hebdomadaire reste le
filet de détection, notamment quand le correctif est bloqué par la contrainte
d'un parent (Dependabot ne met pas à jour une transitive si cela exige de monter
le parent).

## 5. Sécurité

- `SECURITY.md` (FR, racine) : versions supportées = `main` + dernier tag ;
  signalement via le *private vulnerability reporting* GitHub ; pas de SLA
  (mainteneur unique).
- Fonctionnalités dépôt activées : private vulnerability reporting, secret
  scanning + push protection, Dependabot **alerts** et Dependabot *security
  updates* *(activé après [#98](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/98),
  voir Conséquences)*.
- Chaque workflow déclare un `permissions:` explicite, minimal, par job.
  `default_workflow_permissions` du dépôt reste `read`.
- Épinglage des Actions : `@vN` (tag majeur), **sauf**
  `pypa/gh-action-pypi-publish` et les actions du job `publish` (dont
  `actions/download-artifact`), épinglées **par SHA** — exception au titre du
  privilège OIDC et de la publication de paquet.
- Hygiène des secrets : `config.py` refuse déjà toute `api_key` en clair dans le
  fichier de configuration versionnable (`api_key_env` uniquement) ; `.env` est
  gitignoré. Rien à corriger.
- Ruleset `main` (voir *Conséquences*) et ruleset `tags-v` (`refs/tags/v*` :
  suppression et mise à jour non fast-forward bloquées, pas de règle de
  création ; bypass `Repository admin` seul — `docs/rulesets/tags-v.json`).
  Environnement `pypi` : *required reviewer* `davidouagne`,
  *deployment branches* = `main` (le job `publish` s'exécute dans le contexte
  `push`/`main`, pas sur une ref de tag).
- CodeQL *default setup* activé
  ([#65](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/65) /
  [#68](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/68),
  alignement sur `datahub-yaml-source`) : `languages: [python, actions]`,
  `query_suite: default`, `threat_model: remote`, `schedule: weekly`. Non
  ajouté aux checks requis du ruleset `main` (traitement non
  bloquant, identique au dépôt jumeau).

**Hors périmètre** (à rouvrir seulement si l'ambition est redessinée, comme
effort neuf) : OpenSSF Scorecard, épinglage SHA généralisé, provenance SLSA
`actions/attest-build-provenance`. Les attestations PEP 740 natives de
`gh-action-pypi-publish` restent, elles, dans le périmètre (§3).

## Conséquences

- **Révisé par [#65](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/65) /
  [#67](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/67)**,
  alignement sur `datahub-yaml-source` : plutôt que dix checks individuels sur
  un ruleset, un job d'agrégation `CI status`
  ([#66](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/66))
  `needs: [lint, typecheck, test, build]` donne un seul contexte stable,
  insensible aux noms de legs de la matrice `test`.
- **Révisé par le passage de la protection classique au ruleset `main`** : après
  #67, `main` était protégé à la fois par la protection de branche classique
  (API `branches/{branch}/protection`) et par le ruleset `main` hérité de #27,
  qui exigeait encore les dix contextes individuels. Les deux s'appliquaient
  cumulativement et se contredisaient sur trois points (`dco` / `commitlint` /
  `pr-title` requis ou non, résolution des conversations, noms de legs de la
  matrice). La protection classique est **supprimée** ; le ruleset `main`
  (`docs/rulesets/main.json`) est l'unique protection de `main`, avec :
  PR obligatoire (0 approbation ; pas de `CODEOWNERS` — l'auto-merge Dependabot
  en dépend), `required_status_checks` = `CI status`, `dco`, `commitlint`,
  `pr-title`, `dependency-review` (`strict: false`), résolution des
  conversations **requise**, force-push (`non_fast_forward`) et suppression
  bloqués, bypass `Repository admin`. `Require linear history` reste désactivé
  (ADR-0002 §1). `CI status` n'agrège que `lint`, `typecheck`, `test` (toute la
  matrice) et `build` : les contrôles de politique de commits
  (`commit-policy.yml`, ADR-0002) et `dependency-review` restent des contextes
  distincts. Cette posture remplace celle décrite jusqu'ici (« pas un ruleset »,
  contextes `CI status` + `dependency-review` seuls). Le dépôt jumeau
  `datahub-yaml-source` porte la même configuration (ruleset seul, mêmes cinq
  contextes, protection classique absente) — vérifié en direct le 2026-09-20.
- **Révisé par le passage au merge par rebase** (2026-10-05, ADR-0002 §1) : le
  ruleset `main` n'autorise plus que le rebase (`allowed_merge_methods:
  ["rebase"]`), exige un historique linéaire (`required_linear_history`) et ne
  requiert plus le contexte `pr-title`. Contextes requis : `CI status`, `dco`,
  `commitlint`, `dependency-review`. La description ci-dessus (cinq contextes,
  `Require linear history` désactivé) est remplacée. Ce changement est propre à
  ce dépôt : `datahub-yaml-source` n'est pas modifié.
- **Révisé par l'activation des Dependabot *security updates*** (2026-10-05) :
  elles étaient laissées désactivées comme « doublon avec §4 ». Ce doublon
  n'existe que pour les dépendances directes : les version updates ignorent
  les transitives *(remplacé le 2026-12-27, voir ci-dessous)*, et `pip-audit`
  détecte sans corriger. Cas observé : urllib3
  2.7.0, transitive vulnérable ([#98](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/98)),
  sans PR Dependabot alors que le correctif 2.8.0 était publié depuis le
  2026-09-15. Les security updates réutilisent `labels`, `commit-message` et
  `assignees` de `.github/dependabot.yml`, ignorent le `cooldown` et ne
  comptent pas dans `open-pull-requests-limit`. Leurs PR sur une transitive
  (`dependency-type: indirect`) ne sont pas auto-mergées et passent en revue
  humaine *(remplacé le 2026-10-13, voir ci-dessous)*. Limite connue : une transitive bloquée par la contrainte d'un parent
  (setuptools sous `acryl-datahub`,
  [#56](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/56))
  n'est pas corrigée ; seul le bump du parent par les version updates la règle.
- **Révisé par le passage de l'auto-merge Dependabot à un PAT** (2026-10-05,
  alignement sur `datahub-yaml-source`, son ADR-0006) : un merge programmé par
  `gh pr merge --auto` avec `GITHUB_TOKEN` est attribué à ce jeton, et GitHub ne
  déclenche aucun workflow sur les événements qu'il produit (hors
  `workflow_dispatch` / `repository_dispatch`). Le push sur `main` d'une PR
  Dependabot auto-mergée ne lançait donc ni `release.yml` (release-please ne
  mettait pas la PR de release à jour) ni `ci.yml`. Constaté sur le dépôt
  jumeau : deux bumps auto-mergés absents de sa PR de release jusqu'au push
  suivant. Désormais, `gh pr merge` utilise le secret **Dependabot**
  `AUTO_MERGE_TOKEN` (un workflow déclenché par Dependabot ne lit pas les
  secrets Actions) : PAT fine-grained limité à ce dépôt, permissions
  *Contents*, *Pull requests* et *Workflows* en lecture/écriture (*Workflows*
  car les PR Dependabot `github-actions` modifient `.github/workflows/`). Le
  merge est attribué au mainteneur et déclenche `release.yml` et `ci.yml`
  comme un merge manuel. Secret absent ou vide : avertissement et repli sur
  `GITHUB_TOKEN` (comportement antérieur). Le PAT expire : le renouveler avant
  échéance, sinon `gh pr merge` échoue et la PR attend un merge manuel. Le
  déclencheur est borné à `branches: [main]` pour que le PAT n'agisse que sous
  les checks requis du ruleset `main`. Alternatives écartées : `schedule`
  quotidien sur `release.yml` (PR de release en retard d'un jour, `ci.yml`
  toujours absent sur `main`), token de GitHub App (même effet, plus de pièces
  à maintenir pour un mainteneur unique). La règle « pas de PAT » du §3 vaut
  toujours pour release-please lui-même.
- **Révisé par l'auto-merge des security updates transitives** (2026-10-13,
  [#110](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/110)) :
  la PR #109 (multidict 6.7.1 → 6.9.1, correctif de GHSA-54p9-h82j-f925),
  `indirect` et `semver-minor`, est restée ouverte malgré des checks verts. Le
  job `auto-merge` affichait un succès alors que l'étape d'activation était
  sautée. Les montées patch et minor des transitives sont désormais
  auto-mergées. Les version updates ignorent les transitives, donc ces PR sont
  toujours des security updates *(remplacé le 2026-12-27, voir ci-dessous)*. Justification : une vulnérabilité corrigée
  qui attend une revue reste ouverte, et `uv.lock` n'est pas inclus dans le
  wheel. Le bump ne touche donc que l'environnement de CI/dev, celui que les
  checks requis valident. Risque accepté : les security updates ignorent le
  `cooldown`, mais visent la version désignée par l'advisory et non la
  dernière publiée. Les majors et les montées minor des dépendances de prod
  directes restent en revue humaine (inchangé).
  Complément (2026-10-20, PR #113, aiohttp 3.14.3 → 3.14.4, patch) : sur une
  security update `indirect`, le message de commit de Dependabot ne porte que
  `dependency-version`, et `fetch-metadata` rend un `update-type` vide — même
  un patch n'était pas auto-mergé (cause probable de #101 et #109). Le
  workflow déduit alors le type de montée du titre « from X to Y » (deux
  premiers composants de version) ; un titre non reconnu reste en revue
  humaine, et un major déduit aussi.
- **Révisé par les version updates des transitives** (2026-12-27,
  [#313](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/313)) :
  les PR sur une transitive ne sont plus seulement des security updates. Les
  version updates respectent le `cooldown`. Leurs patchs et minors sont
  auto-mergés aussi : `uv.lock` ne change pas ce qu'installe un utilisateur, et
  une montée transitive n'agit que sur l'environnement de CI et de dev, que les
  checks requis valident. L'auto-merge lisait le type de dépendance et la montée
  les plus élevés de toute la PR : dans l'ancien groupe `prod-minor-patch`, un
  patch de prod réuni à une minor transitive aurait été bloqué, alors que chacun
  est éligible. Il lit maintenant `updated-dependencies-json` et juge chaque
  dépendance. Le type de montée n'est déduit du titre que pour une PR d'une
  seule dépendance ; une liste vide ou un type inconnu bloque la PR.
- **Révisé par l'alignement de `docs/rulesets/main.json`** (2026-12-27,
  [#312](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/312)) :
  le fichier reprend le ruleset actif, dont
  `require_extra_approval_for_unattributed_changes: true` et
  `required_reviewers: []`, qui y manquaient. Le ruleset lui-même ne change pas.
- Fichiers à créer : `.github/workflows/{ci.yml (modifié), commit-policy.yml,
  audit.yml, release.yml, dependabot-auto-merge.yml}`, `.github/dependabot.yml`,
  `release-please-config.json`, `.release-please-manifest.json`, `SECURITY.md`,
  `codecov.yml`, `.pre-commit-config.yaml`, `.github/PULL_REQUEST_TEMPLATE.md` ;
  modifications de `pyproject.toml`, `.gitignore`, `CONTRIBUTING.md`, `README.md`.
