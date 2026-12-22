# Migrer vers dh-healthdcat 0.6.0

La 0.6.0 rend les exports conformes à **HealthDCAT-AP Release 8** (ADR-0007) : URI européennes,
nouvelle structure, validation par les règles officielles. Ce guide s'adresse à un adoptant
qui exporte déjà avec la 0.5.0.

## En bref

| Changement | Ce qu'il faut faire |
|---|---|
| `Death` et `Other` ne sont plus des valeurs de `healthdcatap.personalData`, ni `Other` de `healthdcatap.distributionFormat` ; DataHub refuse alors le fichier de définitions | Remplacer ces valeurs (§ 1), puis appliquer les définitions en **deux** `upsert` (§ 2) |
| Cinq libellés de `personalData` avaient un autre sens que la valeur exportée | Relire les valeurs choisies d'après eux (§ 3) |
| `healthdcatap.trustedDataHolder` n'est plus lue ni définie | La supprimer si vous le souhaitez (§ 4) |
| Les adresses web et emails invalides sont ignorés | Les corriger : certains excluent le jeu (§ 5) |
| Seuls les champs exigés par la Release 8 excluent un jeu | Vérifier la sélection : `push-hdh` peut envoyer des jeux exclus jusqu'ici (§ 5) |
| Des URI et des propriétés émises changent | Rien, sauf si un consommateur s'appuie sur les anciennes (§ 6) ; certaines valeurs ne sont plus exportées (§ 5) |
| `dh-healthdcat validate` applique les règles officielles | Refaire les exports de la 0.5.0 avant de les valider (§ 7) |

Les identifiants des jeux (`dct:identifier`) ne changent pas.

L'ordre compte : corriger les valeurs **avant** d'appliquer les définitions. Une fois ces
valeurs retirées, DataHub refuse toute saisie qui les contient encore, même là où elles étaient
déjà présentes. Ne monter de version en production qu'après le § 5.

## 1. Repérer et corriger les valeurs

Installer la 0.6.0 dans un environnement à part, puis faire un export d'essai de tous les
DataProducts. `dh-healthdcat` n'écrit jamais dans DataHub.

```bash
dh-healthdcat export-file --base-uri https://example.org --output essai.ttl 2> essai.log
grep 'absente du vocabulaire' essai.log
```

Chaque valeur retirée donne un avertissement qui nomme le DataProduct et la propriété :

```
avertissement: DataProduct "Venues" : (vocabulaire) valeur "Death" absente du vocabulaire PersonalData. […]
```

Corriger dans DataHub, ou dans la source que vous ingérez :

- **`personalData`** : remplacer ou retirer `Death` et `Other`. Le DPV n'a pas de terme équivalent.
- **`distributionFormat`** : remplacer `Other` par le format réel, ou retirer la valeur. La liste européenne
  n'a pas de code « autre ».

Relancer l'export jusqu'à ne plus voir ces avertissements pour ces deux propriétés. Il ne lit que les assets
qu'il exporte : pour les autres, filtrer dans DataHub sur `distributionFormat` = `Other`.

Garder `essai.log` : il sert aussi au § 5.

## 2. Appliquer les définitions, en deux `upsert`

La 0.6.0 retire `Death` et `Other` de la liste des valeurs possibles de `healthdcatap.personalData`, et
`Other` de celle de `healthdcatap.distributionFormat`. Or DataHub refuse qu'on enlève une valeur d'une
liste existante (« Cannot restrict values that were previously allowed »). La commande `datahub properties upsert`, qui charge les définitions une par une,
échoue donc sur la première de ces propriétés, et celles qui suivent dans le fichier ne sont pas mises à jour.

DataHub accepte le retrait si la définition porte un numéro de `version`, mais la recherche ne trouve
alors plus les valeurs de la propriété. Il faut donc charger le fichier deux fois : avec ce numéro
pour retirer les valeurs, puis sans lui pour rétablir la recherche.

1. **Générer les définitions**, avec la 0.6.0 :

   ```bash
   dh-healthdcat properties --output structured-properties.yml
   ```

   Ce fichier autorise toutes les valeurs que l'exporteur sait résoudre. Si vous en avez restreint certaines
   dans votre registre, reprendre vos restrictions avant de continuer.

2. **Premier `upsert`**, avec une `version` sur ces deux propriétés seulement :

   ```bash
   sed -E '/^- id: healthdcatap\.(personalData|distributionFormat)/a\  version: "20261222000000"' \
     structured-properties.yml > premier-upsert.yml
   datahub properties upsert -f premier-upsert.yml
   ```

   Sans GNU `sed` (sous macOS par exemple), copier le fichier et ajouter la ligne `version` à la main sous
   `- id: healthdcatap.personalData` et sous `- id: healthdcatap.distributionFormat`, avec deux espaces devant.
   La valeur doit avoir 14 chiffres. Si votre définition porte déjà une `version`, en mettre une supérieure.

3. **Second `upsert`, aussitôt après**, avec le fichier d'origine, sans `version` :

   ```bash
   datahub properties upsert -f structured-properties.yml
   ```

