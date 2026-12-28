# Spec — Contrats d'entrée et de sortie fermés

**Statut** : accepté le 2026-12-25. Les références au code datent du commit `3ee8ae5` (0.8.0).
**Date** : 2026-12-24
**Auteur** : David Ouagne
**Décision liée** : [ADR-0008](../adr/0008-contrats-entree-et-sortie-fermes.md)

## Problem Statement

La traduction est déterministe : mêmes valeurs lues, même graphe. Mais l'exporteur accepte des
entrées que personne n'a décrites, et chacune finit en correctif isolé. Constaté sur `3ee8ae5` :

1. **Une valeur est choisie à la place du steward.** Une SP `SINGLE` à plusieurs valeurs rend la
   première, sans anomalie. `accessRights` à `PUBLIC` et `NON_PUBLIC` donne l'un ou l'autre selon
   l'ordre reçu.
2. **Un écart entre le serveur et `sp_definitions.yml` passe inaperçu.** Le type et la cardinalité
   du serveur sont lus, jamais comparés.
3. **Un élément supprimé dans DataHub reste exportable.** L'aspect `status` n'est pas lu.
4. **Des valeurs fausses passent sans trace** : la date `2026-12-24n'importe quoi`, un âge minimum
   de 90 pour un maximum de 5, un début après la fin.
5. **Rien ne ferme la sortie.** Aucune règle embarquée de la Release 8 n'utilise `sh:closed` : une
   propriété qu'elles ne nomment pas passe. Dans l'export de référence
   `complet-non_public.ttl`, c'est le cas de `vcard:fn` et `csvw:primaryKey`.
6. **L'ordre des jeux est celui de la recherche DataHub**, donc l'ordre d'envoi et le jeu refusé en
   cas de fichiers homonymes aussi.
7. **Une même information a plusieurs sources.** `dcat:accessURL` vient d'une SP ou
   d'`externalUrl`, `adms:status` d'une SP ou de `deprecation`, `dct:format` d'une SP ou du nom du
   fichier. Le steward ne sait pas laquelle est lue.

## Goals

- Chaque information a une seule source dans DataHub.
- Chaque valeur lue a une issue, et une seule : émise, ignorée avec trace, ou bloquante.
- Aucun triplet ne sort s'il n'est pas décrit par le contrat de sortie.
- Un même instantané donne le même fichier, à l'octet près.
- Un problème sur un DataProduct n'affecte jamais les autres.

## Non-Goals

- Garantir ce que le HDH conserve : il est hors de notre contrôle. On constate seulement (REQ-506).
- Remplacer SHACL ou le validateur officiel, qui reste l'arbitre (ADR-0007).
- Corriger une valeur à la place du steward.
- Écrire dans DataHub.

## Règles de décision

Arrêtées les 2026-12-24 et 2026-12-25. Elles priment sur toute autre formulation de cette spec.

| # | Situation, sur le DataProduct ou un de ses assets | Effet |
|---|---|---|
| D1 | Champ exigé absent | ERROR : tout le DataProduct est exclu |
| D2 | Champ facultatif ou recommandé, valeur invalide | Valeur ignorée, WARNING, le jeu part |
| D3 | SP `SINGLE`, plusieurs valeurs différentes | Toutes ignorées, un WARNING qui les cite |
| D4 | D2 ou D3 sur un champ exigé | WARNING, puis D1 : le champ est absent |
| D5 | SP remplie, mais définie autrement sur le serveur | ERROR : tout le DataProduct est exclu, même si le champ est facultatif |
| D6 | Asset cité, mais supprimé dans DataHub | ERROR : tout le DataProduct est exclu |
| D7 | DataProduct supprimé dans DataHub | `Unreadable` |
| D8 | Triplet hors du contrat de sortie | Bug de l'exporteur : exception, jamais une anomalie adressée au steward |
| D9 | DataProduct parent supprimé dans DataHub, ou effacé définitivement (précisé le 2026-12-28) | `dct:relation` ignorée, WARNING, le jeu part |

**Source unique.** Une information n'a qu'une source : la SP ou le champ natif de DataHub, selon
celui dont le sens est le plus proche de la propriété RDF. Une SP vide, invalide ou ambiguë laisse
le champ absent : aucune autre source ne la remplace.

