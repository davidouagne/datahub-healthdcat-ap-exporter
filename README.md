# datahub-healthdcat-ap-exporter

[![CI](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/actions/workflows/ci.yml/badge.svg)](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/actions/workflows/ci.yml)
[![codecov](https://codecov.io/gh/davidouagne/datahub-healthdcat-ap-exporter/graph/badge.svg)](https://codecov.io/gh/davidouagne/datahub-healthdcat-ap-exporter)
[![PyPI](https://img.shields.io/pypi/v/dh-healthdcat.svg)](https://pypi.org/project/dh-healthdcat/)
[![Python versions](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](https://pypi.org/project/dh-healthdcat/)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)

Exporte des jeux de données de santé catalogués dans [DataHub](https://datahubproject.io/) vers le standard [HealthDCAT-AP](https://healthdcat-ap.github.io/) — en fichier Turtle ou directement vers l'API du [Catalogue de métadonnées de la Plateforme des Données de Santé](https://catalogue-metadonnees.health-data-hub.fr/) (HDH).

L'outil s'adresse à tout **adoptant** : un entrepôt ou un producteur de données de santé qui catalogue ses jeux dans DataHub et veut les publier en HealthDCAT-AP. Il lit DataHub sans jamais y écrire.

## Principe

Un **DataProduct** DataHub devient un `dcat:Dataset` HealthDCAT-AP. Ses assets (Datasets DataHub) deviennent des `dcat:distribution` — ou des `adms:sample` s'ils portent le tag `dcat:sample`. Si le DataProduct déclare des output ports, seuls ces ports deviennent des distributions. Le schéma de chaque asset (`schemaMetadata`) devient une `csvw:Table`, `csvw:Schema` et `csvw:Column`.

Le mapping complet, avec ses justifications et les corrections apportées en cours d'implémentation (vérifiées avec les règles SHACL officielles de HealthDCAT-AP), est documenté dans [`docs/mapping.md`](docs/mapping.md).

```
DataHub GMS
    │  DataHubGraph.get_entity_semityped()
    ▼
┌─────────────┐   modèle pivot     ┌──────────────┐   rdflib.Graph   ┌───────────────┐
│  reader/    │ ─── dataclasses ─▶│   mapping/   │ ──── triples ───▶│  emit/        │
│ (extraction)│   HealthDataset    │ (traduction) │                  │(sérialisation)│
└─────────────┘                    └──────────────┘                  └──────┬────────┘
                                          │                                 │
                                  validate/ (SHACL)                         ├─▶ fichier .ttl
                                  pyshacl, avant tout envoi                 └─▶ POST /ingest (HDH)
```

## Démarrage rapide

Parcours d'un nouvel adoptant, de l'installation au premier export. Chaque étape est détaillée plus bas.

1. **Installer** l'outil, dans un environnement qui accède à votre DataHub :
   ```bash
   pip install dh-healthdcat
   ```
2. **Se connecter à DataHub** : `dh-healthdcat` réutilise la configuration de la CLI `datahub` (`DATAHUB_GMS_URL`/`DATAHUB_GMS_TOKEN` ou `~/.datahubenv`, voir « Configuration DataHub »).
3. **Créer les structured properties** que l'exporteur lit :
   ```bash
   dh-healthdcat properties --output structured-properties.yml
   datahub properties upsert -f structured-properties.yml
   ```
4. **Déclarer l'URI de base**, l'espace de noms HTTP sous lequel l'exporteur forge les identifiants de vos jeux, dans `.dh-healthdcat.yml` :
   ```yaml
   profiles:
     dev:
       url: https://dev.catalogue.health-data-hub.fr
       base_uri: https://example.org
   ```
5. **Renseigner les SP `healthdcatap.*`** sur vos DataProducts (UI DataHub, `datahub dataproduct upsert`, ou votre propre connecteur). `docs/mapping.md` indique les propriétés exigées et recommandées.
6. **Exporter, vérifier, puis pousser** :
   ```bash
   dh-healthdcat export-file --output catalogue.ttl
   dh-healthdcat validate catalogue.ttl
   export HDH_API_KEY=mdc_...   # clé data-provider du catalogue HDH
   dh-healthdcat push-hdh --dry-run
   ```

## Installation

```bash
pip install dh-healthdcat
```

Pour garder l'état de poussée sur S3 (voir « État de poussée sur S3 ») :

```bash
pip install 'dh-healthdcat[s3]'
```

Pour contribuer (installation éditable, outils de développement) :

```bash
uv venv .venv
uv pip install -e ".[dev]"
```

### Versions DataHub supportées

La plage des versions du serveur DataHub (GMS) supportées fait foi dans
`pyproject.toml`, contrainte `acryl-datahub` : la version du client installé et
celle du serveur visé suivent la même plage. Elle ne contient que des versions
vérifiées ; une mineure plus récente n'y entre qu'après vérification (voir
`docs/adr/0004-support-versions-datahub.md`).

Au démarrage, `export-file` et `push-hdh` lisent la version du serveur sur
`/config`. Hors plage, version non reconnue ou DataHub Cloud : un
avertissement, et la commande continue. Avec `--strict-version`, ces mêmes cas
la font échouer (code 1), avant toute lecture du catalogue.

### Configuration DataHub

`dh-healthdcat` se connecte au GMS via `DataHubGraph.get_default_graph()` — exactement la même résolution que la CLI `datahub` elle-même. Si `datahub` (ou tout script `acryl-datahub`) fonctionne déjà sur ce poste, `dh-healthdcat` fonctionnera sans configuration supplémentaire.

Deux façons de configurer la connexion, par ordre de priorité :

1. **Variables d'environnement** — prioritaires sur le fichier de config :
   ```bash
   export DATAHUB_GMS_URL=http://localhost:8080
   export DATAHUB_GMS_TOKEN=...   # si l'instance exige une authentification
   ```
2. **`~/.datahubenv`** — créé par `datahub init` (mode interactif : demande l'URL du GMS et un jeton d'accès) :
   ```yaml
   gms:
     server: http://localhost:8080
     token: ''
   ```

Référence officielle : [DataHub CLI — docs.datahub.com/docs/cli](https://docs.datahub.com/docs/cli).

### Définitions des structured properties

L'exporteur lit ses métadonnées dans des structured properties (SP) DataHub. Leurs définitions (type, cardinalité, valeurs autorisées, types d'entités) sont livrées avec le paquet, et correspondent exactement à la version installée :

```bash
dh-healthdcat properties --output structured-properties.yml
datahub properties upsert -f structured-properties.yml
```

Toutes les SP sont préfixées `healthdcatap.` (ADR-0005). L'ancien préfixe `fr.aphp.healthdcat.` n'est plus lu : sur une instance qui ne définit que celui-ci, `export-file` et `push-hdh` s'arrêtent au lancement avec une erreur unique qui renvoie au guide de migration de la 0.3.0 ([`docs/migration-0.3.0.md`](docs/migration-0.3.0.md)).

**Montée de version.** Quand une version retire une valeur autorisée, DataHub refuse `upsert` et s'arrête à cette propriété : les suivantes ne sont pas mises à jour. C'est le cas de la 0.6.0, qui retire `Death` et `Other` de `healthdcatap.personalData`, et `Other` de `healthdcatap.distributionFormat`. Suivre alors le guide [`docs/migration-0.6.0.md`](docs/migration-0.6.0.md), qui couvre aussi les autres changements de cette version.

`healthdcatap.applicableLegislation` est un autre cas : toute sa liste de valeurs autorisées disparaît, pour accepter aussi l'URI d'un texte de loi. DataHub accepte ce retrait complet. Appliquer les nouvelles définitions suffit, et les valeurs saisies restent valables et trouvées par la recherche (essayé le 2026-12-23 sur un serveur 1.10.0, pas sur les versions antérieures). DataHub refuse ensuite d'y remettre une liste. Si vous chargez vos définitions autrement, omettre le champ des valeurs autorisées : DataHub refuse une liste vide.

Les valeurs autorisées sont celles des vocabulaires que l'exporteur sait résoudre. `healthdcatap.referenceSpecification` et `healthdcatap.applicableLegislation` admettent aussi des URI : leur saisie est libre, et leur description cite les codes connus. `dh-healthdcat` n'écrit jamais dans DataHub : c'est vous qui appliquez le fichier, et vous pouvez restreindre ces valeurs dans votre propre registre, sauf pour une propriété déjà chargée sans liste.

Ne pas confondre avec la configuration du **Catalogue de métadonnées de la PDS** (`--hdh-url`/`--api-key` de `push-hdh`, voir plus bas) : DataHub est la source lue, le Catalogue de métadonnées est la destination poussée.

## Usage

### Export en fichier Turtle

```bash
dh-healthdcat export-file --base-uri https://example.org --output catalogue.ttl
dh-healthdcat export-file --urn urn:li:dataProduct:b78435bfad26dab4c11e6e41c2a72b53 --output un-jeu.ttl
dh-healthdcat export-file --domain "Biologie" --tag publiable --format json-ld --split-per-dataset --output out/
dh-healthdcat export-file --tag publiable --tag urgences --tag-mode all --exclude-tag dcat:sample --output prod.ttl
```

L'URI de base est obligatoire : `--base-uri`, ou `base_uri` dans le profil du fichier de configuration (voir « Configuration de l'instance »). Les exemples suivants supposent qu'un profil la déclare.

Chaque DataProduct est validé individuellement avec les règles SHACL officielles de HealthDCAT-AP Release 8, embarquées dans le paquet (ni réseau, ni Docker). Le profil dépend du droit d'accès : `PUBLIC`, `RESTRICTED` ou `NON_PUBLIC` ; un jeu invalide (champ exigé par la Release 8 absent, structured property définie autrement sur le serveur DataHub, ou violation SHACL) est **exclu de l'export, pas l'export entier** — les autres DataProducts sélectionnés sont écrits normalement (`--no-strict` pour l'inclure quand même malgré ses erreurs, utile en exploration ; un jeu impossible à écrire en RDF, par exemple si son identifiant contient une espace, reste exclu). Sans `--no-strict`, le code de sortie est non nul dès qu'au moins un jeu a été exclu, même si le fichier produit contient les autres. Un jeu invalide produit un message explicite :

```
ERREUR: DataProduct "Imagerie médicale" : healthdcatap:healthCategory manquant → champ DataHub : healthdcatap.healthCategory
  -> "Imagerie médicale" exclu de l'export : erreurs ci-dessus (--no-strict pour forcer)
```

Un champ seulement recommandé par la Release 8 donne un avertissement, sans exclure le jeu. Un élément incomplet que la Release 8 n'exige pas, par exemple un publisher sans nom, est omis de l'export, avec un avertissement lui aussi. `docs/mapping.md` donne le niveau de chaque champ.

**Sémantique de sélection** (`--domain`/`--tag`/`--tag-mode`/`--exclude-tag`, partagée par `export-file` et `push-hdh`, évaluée côté serveur en une seule requête de recherche) :

- Plusieurs `--domain` sont combinés en OU (au moins un des domaines).
- Plusieurs `--tag` sont combinés en OU par défaut (`--tag-mode any`) ; `--tag-mode all` exige la présence de tous les tags donnés.
- `--exclude-tag` (répétable) retire tout DataProduct portant l'un des tags exclus, quels que soient les autres critères.
- `--domain` et `--tag`/`--exclude-tag` entre eux sont combinés en ET.
- Les DataProducts trouvés sont traités dans l'ordre de leur URN, quel que soit l'ordre rendu par DataHub.
- `--urn` est **prioritaire** : s'il est fourni, les DataProducts nommés sont traités tels quels, dans l'ordre donné, et `--domain`/`--tag`/`--exclude-tag` sont ignorés (un avertissement est émis s'ils sont fournis en même temps).

### Rejouer un export sans DataHub

Pour reproduire un défaut ailleurs, enregistrez un **instantané** : tout ce que l'export a lu dans DataHub, dans un fichier JSON.

```bash
dh-healthdcat export-file --tag publiable --output catalogue.ttl --save-snapshot instantane.json
dh-healthdcat export-file --from-snapshot instantane.json --base-uri https://example.org --output rejeu.ttl
```

Le rejeu n'utilise ni réseau ni DataHub. Avec la même version de l'exporteur et d'`acryl-datahub`, la même URI de base et les mêmes options, il donne un fichier identique à l'octet près.

> **Données personnelles** : l'instantané peut contenir des noms et des emails de contact. Il contient aussi les aspects DataHub lus en entier, donc des champs que l'export n'utilise pas, comme les `customProperties` des assets. Relisez-le avant de le transmettre, et ne le versionnez pas dans Git.

- **Contenu** : DataProducts choisis, aspects lus, taille du dernier profil des assets, définitions des structured properties et version du serveur. Le reste du profil, qui peut contenir des valeurs réelles des données, n'est pas enregistré.
- **Absents** : l'adresse et le jeton de DataHub, et l'URI de base, à fournir au rejeu (`--base-uri` ou profil).
- **Sélection** : elle est dans l'instantané. `--from-snapshot` refuse donc `--urn`, `--domain`, `--tag` et `--exclude-tag` (code de sortie 2).
- **Export interrompu par une erreur** : l'instantané est écrit quand même, avec ce qui a été lu jusque-là. Rien n'est écrit si la commande s'arrête avant de lire un DataProduct (version du serveur refusée, ancien préfixe, sélection vide).
- **Format inconnu** : un instantané d'un autre format est refusé, avec le format attendu (code de sortie 2).

### Valider un fichier RDF isolé

```bash
dh-healthdcat validate catalogue.ttl
dh-healthdcat validate export.jsonld --format json-ld
```

Indépendant de DataHub — utile pour un fichier édité à la main, produit par un autre outil, ou récupéré du HDH. Code de sortie 0 si conforme, 1 sinon (violations affichées). Un avertissement n'empêche pas la conformité. Un catalogue de plusieurs jeux est validé jeu par jeu, chacun avec le profil de son `dct:accessRights`.

Ces règles sont celles du validateur officiel de la Commission européenne, qui reste l'arbitre (ADR-0007) ; la CI vérifie que les deux relèvent les mêmes violations. Sources et licences : [`NOTICE.md`](src/dh_healthdcat/validate/release8/NOTICE.md).

### Poussée vers le catalogue HDH

```bash
export HDH_API_KEY=mdc_...
dh-healthdcat push-hdh --hdh-url https://catalogue.health-data-hub.fr --dry-run
dh-healthdcat push-hdh --hdh-url https://catalogue.health-data-hub.fr
```

Idempotent : une correspondance URN DataHub → id HDH est conservée (`.dh-healthdcat-state.json` par défaut) pour mettre à jour un jeu déjà poussé plutôt que d'en créer un doublon. Aucune requête réseau n'est émise pour un jeu qui ne passe pas la validation SHACL.

L'état est écrit immédiatement après chaque jeu poussé avec succès (écriture atomique), pas seulement à la fin du lot : une poussée interrompue (Ctrl-C, coupure réseau) reprend sans dupliquer les jeux déjà envoyés. Si l'état ne peut pas être écrit (disque plein, fichier verrouillé), l'envoi s'arrête, avant toute nouvelle création ; s'il cesse d'être accessible juste après une création, `push-hdh` affiche l'id attribué par le HDH, à ajouter à la main dans le fichier. Un fichier d'état inaccessible, ou dont le contenu n'est pas un état de poussée, est refusé avant tout envoi. L'état est cloisonné par instance (par URL normalisée) : pousser vers deux instances avec le même `--state-file` ne mélange jamais leurs ids.

**Ne lancez qu'un `push-hdh` à la fois par instance**, et par état s'il est partagé entre instances : l'état n'a pas de verrou. Deux envois simultanés peuvent créer un jeu en double, ou perdre un id que l'autre vient d'enregistrer.

#### Création non confirmée

Chaque création est notée dans l'état avant d'être envoyée. Si `push-hdh` est interrompu pendant l'envoi, ou si aucune réponse claire n'arrive (délai dépassé, connexion coupée, réponse illisible, erreur 502, 503 ou 504), le jeu existe peut-être dans le Catalogue, sans que son id soit connu. Aux envois suivants, ce jeu n'est pas envoyé, les autres continuent, et le code de sortie vaut 1. `--dry-run` l'annonce aussi.

Cherchez le jeu dans le Catalogue, puis corrigez l'état à la main :

- **Le jeu existe** : ajoutez son id dans `instances`, comme le montre le message. La note s'efface à l'envoi suivant.
- **Il n'existe pas** : retirez sa ligne de la section `unconfirmed`. Il sera créé à l'envoi suivant.

```json
{
  "version": 2,
  "instances": {"https://catalogue.health-data-hub.fr": {"urn:li:dataProduct:autre": "3f0c…"}},
  "unconfirmed": {
    "https://catalogue.health-data-hub.fr": {"urn:li:dataProduct:essai": "2026-12-30T16:05:12+00:00"}
  }
}
```

Deux cas restent à surveiller :

- **Erreur 500 du HDH** : elle ne bloque pas le jeu, car le HDH y répond aussi pour des jeux qu'il ne crée pas. Le message demande de vérifier dans le Catalogue avant de relancer, sinon un doublon est possible.
- **Jeu créé sans propriétaire** : si le HDH échoue juste après la création, le jeu existe, mais toute mise à jour est refusée (404). Demandez à l'administrateur du Catalogue de le supprimer, puis retirez de l'état son id et, si elle y est encore, sa ligne de la section `unconfirmed`.

#### Turtle envoyé

`push-hdh` garde le Turtle de chaque jeu envoyé, pour pouvoir comparer ce que le HDH a conservé à ce qu'il a reçu. Les fichiers sont à côté de l'état de poussée, en local ou sur S3, dans un dossier qui porte son nom suivi de `.turtle` (`.dh-healthdcat-state.json.turtle/` par défaut) : un par instance et par jeu.

> **Données personnelles** : ces fichiers peuvent contenir des noms et des emails de contact. Limitez l'accès à ce dossier, et ne le versionnez pas dans Git. Sur un bucket S3 avec gestion des versions, les anciens Turtle y restent comme versions antérieures.

- **Remplacé à chaque envoi** : l'ancien Turtle est supprimé avant l'envoi, le nouveau écrit après. Un envoi raté n'en laisse donc aucun.
- **Ancien Turtle impossible à supprimer** : ce jeu n'est pas envoyé, les autres continuent (code de sortie 1).
- **Nouveau Turtle impossible à écrire** : un avertissement le dit, et l'envoi continue.
- `--dry-run` n'écrit et ne supprime rien.

#### Vérifier ce que le HDH a conservé

Le HDH répond 200 même quand il perd des propriétés. `verify-hdh` relit chaque jeu de l'état de poussée et le compare au Turtle envoyé :

```bash
dh-healthdcat verify-hdh --profile prod
```

```text
"Venues et séjours" (58dd7b39-…) : 1 écart(s) avec le Turtle envoyé, 37 changement(s) connu(s) du HDH
  ÉCART : dcat:distribution/dcat:byteSize : '123456' devenu '9123456'
  connu : dcat:landingPage : <https://example.org/jeu> perdu — lue, mais sans champ dans le modèle du HDH
```

- **Changement connu** : affiché en information. La liste est dans `src/dh_healthdcat/emit/hdh_known_changes.yml`, tirée de `docs/research/hdh-healthdcat-ap-gaps.md`.
- **Écart** : tout autre changement, y compris une modification faite à la main dans le Catalogue. Code de sortie 1.
- **Jeu impossible à lire** (supprimé du Catalogue, par exemple) : code de sortie 1, mais les autres jeux sont vérifiés.
- **Aucun Turtle conservé** : « non vérifiable », simple avertissement. Le prochain `push-hdh` en gardera un.
- **Aucun jeu connu pour cette instance** : code de sortie 1, car l'URL ou l'emplacement de l'état est sans doute faux.

La commande n'écrit rien et ne lit pas DataHub. `--hdh-url`, `--profile`, `--config` et `--state-file` suivent les mêmes règles que pour `push-hdh`. La clé API n'est pas nécessaire ; elle est envoyée si sa variable d'environnement est définie.

#### Configuration de l'instance (profils)

Plutôt que de retaper `--hdh-url` à chaque appel, déclarer une fois ses instances dans `.dh-healthdcat.yml` (répertoire courant ou `~`, committable — **aucun secret n'y figure**) :

```yaml
default_profile: dev
profiles:
  dev:
    url: https://dev.catalogue.health-data-hub.fr
  preprod:
    url: https://preprod.catalogue.health-data-hub.fr
    api_key_env: HDH_API_KEY_PREPROD   # variable dédiée, optionnel (sinon HDH_API_KEY)
  prod:
    url: https://catalogue.health-data-hub.fr
    base_uri: https://example.org   # URI de base de l'adoptant
```

```bash
dh-healthdcat push-hdh --profile preprod --dry-run
dh-healthdcat push-hdh --profile prod
```

Un nom de profil inconnu est toujours une erreur qui liste les profils déclarés (code de sortie 2), même si `--base-uri` ou `--hdh-url` est donnée et même si le nom vient de `$HDH_PROFILE` — jamais un repli silencieux sur un défaut, pour qu'une faute de frappe ne puisse jamais viser la production. Le fichier lui-même rejette toute clé `api_key:` en clair : un profil ne déclare qu'un *nom* de variable d'environnement (`api_key_env`).

Résolution par champ, chacun indépendamment, du plus prioritaire au moins prioritaire :

| Champ | Précédence |
|---|---|
| URL | `--hdh-url` `>` `$HDH_URL` `>` `url` du profil sélectionné |
| Profil | `--profile` `>` `$HDH_PROFILE` `>` `default_profile` du fichier `>` l'unique profil s'il n'y en a qu'un |
| Fichier de config | `--config` `>` `$HDH_CONFIG` `>` `./.dh-healthdcat.yml` `>` `~/.dh-healthdcat.yml` (premier trouvé, pas de fusion) |
| Variable de clé API | `--api-key-env` `>` `api_key_env` du profil `>` `HDH_API_KEY` |
| URI de base | `--base-uri` `>` `base_uri` du profil sélectionné — **obligatoire**, sans valeur par défaut |
| État de poussée | `--state-file` `>` `state_file` du profil sélectionné `>` `.dh-healthdcat-state.json` dans le répertoire courant |
| Adresse d'un S3 hors AWS | `s3_endpoint_url` du profil sélectionné |

L'**URI de base** est l'espace de noms HTTP de l'adoptant : l'exporteur y forge `dct:identifier` (`<base>/dataset/<id>`). `export-file` et `push-hdh` la lisent dans le profil (`--config`/`--profile` valent aussi pour `export-file`) ou via `--base-uri`. Sans l'une ni l'autre, la commande s'arrête avant tout appel réseau (code de sortie 2). De même si l'URI contient une espace, un `?` ou un `#`.

La clé API est obligatoire pour `push-hdh` : absente, la commande s'arrête avant tout appel réseau (code de sortie 2). Refusée par le HDH, elle donne le code 1.

Sans fichier de configuration, `push-hdh --hdh-url … --base-uri …` (clé dans `$HDH_API_KEY`) fonctionne comme avant.

#### État de poussée sur S3

Dans un conteneur sans disque durable, un état local disparaît avec le conteneur, et l'envoi suivant recrée tous les jeux en double. Gardez-le alors sur S3 :

```yaml
profiles:
  prod:
    url: https://catalogue.health-data-hub.fr
    base_uri: https://example.org
    state_file: s3://mon-bucket/dh-healthdcat/prod   # dossier, pas fichier
    s3_endpoint_url: https://s3.example.org          # seulement hors AWS
```

```bash
pip install 'dh-healthdcat[s3]'
export AWS_ACCESS_KEY_ID=...
export AWS_SECRET_ACCESS_KEY=...
export AWS_REGION=eu-west-3        # si votre S3 en demande une
dh-healthdcat push-hdh --profile prod
```

- **Emplacement** : l'URL désigne un dossier, où l'état s'appelle `.dh-healthdcat-state.json`. `--state-file s3://…` l'emporte sur le profil ; l'adresse d'un S3 hors AWS vient toujours du profil, jamais de `AWS_ENDPOINT_URL`.
- **Identifiants** : lus uniquement dans `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` et, pour des identifiants temporaires, `AWS_SESSION_TOKEN`. Ni `~/.aws/credentials`, ni le rôle de la machine ne servent. Un fichier de configuration qui contient un identifiant S3 est refusé (code de sortie 2).
- **Droits** : `s3:GetObject` et `s3:PutObject` sur ce fichier, `s3:PutObject` et `s3:DeleteObject` sur le dossier `.dh-healthdcat-state.json.turtle/`, et `s3:ListBucket` sur le bucket. Sans `s3:DeleteObject`, aucun jeu n'est envoyé. Sans `s3:ListBucket`, S3 répond « accès refusé » pour un état qui n'existe pas encore, et le premier envoi s'arrête.
- **Absent ou inaccessible** : un état absent est un état vide. Un accès refusé, un bucket inconnu, un S3 injoignable ou un contenu illisible arrêtent la commande avant tout envoi.
- **Passer du local à S3** : copiez d'abord votre fichier d'état dans ce dossier, sous le nom `.dh-healthdcat-state.json`. Sinon, tous les jeux sont recréés. Copiez aussi le dossier des Turtle envoyés, sous le nom `.dh-healthdcat-state.json.turtle/`, puis supprimez-le du disque.

## Structure du dépôt

```
src/dh_healthdcat/
  cli.py                   # commandes export-file / validate / push-hdh / verify-hdh / properties (Typer), présentation seulement
  sp.py, sp_definitions.*  # préfixe et définitions canoniques des structured properties
  pipeline.py              # orchestration lecture→mapping→contrat de sortie→validation→décision, outcomes typés
  verification.py          # verify-hdh : ce que le HDH a conservé des jeux envoyés
  model.py                 # modèle pivot (HealthDataset, Distribution, Agent...)
  selection.py             # filtres --urn/--domain/--tag, partagés par les deux commandes
  vocabularies.py, vocab/  # vocabulaires contrôlés : code court → URI d'autorité
  iri.py                   # règle des IRI acceptées
  config.py                # résolution de l'instance du Catalogue de métadonnées (profils)
  reader/                  # DataHub → modèle pivot
  mapping/                 # modèle pivot → triples RDF
  emit/                    # sérialisation fichier, client API HDH, registre des envois (ids HDH, Turtle envoyés)
  validate/                # validation SHACL, règles officielles de la Release 8 (release8/, généré)
tests/                     # tests unitaires, fixtures sans dépendance réseau
docs/mapping.md            # documentation vivante du mapping
```

## Tests

```bash
uv run pytest
```

Aucun test ne nécessite d'instance DataHub ou d'instance Catalogue de métadonnées de la PDS : le reader est testé contre un double (`tests/fixtures/fake_datahub.py`), le mapping et la validation SHACL contre des graphes construits à la main.

## Statut

Implémentés et testés : le mapping, l'export fichier, la poussée API avec idempotence, et la configuration de l'instance par profils avec état cloisonné (voir « Configuration de l'instance » ci-dessus). `push-hdh` a été validé de bout en bout contre une instance HDH locale réelle le 2026-08-16 : jeu créé, `.dh-healthdcat-state.json` écrit au format v2 cloisonné par instance.

## Origine

L'exporteur est né à l'AP-HP, pour publier les métadonnées de son Entrepôt de Données de Santé (EDS) vers le Catalogue HDH. L'AP-HP en est l'**adoptant d'origine**, pas un cas particulier du code : depuis la 0.3.0 (ADR-0005), les structured properties portent un préfixe neutre (`healthdcatap.*`), leurs définitions sont publiées par ce dépôt, et l'URI de base se déclare explicitement. Un catalogue qui utilise encore l'ancien préfixe `fr.aphp.healthdcat.*` doit suivre le guide de migration (`docs/migration-0.3.0.md`).

Côté AP-HP, les DataProducts sont ingérés dans DataHub par un connecteur maison (`datahub-yaml-source`). Leur curation (peupler les `healthdcatap.*`) reste à faire pour la plupart : sans ces propriétés, un DataProduct est exclu de tout export strict.

## Licence

Apache-2.0 — voir [LICENSE](LICENSE). Développé par David Ouagne.