**Ne pas s'arrêter au premier.** DataHub range les valeurs d'une propriété versionnée dans un autre
champ de recherche : les valeurs déjà saisies restent lisibles, mais la recherche et les filtres
sur ces deux propriétés ne les trouvent plus. Le second `upsert` les rétablit, sans nouvelle saisie, et le
retrait est conservé.

Procédure suivie le 2026-12-22 sur des serveurs DataHub 1.7.0.1 et 1.10.0, avec le client `acryl-datahub`
1.9.0.6. Les versions 1.8 et 1.9 du serveur n'ont pas été essayées.

## 3. Relire les valeurs aux libellés faux

Ces valeurs restent autorisées et exportées. Mais DataHub les présentait sous un libellé faux : elles ont pu être choisies pour ce sens-là.

| Valeur saisie | Ancien libellé | Ce que l'export déclare | Si l'ancien sens était voulu |
|---|---|---|---|
| `Domicile` | Adresse de décès | le domicile | retirer la valeur, ou choisir un terme plus large |
| `Identifying` | Initiales | une information identifiante | `Name`, ou garder la valeur |
| `AccountIdentifier` | URL (site personnel, profil utilisateur…) | un identifiant de compte financier | `Identifier` ou `Username` |
| `PersonalDocuments` | Documents personnels (carte d'identité, permis…) | des documents comme un journal intime | `OfficialID` ou `Passport` |
| `VehicalLicenseNumber` | Numéro de permis de conduire | le numéro d'immatriculation du véhicule | `OfficialID` |

De même pour `healthdcatap.datasetType` : relire les valeurs `APROF`, `ATTO_LEX` et `ATTO_PUB`, dont le libellé a
changé de sens. Le § 2 met tous les libellés à jour dans DataHub.

## 4. Supprimer `trustedDataHolder` (facultatif)

La Release 8 n'a pas cette propriété. L'exporteur l'ignore : la garder est sans effet. Pour la
supprimer, retirer d'abord ses valeurs des DataProducts, puis supprimer la définition :

```bash
datahub delete --urn urn:li:structuredProperty:healthdcatap.trustedDataHolder --hard
```

Supprimer la définition ne suffit pas : lors de l'essai, sur 1.7.0.1 et 1.10.0, un DataProduct portait encore sa
valeur après la commande.

## 5. Vérifier quels jeux sont exportés

Relire `essai.log` : chaque jeu exclu y est nommé. Une ligne `ERREUR` donne le champ à renseigner ; sinon, la
ligne « non conforme SHACL » est suivie des règles enfreintes.

### Jeux qui peuvent être exclus

Une adresse web ou un email invalide est désormais ignoré avec un avertissement, et compte comme absent.
À vérifier dans DataHub :

- **`accessUrl`** d'une distribution : adresse complète, avec son schéma (`https://www.x.fr`, pas
  `www.x.fr`), sans espace. À défaut, le lien externe de l'asset est utilisé. Sans adresse valide, le
  jeu est exclu.