**Valeurs différentes (D3).** Les valeurs sont comparées sans les espaces autour et, pour un nombre
ou une date, après conversion. Une valeur valide accompagnée d'une valeur invalide reste une
ambiguïté : garder la valide serait choisir à la place du steward.

**Valeur répétée** (décision du 2026-12-27) : une SP `SINGLE` qui a plusieurs fois la même valeur la
garde, avec un WARNING qui cite les saisies. Le doute ne porte pas sur la valeur, mais la saisie
est à corriger.

Dans tous les cas, les autres DataProducts continuent, sauf D8 qui arrête la commande. Un
DataProduct exclu ou illisible donne un code de sortie 1. `--no-strict` garde son sens actuel :
`export-file` écrit aussi les jeux en ERROR ; `push-hdh` ne le propose pas.

## User Stories

1. En tant que steward, je veux savoir quelle valeur a été ignorée, sur quel asset et dans quel
   champ, afin de la corriger dans DataHub.
2. En tant que steward, je veux qu'un champ facultatif mal rempli ne retarde pas la publication.
3. En tant qu'exploitant, je veux qu'un jeu dont un asset est en erreur ne soit pas publié à moitié.
4. En tant qu'exploitant, je veux qu'un jeu bloqué n'empêche pas les autres de sortir.
5. En tant qu'adoptant, je veux être averti si mes définitions de SP diffèrent de celles du projet.
6. En tant que mainteneur, je veux rejouer un export sans DataHub, afin de reproduire un défaut.
7. En tant que mainteneur, je veux qu'une propriété RDF ajoutée sans être décrite fasse échouer la CI.

## Architecture

```mermaid
graph LR
    A[DataHub] -->|lire| B[Instantané]
    B --> C{Contrat d'entrée}
    C -->|valeurs acceptées| D[Modèle pivot]
    C -->|anomalies| R[Compte rendu]
    D -->|traduire| E[Graphe RDF]
    E --> F{Contrat de sortie}
    F --> G{SHACL Release 8}
    G --> H[Fichier ou HDH]
    G -->|violations| R
```

Le réseau reste aux deux bouts. Entre l'instantané et le graphe, tout est pur.

## Requirements

### Lot 0 — Une seule source par information (P0)

| ID | Exigence | Critère d'acceptation |
|----|----------|------------------------|
| REQ-001 | `dcat:accessURL` vient de la SP `accessUrl` seule. `datasetProperties.externalUrl` n'est plus lu | Given un asset sans `accessUrl` valide mais avec un `externalUrl` valide, Then `dcat:accessURL` est absente, donc une distribution exclut le jeu et un échantillon est omis |
| REQ-002 | `adms:status` vient de la SP `distributionStatus` seule. L'aspect `deprecation` n'est plus lu | Given un asset déprécié et marqué `COMPLETED`, Then `COMPLETED` est émis. Sans la SP, aucun statut |
| REQ-003 | `dct:format` vient de la SP `distributionFormat` seule, sans déduction depuis le nom technique | Given `Patient.csv` sans la SP, Then `dct:format` est absent, avec le WARNING d'un champ recommandé pour une distribution |
| REQ-004 | `vcard:fn` vient de la SP `contactPointName` seule, sans repli sur le titre du jeu | Given un contact avec un email et sans nom, Then `dcat:contactPoint` est émis sans `vcard:fn` |
| REQ-005 | `dcat:keyword` vient des tags seuls, hors `dcat:sample`. Les termes de glossaire ne sont plus lus | Given un jeu `NON_PUBLIC` avec des termes de glossaire et sans tag, Then `dcat:keyword` est absent et le jeu est exclu |
| REQ-006 | `ASPECTS_READ` ne contient plus les aspects devenus inutiles | `deprecation`, `glossaryTerms` et `glossaryTermInfo` n'y sont plus |

Raisons du choix :

- `externalUrl` désigne, d'après DataHub, la page de référence de l'objet, pas l'accès aux données.
  Sur le DataProduct, il reste la seule source de `dcat:landingPage`.
