# Contribuer à datahub-healthdcat-ap-exporter

## Mise en place de l'environnement

```bash
uv sync
```

Cela crée `.venv/` et installe le projet en mode éditable avec le groupe de
dépendances `dev` (PEP 735). Sans `uv`, un `venv` standard fonctionne aussi
(pip ≥ 25.1 pour `--group`) :

```bash
python -m venv .venv
.venv/Scripts/activate  # ou source .venv/bin/activate sous Linux/macOS
pip install -e . --group dev
```

## Lancer les tests

```bash
uv run pytest
```

Aucun test ne nécessite d'instance [DataHub](https://datahubproject.io/) ou [Catalogue de métadonnées de la Plateforme des Données de Santé](https://catalogue-metadonnees.health-data-hub.fr/) réelle : le `reader` est
testé contre un double (`tests/fixtures/fake_datahub.py`), S3 contre un petit serveur local
(`tests/fixtures/fake_s3.py`), le `mapping` et la
validation SHACL contre des graphes construits à la main. Toute contribution
touchant à la lecture DataHub ou au mapping RDF doit rester testable hors
ligne de la même façon. Seul le contrôle Docker d'une version DataHub, hors
CI, démarre un vrai serveur (voir « Élargir la plage des versions DataHub »).

`tests/unit/test_conservation.py` vérifie sur des entrées générées
([Hypothesis](https://hypothesis.readthedocs.io/)) qu'aucune valeur saisie ne se perd en silence.
Une SP ajoutée à `sp_definitions.yml` y est couverte sans écrire de test. Relancer la
même commande tire les mêmes entrées ; lancer un seul fichier peut en tirer d'autres. Un échec
affiche l'entrée fautive et un décorateur `@reproduce_failure` à coller sur le test.

## Structure du projet

L'architecture est hexagonale ([ADR-0009](docs/adr/0009-architecture-hexagonale.md)) : le cœur ne
connaît DataHub et le HDH que par leurs interfaces. `tests/unit/test_dependencies.py` liste ce dont
chaque partie du paquet peut dépendre, et échoue pour tout autre import. Étendre cette liste est une
décision d'architecture, à justifier dans la PR.

Le pipeline est linéaire, orchestré par `pipeline.py` (pas par `cli.py`, qui
ne fait que traduire ses outcomes en présentation terminal :

```
reader/  →  mapping/  →  validate/  →  emit/
             ↑ orchestré par pipeline.py, consommé par cli.py et les tests
```

- **`reader/`** — lit un DataProduct DataHub (`DataHubGraph.get_entity_semityped()`,
  structured properties, aspect timeseries `datasetProfile`) et le convertit
  en modèle pivot (`model.py`). `snapshot.py` enregistre ces lectures et les rejoue ; un aspect
  ajouté à `ASPECTS_READ` demande d'augmenter son `FORMAT`.
- **`mapping/`** — convertit le modèle pivot en triples RDF HealthDCAT-AP
  (namespaces, `agent.py`, `dataset.py`, `distribution.py`). Toute propriété émise doit être décrite dans le contrat de
  sortie, `mapping/output_contract.yml` : `pipeline.py` y compare chaque graphe avant SHACL, et
  un écart arrête la commande. Une propriété ou une classe qu'aucune règle embarquée de la
  Release 8 ne nomme y porte une `justification`, et une entrée qu'aucun export de référence
  n'émet est à retirer : des tests le vérifient.
- **`vocabularies.py`** — vocabulaires contrôlés, dans `vocab/*.yml` : code court DataHub → URI
  d'autorité. Partagés par `reader/`, `mapping/` et les définitions de SP.
- **`iri.py`** — `is_absolute_iri`, la règle des IRI acceptées. Les contrôles qui avertissent, comme
  `absolute_iri_or_warn`, restent dans `reader/values.py`.
- **`validate/`** — valide le graphe RDF produit avec les règles officielles de
  la Release 8 (`validate/release8/`, généré par `scripts/build_embedded_rules.py`).
- **`emit/`** — sérialise le graphe vers un fichier (Turtle, JSON-LD,
  N-Triples), pousse vers `/ingest/datasets` du HDH (`hdh_client.py`), et
  porte le registre des envois (`push_registry.py::PushRegistry`) : l'état de poussée et le
  Turtle de chaque jeu envoyé, par instance, en local ou sur S3 (`storage.py`). Lui seul
  connaît l'ordre de ces écritures. `hdh_comparison.py` compare ce Turtle à celui que rend le HDH ;
  les changements déjà recensés sont dans `hdh_known_changes.yml`, lu par `hdh_known_changes.py`, et un test vérifie que chacun
  apparaît dans une relecture réelle (`tests/fixtures/hdh_relectures/`).
- **`hdh_catalog.py`** — `HdhCatalog`, l'interface du HDH, et ses erreurs, sans `httpx` : `pipeline.py`
  et `verification.py` ne connaissent le HDH que par elle. `HdhClient` y répond en production,
  `InMemoryHdhCatalog` (`tests/fixtures/fake_hdh.py`) dans les tests.
- **`assembly.py`** — construit les adapters de production, DataHub et HDH, pour `cli.py`. Ne décide
  de rien. Les tests de la CLI les remplacent par la fixture `adapters` (`tests/conftest.py`), sauf ceux
  qui ont besoin du vrai client HDH.
- **`verification.py`** — `verify-hdh` : relit chaque jeu de l'état de poussée, sans DataHub, et
  produit un outcome par jeu (`Compared`/`Unverifiable`/`CheckFailed`).
- **`config.py`** — résout l'instance du HDH pour `push-hdh` et `verify-hdh` (URL, clé), l'URI de base
  et l'emplacement de l'état de poussée
  par profils nommés déclarés dans `.dh-healthdcat.yml`. Séparé en deux :
  chargement (I/O sur le fichier YAML) et résolution (une fonction pure par
  commande, `resolve_export`, `resolve_push` et `resolve_verification`, qui rend tous ses réglages
  en un seul appel, sans accès à `os.environ` — l'environnement lui est injecté), pour rester testable hors ligne sans `monkeypatch`.
- **`pipeline.py`** — orchestre les quatre étapes ci-dessus et produit une
  séquence d'outcomes typés (`Prepared`/`Unreadable`/`Rejected` pour
  `prepare()`, plus `Pushed`/`Planned`/`PushFailed`/`Unconfirmed`/`Unrecorded` pour `push()`) : c'est le
  seul seam traversé par `export-file`, `push-hdh` et les tests
  (`tests/unit/test_pipeline.py`, `test_push.py`).

Le mapping DataHub ↔ HealthDCAT-AP (avec ses justifications) est documenté
dans [`docs/mapping.md`](docs/mapping.md) — à tenir à jour avec tout
changement de correspondance de champs.

## Style de commit

Ce dépôt suit le format [Conventional Commits](https://www.conventionalcommits.org/) :

```
<type>[scope optionnel]: <description>

[corps optionnel]

Signed-off-by: Prénom Nom <email>
```

Types autorisés : `build`, `chore`, `ci`, `deps`, `docs`, `feat`, `fix`, `perf`, `refactor`,
`revert`, `style`, `test`. Sujet à l'impératif, sans point final. L'en-tête
entier (type, scope et sujet) tient en 100 caractères. Scopes libres.

### Signoff DCO

Chaque commit doit porter un trailer `Signed-off-by:` attestant du
[Developer Certificate of Origin](https://developercertificate.org/). Il
s'ajoute automatiquement avec :

```bash
git commit -s
```

### Historique de branche propre

`main` n'accepte que le **merge par rebase** (ni commit de merge, ni squash ;
historique linéaire exigé) : **tous** les commits de la branche atterrissent
tels quels sur `main` et sont lus par release-please pour le calcul de version
et le changelog. Avant d'ouvrir la PR, nettoyez l'historique de la branche
(rebase interactif) pour que chaque commit soit atomique et son message exact.
Pour rattraper `main`, rebasez la branche (« Update with rebase ») plutôt que
d'y fusionner `main`.

Vérifié en CI (`.github/workflows/commit-policy.yml`) : `commitlint` sur
chaque commit, `dco` pour le signoff. Le titre de PR n'est pas vérifié : il
n'entre pas dans l'historique.

### Ce qui déclenche une release

Une release ne sort que si le paquet publié change pour ses utilisateurs
(`docs/adr/0003-chaine-ci-cd.md` §2). Le type du commit en décide :

| Commit | Release | Changelog |
|---|---|---|
| `feat`, `fix`, `perf`, `revert` | oui | oui |
| `docs`, `deps`, `build`, `ci`, `chore`, `refactor`, `style`, `test` | non | non |
| tout type avec `!` ou un pied `BREAKING CHANGE:` | oui | oui |

**Dépendances** : changer une contrainte dans les `dependencies` de `pyproject.toml`, ou dans
un extra (`[project.optional-dependencies]`, comme `s3`),
change ce qu'installe un utilisateur, donc le paquet. C'est un commit `feat`
(par exemple une nouvelle version de DataHub supportée) ou `fix` (par exemple un
plancher corrigé), jamais `deps` ni `build`. Un changement de `uv.lock` seul ou
du groupe `dev` n'est ni l'un ni l'autre : il ne change pas ce qu'installe un
utilisateur. Une PR Dependabot qui modifie les `dependencies` ou un extra n'est pas
auto-mergée, même pour un patch : réécrire son commit en `feat` ou `fix` avant de
la merger.

**Release exceptionnelle** : pour publier alors qu'aucun commit ne le déclenche,
ou pour imposer un numéro de version, ajouter un pied `Release-As:` à un commit
de la PR, quel que soit son type :

```
docs: corriger la page du projet sur PyPI

Release-As: 0.8.1
Signed-off-by: Prénom Nom <email>
```

Une fois la PR mergée, release-please propose cette version exacte. Le commit
qui porte le pied figure au changelog.

## Lancer un serveur DataHub local

Pour inspecter une version du serveur à la main, sans seed ni export :

```bash
scripts/datahub-local.sh 1.7.0 up            # UI http://localhost:9002 (datahub / datahub)
scripts/datahub-local.sh 1.7.0 down          # arrêt, données conservées
scripts/datahub-local.sh 1.7.0 down --purge  # suppression, volumes compris
```

Chaque version a son projet compose (`dhhc-local-<version>`) et ses propres
volumes, distincts de ceux du contrôle Docker et de tout quickstart par défaut
(`datahub_*`). Une seule version tourne à la fois, sur les ports par défaut :
`up` refuse de démarrer si un autre serveur répond déjà sur 8080. Un `up`
suivant redémarre la même instance sur ses données.

N'utilisez pas `datahub docker nuke` : quel que soit le projet, il supprime
aussi les volumes `datahub_mysqldata`, `datahub_broker`… d'un quickstart par
défaut.

### Sous Windows

Les scripts `scripts/*.sh` se lancent avec **Git Bash** (fourni avec Git pour
Windows), depuis la racine du dépôt, avec Docker Desktop démarré. Ils utilisent
`uv` et `docker` de Windows et le `.venv` du projet.

Depuis un terminal Git Bash :

```bash
scripts/datahub-local.sh 1.7.0 up
```

Depuis PowerShell, appelez Git Bash par son chemin complet :

```powershell
& "C:\Program Files\Git\bin\bash.exe" scripts/datahub-local.sh 1.7.0 up
```

**Ne tapez pas `bash` seul dans PowerShell ou cmd.** Cette commande lance
`C:\Windows\System32\bash.exe`, le bash de **WSL**. Le script tournerait
alors dans la distribution Linux, avec son propre `uv`, sans le `.venv` du
projet, et éventuellement face au moteur Docker de WSL, celui d'un quickstart
que vous y auriez lancé. Pour vérifier lequel vous appelez :
`Get-Command bash -All` dans PowerShell.

## Lancer un catalogue HDH local

Pour essayer `push-hdh` sans toucher à une instance partagée. Il faut un clone de
l'[API du catalogue](https://gitlab.com/healthdatahub/boas/hdh/catalogue-de-metadonnees/api),
avec son environnement Python installé dans `.venv`. Les étapes 1 à 3 se font dans ce
clone.

1. **Libérer le port 8080.** Le catalogue y publie Keycloak, comme DataHub son GMS. Dans
   `docker-compose.dev.yml`, publier Keycloak sur 8081 (`8081:8080`), et adapter ses adresses
   dans `.env.dev`.

2. **Démarrer Fuseki, Keycloak et le validateur SHACL** :

   ```bash
   docker compose -f docker-compose.dev.yml up -d
   ```

   Fuseki et Keycloak n'ont pas de volume : `docker compose down`, ou les cibles
   `docker-compose-down` et `docker-compose-reload` du makefile, effacent les jeux et les
   comptes. Si le clone a été déplacé, Keycloak et le validateur ne redémarrent plus ; les
   recréer sans toucher à Fuseki :

   ```bash
   docker compose -f docker-compose.dev.yml up -d --no-deps --force-recreate keycloak shacl-validator
   ```

3. **Lancer l'API**, qui n'est pas un conteneur (sous Windows ; ailleurs, `.venv/bin/python`) :

   ```powershell
   .venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --env-file .env.dev
   ```

   Les noms `keycloak`, `fuseki` et `shacl-validator` doivent désigner `127.0.0.1` dans le fichier
   `hosts`. Relancer l'API après avoir recréé Keycloak.

4. **Obtenir une clé API** : dans Keycloak (`http://localhost:8081`, comptes dans le README du
   catalogue), donner le rôle `data-provider` au compte utilisé, puis appeler
   `POST /api-keys/generate` avec son jeton. La clé n'est affichée qu'une fois. La mettre dans
   `HDH_API_KEY`.

5. **Pousser** depuis ce dépôt, avec un fichier d'état à part, d'abord à blanc :

   ```bash
   uv run dh-healthdcat push-hdh --dry-run --hdh-url http://localhost:8000 \
     --base-uri https://example.org --state-file etat-essai.json --urn urn:li:dataProduct:<id>
   ```

   Même à blanc, la commande vérifie la clé : l'API doit tourner. Les jeux poussés arrivent non
   publiés.

## Élargir la plage des versions DataHub

La plage des *Versions DataHub supportées* fait foi dans `pyproject.toml`
(contrainte `acryl-datahub`) et ne contient que des versions vérifiées
(`docs/adr/0004-support-versions-datahub.md`). Une nouvelle mineure du serveur
(1.8, 1.9…) n'y entre que par une PR d'élargissement, revue humainement, qui
exige le contrôle Docker local. Il n'est jamais lancé en CI.

Les montées de patch (`1.7.0.x → 1.7.0.y`) ne sont pas concernées : Dependabot
les classe `semver-patch` et elles restent en auto-merge, sans contrôle Docker.

Une mineure du serveur peut sortir avant le client `acryl-datahub` de même
version (cas de la 1.10). Elle entre alors dans la plage par la même procédure,
vérifiée avec le client du lock. Quand ce client est publié, Dependabot ouvre une
PR `semver-minor`, sans auto-merge : la revoir à la main et y **relancer le
contrôle Docker** de cette mineure avant de la merger (étapes 2 et suivantes
ci-dessous).

### Prérequis

- Docker, avec environ 8 Go de RAM disponibles.
- Sous Windows : Git Bash, pas le `bash` de WSL (voir « Sous Windows »
  ci-dessus).
- Les ports 8080, 9002, 3306, 9092 et 9200 libres : **arrêtez tout autre
  quickstart DataHub** avant de lancer le contrôle (`docker compose -p datahub
  stop` conserve ses données). Le script refuse de démarrer si un serveur répond
  déjà sur 8080.

Le script isole ses données dans des volumes propres à la version
(`dhhc-verify-<version>_*`) et les supprime à la fin. Ne lancez pas
`datahub docker quickstart --version …` à la main pour ce contrôle : le compose
du quickstart nomme ses volumes en dur (`datahub_*`), et un serveur d'une
autre version démarrerait sur les données de votre instance locale.

### Procédure

1. Dans la PR d'élargissement (ouverte par Dependabot ou à la main), porter le
   plafond de la contrainte à la mineure suivante (`acryl-datahub>=1.7,<1.9`
   pour accueillir la 1.8), puis `uv lock`. Le plafond doit rester la dernière
   mineure vérifiée. Si le client de cette mineure n'est pas encore publié, le
   client du lock ne change pas. Le commit est un `feat` (voir « Ce qui
   déclenche une release »).
2. Lancer le contrôle contre la nouvelle version du serveur :

   ```bash
   scripts/verify-datahub-version.sh 1.8.0
   ```

   Il démarre le serveur, charge les définitions des SP
   (`dh-healthdcat properties`) et le seed de `tests/integration/seed/`, attend
   que les définitions et les aspects de `metadata.json` soient lisibles
   (écritures et index asynchrones), exporte le DataProduct, le valide avec les
   règles embarquées de la Release 8 et le compare par isomorphisme RDF à
   `tests/integration/expected/datahub-<mineure>.ttl`.
   Comptez une dizaine de minutes. `--keep` laisse le serveur tourner pour
   l'inspecter.
3. Lire le résultat :
   - **Sortie 0** : export conforme et identique à la référence.
   - **Délai d'attente dépassé** : des définitions ou des aspects du seed restent
     illisibles, le script les liste. Si l'absence persiste au relancement,
     l'examiner comme une incompatibilité possible.
   - **Échec SHACL** : l'export n'est plus conforme sur cette version. C'est
     une incompatibilité à corriger, dans `reader/graph.py` seulement (seule
     frontière avec DataHub, ADR-0004 §4).
   - **Écart avec la référence** : le diff liste les triples présents d'un seul
     côté (`-` référence, `+` export). Chaque écart est soit une régression à
     corriger, soit un changement voulu à expliquer dans la PR.
4. Pour une mineure qui n'a pas encore de référence, ou quand un écart est
   voulu, régénérer la référence puis la commiter dans la PR :

   ```bash
   scripts/verify-datahub-version.sh 1.8.0 --update-reference
   ```

   Relancer ensuite le contrôle sans l'option : un second passage sur un
   serveur neuf doit donner un graphe identique. Si une valeur dépend du moment
   de l'ingestion, la normaliser dans `scripts/compare_reference.py` et
   documenter pourquoi.
5. Cocher la case « contrôle Docker passé sur X.Y » du modèle de PR.

## Contrôler la conformité avec le validateur officiel

Le validateur HealthData@EU de la Commission européenne est le seul arbitre de la
conformité d'un export à la Release 8
(`docs/adr/0007-reference-officielle-et-release-cible.md`) :

```bash
scripts/validate-official.sh              # exports de référence, complets et non conformes
scripts/validate-official.sh export.ttl   # un ou plusieurs autres fichiers
```

Prérequis : Docker, et Git Bash sous Windows. Le premier passage télécharge les
fichiers officiels (36 Mo) dans `.cache/` et vérifie leurs sommes. Comptez ensuite
2 à 4 minutes, surtout pour le démarrage du validateur. Le profil (`public`,
`restricted` ou `non-public`) est choisi d'après `dct:accessRights`.

Les exports complets (`tests/integration/conformance/exports/`) remplissent toutes les
propriétés du modèle pivot, dans les trois profils. Un champ ajouté au modèle doit l'être
aussi dans `tests/fixtures/full_dataset.py`. Après un changement voulu du mapping, les
régénérer avec `uv run python -m tests.fixtures.full_dataset`.

Le même contrôle compare la **validation embarquée** (`validate/`, règles officielles
exécutées avec pyshacl) au validateur officiel : elle doit relever les mêmes violations. Les
exports non conformes (`tests/integration/conformance/non-conformes/`) servent à cela ; les
régénérer avec `uv run python -m tests.fixtures.non_conforming`.

Les règles et les codes embarqués (`src/dh_healthdcat/validate/release8/`) sont extraits des
fichiers officiels. Ne pas les modifier à la main ; après un changement du manifeste :

```bash
uv run python scripts/build_embedded_rules.py .cache/validateur-officiel
```

Les violations connues des exports de référence sont dans
`tests/integration/conformance/residual-violations.yml`, chacune avec son ticket.
L'objectif est une liste vide. Lire le résultat :

- **Violation nouvelle** : la corriger. Ne l'ajouter à la liste qu'avec un ticket qui
  la suit, et l'expliquer dans la PR.
- **Violation manquée, ou relevée par la validation embarquée seule** : les deux
  validations divergent. Corriger `validate/shacl.py` ou le script qui génère les règles.
- **Entrée inutile** : la violation a disparu, en tout ou en partie. Retirer l'entrée,
  ou réduire son `count`, dans la même PR.
- **Erreur du contrôle** (code de sortie 2) : l'export n'est pas en cause. Si un
  fichier officiel a été modifié, relire le changement avant de mettre à jour
  `tests/integration/conformance/manifest.yml`.

La CI lance ce contrôle sur chaque PR (job `validateur officiel`). Il n'est pas
obligatoire pour merger, car il dépend du site de la Commission.

## Règles de CI, de sécurité et de release

Les règles que ce dépôt suit pour la CI, les dépendances, la sécurité et les
releases sont dans
[`docs/standards/ci-cd-security-quality.md`](docs/standards/ci-cd-security-quality.md).
Tout écart se justifie dans un ADR ou une spec. Le détail de leur application et ses
raisons sont dans [`docs/adr/0002-politique-de-commits.md`](docs/adr/0002-politique-de-commits.md)
et [`docs/adr/0003-chaine-ci-cd.md`](docs/adr/0003-chaine-ci-cd.md).

## Avant de proposer une modification

1. `uv run pytest` doit passer.
2. Toute nouvelle correspondance de champ DataHub → HealthDCAT-AP doit être
   reflétée dans `docs/mapping.md`.
3. Si le changement touche un vocabulaire contrôlé (`vocab/*.yml`),
   vérifier la valeur exacte dans la documentation officielle (ADR-0007), puis avec
   le validateur officiel, plutôt que de supposer l'identifiant DPV/DCAT-AP nu
   (voir `vocab/README.md`).