- **HDAB** (organisme responsable de l'accès aux données) : un nom, et au moins un email ou une page web valide. Sinon, le jeu est exclu.
- **Point de contact** d'un jeu `NON_PUBLIC` : au moins un email ou une URL valide. Sinon, le jeu est
  exclu.
- **Identifiant du DataProduct** : utilisable dans une adresse, donc sans espace. Sinon, le jeu est
  exclu, même avec `--no-strict`.

D'autres valeurs ignorées n'excluent pas le jeu, mais manquent à l'export :

- **`spatialCoverage`** : code pays ou URI absolue. `FR-75` n'est plus émis.
- **`license`** : un texte qui n'est pas une adresse n'est plus émis en `dct:license`. Il reste dans le
  `dct:rights` des distributions.
- **`distributionFormat`** : sans format saisi ni extension connue dans le nom technique de l'asset, par exemple
  pour une table de base de données, `dct:format` n'est plus émis. La 0.5.0 émettait `Other`.
- **`downloadUrl`** et **`isReferencedBy`** : une adresse invalide n'est plus émise.
- **`referenceSpecification`** : une valeur absente du vocabulaire européen, code comme `OSIRIS` ou URI, n'est plus
  exportée. Le repli `<URI de base>/conformsTo/<code>` disparaît.

### Jeux qui ne sont plus exclus

La 0.5.0 excluait un jeu pour des champs que seul le HDH exigeait. Ce n'est plus le cas :

- **En `PUBLIC` et `RESTRICTED`** : mots-clés, `datasetType`, point de contact, `provenance`,
  publisher, `purpose`, `healthTheme`, `spatialCoverage`, échantillon, et taille, format et droits
  d'une distribution.
- **En `NON_PUBLIC`** : les mêmes, sauf les mots-clés, `datasetType`, le point de contact et
  `provenance`, toujours exigés.

Un publisher, un creator, un point de contact ou un échantillon incomplet est omis avec un avertissement,
sans exclure le jeu. Seul le point de contact d'un jeu `NON_PUBLIC` doit être complet.
`docs/mapping.md` donne le niveau de chaque champ.

Deux conséquences :

- **`push-hdh` peut envoyer des jeux exclus jusqu'ici.** Avant le premier envoi, comparer la liste donnée
  par `dh-healthdcat push-hdh --dry-run` à ce que vous voulez publier.
- **Le code de sortie d'un export peut passer de 1 à 0**, quand plus aucun jeu n'est exclu.

Quand la liste convient, monter de version l'exporteur utilisé en production.

## 6. Ce qui change dans l'export

Les codes saisis dans DataHub ne changent pas. Les jeux repoussés au HDH portent les nouvelles valeurs.

### URI des vocabulaires

`<UE>` désigne `https://hdeu-dcat.data.health.europa.eu/resource/authority`.

| Structured property | Avant | 0.6.0 |
|---|---|---|
| `healthCategory` | `http://healthdataportal.eu/resource/authority/healthcategories/…` | `<UE>/healthcategories/…` |
| `healthTheme` | `http://healthdataportal.eu/resource/authority/health-theme/…` | `<UE>/health-theme/…` |
| `publisherType` | `http://healthdataportal.eu/resource/authority/publisher-type/…` | `<UE>/publisher-type/…`, dont le dernier segment change aussi le plus souvent |
| `referenceSpecification` : `HL7-FHIR-R4` | `http://hl7.org/fhir/4.0.1` | `<UE>/standard/FHIR` |
| `referenceSpecification` : `OMOP-CDM-5.4` | `https://ohdsi.github.io/CommonDataModel/cdm54.html` | `<UE>/standard/OMOP-CDM` |
| `referenceSpecification` : `HL7v2` | `urn:hl7-org:v2xml` | `<UE>/standard/HL7` |
| `coding` : `SNOMED-CT` | `http://snomed.info/sct` | `<UE>/coding-system/SNOMED-CT` |
| `coding` : `LOINC` | `http://loinc.org` | `<UE>/coding-system/LOINC` |
| `coding` : `ICD-10` | `http://hl7.org/fhir/sid/icd-10` | `<UE>/coding-system/ICD-10` |
| `coding` : `ICD-11` | `http://id.who.int/icd/release/11/mms` | `<UE>/coding-system/ICD-11` |
| `coding` : `ATC` | `http://www.whocc.no/atc` | `<UE>/coding-system/ATC` |
| `coding` : `CCAM`, `NABM` | URI de l'ANS | `<UE>/coding-system/PROC-CODES-NAT`, plus un texte |
| `coding` : `CIP13`, `UCD` | URI de l'ANS | un texte seulement |
| `personalData` : `Identifying` | `https://w3id.org/dpv/pd#Identifying` | `https://w3id.org/dpv/dpv-pd#Identifying` |
| `personalData` : `Behavioral` | `https://w3id.org/dpv/dpv-pd#Behavioral` | `https://w3id.org/dpv/dpv-pd#Behavioural` |

Le texte des terminologies françaises, avec leur nom et l'URI de l'ANS, est dans
`healthdcatap:hasCodeValues`. Un avertissement le signale à chaque export : il n'y a rien à corriger.

### Structure

| Élément | Avant | 0.6.0 |
|---|---|---|
| Contact du publisher et du HDAB | `foaf:mbox`, `foaf:homepage` | un `cv:contactPoint`, avec `cv:email` et `cv:contactPage` ; un des deux suffit |
| Type et note du publisher | `healthdcatap:publisherType`, `healthdcatap:publisherNote` | `dct:type`, `dct:description`, facultatifs |
| `healthdcatap:trustedDataHolder` | émis | supprimé |
| DataProduct parent | `dcat:qualifiedRelation`, avec le rôle `up` | `dct:relation` |
| Titre d'une colonne | `csvw:titles` | `csvw:title` ; `adresse.ville` pour une colonne imbriquée |
| Description d'une colonne | celle de l'ingestion, si elle existe | celle de l'interface DataHub, sinon celle de l'ingestion, sinon le titre |

L'export déclare aussi le type RDF des ressources qu'il cite, et le libellé du type de jeu de données. Le
`csvw:TableGroup` prend le titre du jeu.

`publisherType` accepte 25 codes européens de plus. Les 11 codes existants restent valables.

Avec `--split-per-dataset`, les caractères réservés de l'identifiant sont encodés dans le nom du fichier :
`a?b` donne `a%3Fb.ttl`.

## 7. `dh-healthdcat validate`

La commande applique les règles du validateur officiel de la Release 8, à la place de celles du HDH. Le
profil dépend du `dct:accessRights` de chaque jeu. Elle refuse des fichiers qu'elle acceptait :

- URI hors des vocabulaires européens : c'est le cas des exports de la 0.5.0, à refaire ;
- ressources citées sans leur type RDF ;
- fichier sans `dcat:Dataset`, ou jeu sans `dct:accessRights` connu.