- Une dépréciation déconseille un asset ; `WITHDRAWN` dit qu'il est retiré.
- DCAT définit `dcat:keyword` comme « a keyword or tag » ; un terme de glossaire est un concept défini.

Ne sont pas des doubles sources, et restent inchangés : le titre et les descriptions saisis dans
l'interface DataHub, qui priment sur ceux de l'ingestion ; le nom technique d'un asset sans titre ;
le titre d'une colonne sans description ; la clé primaire saisie dans DataHub, quand la source n'en
déclare pas (ajouté le 2026-12-28, #343).

### Lot 1 — Contrat d'entrée : valeurs (P0)

| ID | Exigence | Critère d'acceptation |
|----|----------|------------------------|
| REQ-101 | Une SP `SINGLE` à plusieurs valeurs différentes est ignorée et tracée (D3) | Given `downloadUrl` à deux URL, When le jeu est lu, Then `dcat:downloadURL` est absente, un seul WARNING cite les deux URL et l'asset, et le jeu est exporté |
| REQ-102 | Le résultat ne dépend pas de l'ordre des valeurs | Given `accessRights` à `PUBLIC`, `NON_PUBLIC` puis l'inverse, When le jeu est lu, Then les anomalies sont identiques et le jeu est exclu dans les deux cas (D4) |
| REQ-103 | Une valeur répétée n'est pas une ambiguïté | Given `accessRights` à `PUBLIC`, `PUBLIC` (l'une suivie d'une espace), ou `numberOfRecords` à `"5"` et `5.0`, Then la valeur est gardée, avec un WARNING « valeur répétée » |
| REQ-106 | Une valeur valide et une valeur invalide forment une ambiguïté | Given `downloadUrl` à une URL valide et à `voir le wiki`, Then les deux sont ignorées, avec un seul WARNING |
| REQ-104 | Une date est contrôlée en entier. Un horodatage ISO 8601 complet est accepté : son jour, tel que saisi, est gardé | Given `2026-12-24?`, Then ignorée avec WARNING. Given `2026-12-24T23:30:00-05:00`, Then `2026-12-24` |
| REQ-105 | Des bornes inversées sont ignorées toutes les deux, avec un WARNING : `minTypicalAge`/`maxTypicalAge`, `temporalCoverageStart`/`End`, `retentionPeriodStart`/`End` | Given un minimum de 90 et un maximum de 5, Then aucune des deux n'est émise. Given deux bornes égales, Then les deux sont émises |

### Lot 2 — Contrat d'entrée : serveur et suppressions (P0)

| ID | Exigence | Critère d'acceptation |
|----|----------|------------------------|
| REQ-201 | Le type et la cardinalité de chaque SP remplie sont comparés à `sp_definitions.yml` (D5). `string` et `rich_text` sont équivalents | Given `downloadUrl` définie `MULTIPLE` sur le serveur, When un asset la remplit, Then son DataProduct est exclu, avec « cardinalité MULTIPLE au lieu de SINGLE », et un jeu qui ne la remplit pas est exporté |
| REQ-202 | Un écart est signalé une fois par entité et par SP | Given une SP lue deux fois (texte puis URI), Then une seule anomalie |
| REQ-203 | Une SP que le serveur ne définit pas garde le comportement actuel | Given une SP assignée mais absente du référentiel, Then le WARNING existant, sans blocage |
| REQ-204 | L'aspect `status` est demandé pour les DataProducts et les Datasets | `ASPECTS_READ` le contient pour ces deux types |
| REQ-205 | Un asset supprimé mais encore cité exclut le DataProduct (D6). Le message demande de le retirer ou de le restaurer | Given un asset à `status.removed = true`, Then ERROR sur cet asset. Given `removed = false`, Then il est exporté |
| REQ-206 | Un asset que l'export ne lit pas n'est jamais en cause | Given un DataProduct à output ports et un asset supprimé hors de ces ports, non marqué `dcat:sample`, Then aucune anomalie |
| REQ-207 | Un DataProduct supprimé est `Unreadable` (D7), même demandé par `--urn` | Given `--urn` d'un DataProduct supprimé, Then `IGNORÉ`, code de sortie 1 |
| REQ-208 | Un parent supprimé n'est pas cité (D9) | Given un `parentDataProduct` à `status.removed = true`, Then `dct:relation` est absente, avec un WARNING, et le jeu est exporté. De même pour un parent introuvable |

### Lot 3 — Contrat de sortie (P0)

| ID | Exigence | Critère d'acceptation |
|----|----------|------------------------|
| REQ-301 | `mapping/output_contract.yml` décrit, par classe RDF, chaque propriété permise : maximum, nature (IRI, nœud, littéral), type ou langue. L'annexe A en est le contenu initial | Le fichier est chargé et validé au démarrage ; une propriété mal décrite fait échouer les tests |
| REQ-302 | Chaque graphe est comparé au contrat avant SHACL (D8) | Given un graphe avec `dct:foo` sur un `dcat:Dataset`, Then l'exception nomme la classe, la propriété et le DataProduct |
| REQ-303 | Le contrat ne contrôle pas les minimums : c'est le rôle de SHACL | Given un graphe incomplet mais sans propriété étrangère, Then le contrat passe |
| REQ-304 | Un nœud à plusieurs classes a droit à l'union de leurs propriétés. Un nœud sans classe déclarée ne peut porter aucune propriété | Tests unitaires des deux cas |
| REQ-305 | Une propriété ou une classe qu'aucune règle embarquée de la Release 8 ne nomme porte un champ `justification` | Un test compare le contrat aux règles embarquées et échoue si la justification manque, ou si elle est devenue inutile |
| REQ-306 | Le contrat n'a pas d'entrée morte | Un test échoue si une propriété du contrat n'est émise par aucun des exports de référence |

### Lot 4 — Instantané et rejeu (P1)

| ID | Exigence | Critère d'acceptation |
|----|----------|------------------------|
| REQ-401 | Les URN trouvées par la recherche sont triées. L'ordre de `--urn` est conservé | Given deux recherches qui rendent les mêmes URN dans un ordre différent, Then les fichiers et l'ordre d'envoi sont identiques |
| REQ-402 | `export-file --save-snapshot <fichier>` écrit en JSON trié tout ce qui a été lu : URN choisies, aspects, taille du dernier `datasetProfile` (le reste contient des valeurs réelles, #306), définitions de SP, version du serveur. L'URI de base n'en fait pas partie | Le fichier contient un numéro de format, et aucun secret de connexion |
| REQ-403 | `export-file --from-snapshot <fichier>` rejoue l'export sans réseau | Given un instantané, When il est rejoué deux fois, Then les fichiers sont identiques à l'octet près, et identiques à l'export d'origine si l'URI de base est la même |
| REQ-404 | Un instantané d'un format inconnu est refusé | Code de sortie 2, avec le format attendu |
| REQ-405 | `--from-snapshot` refuse `--urn`, `--domain`, `--tag` et `--exclude-tag` : l'instantané contient déjà la sélection. L'URI de base reste à fournir | Given `--from-snapshot` et `--urn`, Then code de sortie 2, sans fichier écrit |

L'instantané peut contenir des noms et des emails de contact. La documentation doit le dire.

### Lot 5 — État de poussée et contrôle après envoi (P2)

| ID | Exigence | Critère d'acceptation |
|----|----------|------------------------|
| REQ-501 | L'état de poussée se garde en local ou sur S3. L'emplacement est un chemin ou une URL `s3://bucket/prefixe`, donné en option (`--state-file`) ou dans le profil (`state_file`). Le local reste le défaut | Given un état sur S3, When `push-hdh` est relancé depuis un autre conteneur, Then les jeux sont mis à jour, aucun n'est créé en double |
| REQ-502 | L'adresse d'un S3 hors AWS se règle dans le profil (`s3_endpoint_url`). Les identifiants viennent uniquement des variables d'environnement AWS | Given un identifiant S3 dans le fichier de configuration, Then le fichier est refusé, comme pour `api_key` |
| REQ-503 | La bibliothèque S3 est une dépendance optionnelle, `dh-healthdcat[s3]` | Given une URL `s3://` sans cette dépendance, Then un message dit quoi installer, avant tout envoi |
| REQ-504 | Les garanties actuelles valent aussi sur S3 : état illisible refusé avant tout envoi, id enregistré après chaque jeu, arrêt si un id ne peut pas l'être | Given un accès refusé à l'état, Then aucun jeu n'est envoyé : ce n'est pas un état vide |
| REQ-505 | `push-hdh` garde à côté de l'état le Turtle de chaque jeu envoyé, par instance et par jeu | L'ancien Turtle est supprimé avant l'envoi ; s'il ne peut pas l'être, ce jeu n'est pas envoyé et les autres continuent. Un Turtle impossible à écrire après l'envoi donne un WARNING, et l'envoi continue. `--dry-run` ne touche à rien |
| REQ-506 | Une commande `verify-hdh` relit chaque jeu connu de l'état (`GET /turtle/{id}`) et le compare au Turtle envoyé, sans lire DataHub | Elle n'écrit rien, ni au HDH ni dans l'état. Un jeu sans Turtle conservé est signalé « non vérifiable » par un WARNING, sans changer le code de sortie |
| REQ-507 | Les pertes et transformations connues sont dans un fichier de données, tiré de `docs/research/hdh-healthdcat-ap-gaps.md` | Une perte de cette liste est affichée en information ; toute autre donne un code de sortie 1 |

La comparaison ignore les URI des nœuds internes, que le HDH régénère. Elle porte sur le Turtle envoyé
et non sur un nouvel export : une modification faite depuis dans DataHub passerait pour une perte.

Les Turtle conservés peuvent contenir des noms et des emails de contact. La documentation doit le dire.
Un seul `push-hdh` à la fois par instance : les écritures simultanées restent hors périmètre.

### Transverse — Bilan de conservation (P0, livré après le lot 2)

| ID | Exigence | Critère d'acceptation |
|----|----------|------------------------|
| REQ-601 | Toute SP `healthdcatap.*` remplie, sur une entité exportée, est émise, ou citée par une anomalie | Test sur entrées générées : aucune SP sans issue |
| REQ-602 | Toute entrée lue dans DataHub donne un outcome typé, jamais une exception | Test sur entrées générées : `Prepared`, `Unreadable` ou `Rejected` |
| REQ-603 | `publisherType` et `publisherNote` ne se perdent plus en silence | Given l'une d'elles remplie, sans nom, site ni email de publisher, Then un WARNING la cite |

## Testing Decisions

- **Seam** : `prepare()` pour les outcomes, `read_data_product()` pour les anomalies de lecture.
- **Prior art** : `tests/unit/test_entered_values.py`, `test_sp_reader.py` et `test_pipeline.py`.
  Le double `tests/fixtures/fake_datahub.py` doit savoir supprimer et restaurer une entité.
- **Entrées générées** : Hypothesis, en dépendance de développement. Les SP, leurs types et leurs
  cardinalités viennent de `sp_definitions.yml`, pour couvrir une SP ajoutée sans écrire de test.
- **Propriétés vérifiées** : rien ne se perd, pas de plantage, même entrée même sortie, l'ordre des
  valeurs ne compte pas.
- **Isolation** : un test à deux DataProducts, dont un exclu à cause d'un asset, vérifie que l'autre
  est `Prepared`.
- **Non-régression** : les exports de `tests/integration/expected/` et
  `tests/integration/conformance/exports/` ne changent pas, tous lots confondus. Le catalogue
  de test déclare la SP `distributionFormat` de son échantillon, déduite du nom jusqu'ici.

## Découpage en tickets

| Ticket | Exigences | Dépend de |
|---|---|---|
| T1 — Une seule source par information | REQ-001 à 006 | — |
| T2 — SP `SINGLE` à plusieurs valeurs | REQ-101 à 103, 106 | T1 |
| T3 — Dates et bornes | REQ-104, 105 | — |
| T4 — Définitions du serveur | REQ-201 à 203 | — |
| T5 — Éléments supprimés | REQ-204 à 208 | — |
| T6 — Tests sur entrées générées | REQ-601 à 603 | T1 à T5 |
| T7 — Contrat de sortie | REQ-301 à 304 | — |
| T8 — Contrat justifié et sans entrée morte | REQ-305, 306 | T7 |
| T9 — Tri des URN | REQ-401 | — |
| T10 — Instantané et rejeu | REQ-402 à 405 | T1, T5 |
| T11 — État de poussée en local ou sur S3 | REQ-501 à 504 | — |
| T12 — Conserver le Turtle envoyé | REQ-505 | T11 |
| T13 — Contrôle après envoi au HDH | REQ-506, 507 | T12 |

T10 attend T1 et T5, qui changent la liste des aspects lus, donc le contenu de l'instantané.

T1, T2, T4 et T5 changent le résultat d'exports existants : chacun a sa ligne dans les notes de version.

## Impacts pour les adoptants

- Des jeux exportés aujourd'hui seront exclus : distribution qui n'a qu'`externalUrl`, jeu
  `NON_PUBLIC` qui n'a que des termes de glossaire, asset supprimé, SP exigée ambiguë, définition du
  serveur différente. Une définition fausse sur `accessRights`, que tous remplissent, les exclut tous.
- Un asset sans SP `distributionFormat` n'a plus de `dct:format`, et une dépréciation ne change plus
  `adms:status`.
- Un jeu déjà envoyé au HDH puis exclu y garde sa dernière version jusqu'à sa correction.

## Documentation à mettre à jour

- `docs/mapping.md` : sources uniques, règles D1 à D7 et D9. `README.md` : nouvelles options et commande.
- `GLOSSARY.md`, deux entrées :
  - **Contrat d'entrée** : ce que l'exporteur accepte de lire dans DataHub, et l'issue de chaque
    valeur. _Avoid_ : validation d'entrée, schéma.
  - **Contrat de sortie** : la liste des classes et propriétés RDF que l'exporteur peut émettre. Un
    écart est un bug. _Avoid_ : shape, profil, validation embarquée.

## Out of Scope

- La reprise d'une création au HDH dont l'issue est incertaine : ticket séparé.
- Rendre bloquants les avertissements actuels.
- De nouvelles propriétés RDF.

## Annexe A — Contenu initial du contrat de sortie

Relevé dans `mapping/` au commit `3ee8ae5`, puis comparé aux sept exports de référence : toutes leurs
classes et propriétés y figurent. « n » : sans maximum. « nœud » : ressource décrite dans
le même graphe. Les propriétés marquées † demandent une justification (REQ-305) ; la liste est
confirmée par le test depuis #304, qui y a ajouté `foaf:mbox` et `rdfs:comment`,
retiré depuis (#345).

**`dcat:Dataset`** (aussi typé `dcat:Resource` †)

| Propriété | Max | Valeur |
|---|---|---|
| `dct:identifier` | 1 | littéral `xsd:anyURI` |
| `dct:title`, `dct:description`, `healthdcatap:populationCoverage` | 1 | littéral `@fr` |
| `dct:alternative` | 1 | littéral |
| `dcat:keyword`, `healthdcatap:hasCodeValues` | n | littéral |
| `dcat:theme`, `dcatap:applicableLegislation`, `dct:language`, `dct:spatial`, `dct:conformsTo`, `dct:isReferencedBy`, `foaf:page` | n | IRI |
| `healthdcatap:healthCategory`, `healthdcatap:healthTheme`, `healthdcatap:hasCodingSystem`, `dpv:hasLegalBasis`, `dpv:hasPersonalData` | n | IRI |
| `dct:type`, `dct:accessRights`, `dct:accrualPeriodicity`, `dct:license`, `dcat:landingPage`, `dct:relation` | 1 | IRI |
| `dct:issued` | 1 | littéral `xsd:date` |
| `dct:modified` | 1 | littéral `xsd:dateTime` |
| `healthdcatap:numberOfRecords`, `numberOfUniqueIndividuals`, `minTypicalAge`, `maxTypicalAge` | 1 | littéral `xsd:nonNegativeInteger` |
| `healthdcatap:hasStructuredData` | 1 | littéral `xsd:boolean` |
| `dct:publisher`, `dct:creator`, `healthdcatap:hdab` | 1 | nœud `foaf:Agent` |
| `dcat:contactPoint` | 1 | nœud `vcard:Kind` |
| `dct:provenance` | 1 | nœud `dct:ProvenanceStatement` |
| `dpv:hasPurpose` | 1 | nœud `dpv:Purpose` |
| `dct:temporal`, `healthdcatap:retentionPeriod` | 1 | nœud `dct:PeriodOfTime` |
| `dcat:distribution`, `adms:sample` | n | nœud `dcat:Distribution` |
| `healthdcatap:hasVariables` | 1 | nœud `csvw:TableGroup` |

**`dcat:Distribution`**

| Propriété | Max | Valeur |
|---|---|---|
| `dct:title` | 1 | littéral |
| `dct:description` | 1 | littéral `@fr` |
| `dcat:accessURL`, `dcat:downloadURL`, `dcat:mediaType`, `adms:status`, `dct:format`, `dct:license` | 1 | IRI |
| `dcatap:applicableLegislation` | n | IRI |
| `dct:issued`, `dct:modified` | 1 | littéral `xsd:dateTime` |
| `dcat:byteSize` | 1 | littéral `xsd:nonNegativeInteger` |
| `dct:rights` | 1 | nœud `dct:RightsStatement` |

**Autres nœuds**

| Classe | Propriétés (toutes à 1 au plus, sauf « n ») |
|---|---|
| `foaf:Agent` | `foaf:name` littéral ; `cv:contactPoint` nœud ; `dct:type`, `foaf:homepage`, `foaf:mbox` † IRI ; `dct:description` littéral `@fr` |
| `cv:ContactPoint` | `cv:email` littéral ; `cv:contactPage` IRI |
| `vcard:Kind` | `vcard:fn` † littéral ; `vcard:hasEmail`, `vcard:hasURL` IRI |
| `dct:PeriodOfTime` | `dcat:startDate`, `dcat:endDate` littéral `xsd:date` |
| `dct:ProvenanceStatement`, `dct:RightsStatement` | `rdfs:label` littéral `@fr` |
| `dpv:Purpose` | `dct:description` littéral `@fr` |
| `skos:Concept` | `skos:prefLabel` littéral `@fr` |
| `csvw:TableGroup` | `dct:title` littéral `@fr` ; `csvw:table` (n) nœud |
| `csvw:Table` | `dct:title` littéral ; `csvw:url` IRI ; `csvw:column` (n) nœud ; `csvw:tableSchema` † nœud `csvw:Schema` (#343) |
| `csvw:Schema` † | `csvw:column` (n) nœud ; `csvw:primaryKey` † (n) littéral (#343) |
| `csvw:Column` | `csvw:name`, `csvw:title`, `csvw:datatype` littéral ; `dct:description` littéral, `@fr` ou sans langue |

**Classes citées, sans propriété** (`mapping/cited.py`) : `ont:LegalResource`, `dct:Frequency`,
`dct:Standard`, `dct:LinguisticSystem`, `dct:LicenseDocument`, `dct:Location`,
`dct:MediaTypeOrExtent`, `dct:MediaType`, `foaf:Document`, `dpv:LegalBasis`, `dpv:PersonalData`.

## Annexe B — Champs natifs lus

Hors SP, le contrat d'entrée couvre ces champs. Une valeur invalide y suit D2 et D4.

| Entité | Champs |
|---|---|
| DataProduct | `dataProductProperties` : `name`, `description`, `externalUrl`, `assets[]` (`destinationUrn`, `outputPort`), `parentDataProduct` ; `globalTags` ; `institutionalMemory.elements[].url` ; `status.removed` (nouveau, lu aussi sur le parent) |
| Dataset | `datasetProperties` : `name`, `description`, `created.time`, `lastModified.time` ; `editableDatasetProperties` : `name`, `description` ; `schemaMetadata.primaryKeys`, `editablePrimaryKeys.primaryKeys` (#343) ; `schemaMetadata.fields[]` : `fieldPath`, `description`, `nativeDataType`, `isPartOfKey` ; `editableSchemaMetadata.editableSchemaFieldInfo[]` : `fieldPath`, `description` ; `globalTags` ; `dataProducts` ; `datasetProfile.sizeInBytes` ; `status.removed` (nouveau) |
