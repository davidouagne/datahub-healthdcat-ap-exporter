# Écarts connus entre le HDH et HealthDCAT-AP/DPV

## Politique

Depuis l'ADR-0007 (2026-12-22), la **documentation officielle** (HealthDCAT-AP de la release
cible, puis les vocabulaires qu'elle désigne, dont le DPV) fait foi. Les fichiers
`mapping/vocab/*.yml` marqués comme **vendus** (voir `mapping/vocab/README.md`) viennent des
dictionnaires du Catalogue HDH, mais se corrigent ici quand la documentation officielle les
contredit. Avant cette date, le projet s'interdisait toute correction locale.

Ce fichier consigne les écarts constatés et leurs corrections, avec leur source et leur
date. Il sert à les signaler au HDH et à ne pas perdre une correction lors d'une
resynchronisation. Le détail reste dans les tickets liés.

## Liste des écarts

| Fichier | Entrée | Écart | Vérifié contre | Statut |
|---|---|---|---|---|
| `PersonalData.yml` | `Identifying` | Seule entrée, avec `Death`, sous `https://w3id.org/dpv/pd#…`, le namespace actuel du DPV. La Release 8 impose `https://w3id.org/dpv/dpv-pd#…`, que les 71 autres entrées utilisent déjà. | HealthDCAT-AP Release 8, `controlled-vocabularies/mdr-vocabularies.shape.ttl` (`:PersonalDataRestriction`) publié avec le validateur officiel — 2026-12-22 | Corrigé ici (#227) |
| `PersonalData.yml` | `Behavioral` | Le DPV écrit `Behavioural`. | DPV PD v2.3, https://w3id.org/dpv/pd — 2026-12-22 | URI corrigée ici ; le code DataHub reste `Behavioral` (#227) |
| `PersonalData.yml` | `Death`, `Other` | Ne correspondent à aucun terme du DPV : l'URI ne désigne aucun concept. Le validateur officiel ne le détecte pas, car il ne contrôle que le préfixe. | DPV PD v2.3 — 2026-12-22 (`Death` déjà constaté le 2026-09-18, #86) | Retirés ici (#227) |
| `PersonalData.yml` | Libellés `fr` de 13 codes, libellé `en` de `Identifying` | Le libellé du HDH ne correspond pas à la définition du DPV. Sens faux : `Domicile` (« Adresse de décès »), `Identifying` (« Initiales »), `AccountIdentifier` (« URL (site personnel…) » pour un compte financier), `PersonalDocuments` (« carte d'identité, permis » pour un journal intime), `VehicalLicenseNumber` (« permis de conduire »). Trop étroit ou ambigu : `BirthPlace` (« Adresse de naissance »), `PhysicalAddress` (« Adresse de résidence »), `OfficialID` (« NIR / Numéro de sécurité sociale »), `MedicalHealth` (« Antécédents médicaux »), `Sexual` (« Orientation sexuelle »), `Gender` (« Sexe »), `MaritalStatus` (« État civil »), `CriminalConviction` (« Condamnation criminelle »). | DPV PD v2.3, `2.3/pd/pd.ttl` du dépôt `w3c/dpv` — 2026-12-22 | Corrigé ici (#239). `VehicalLicenseNumber` est le moins sûr : la définition est brève, le choix s'appuie sur son rattachement à `VehicleLicense`, sous `Vehicle` |
| `HealthCategories.yml` / `HealthTheme.yml` | Namespace des URIs | Les sources HDH portaient un hôte de développement en dur (`13.81.34.152:1101`), au lieu du vocabulaire européen, qui n'était pas publié à l'époque. Les 17 catégories et les 20 thèmes ont les mêmes codes que les listes officielles : seule l'adresse change. | HealthDCAT-AP Release 8, `catalogue/healthcategories.rdf` et `catalogue/health-theme.rdf` publiés avec le validateur officiel — 2026-12-22 | Corrigé ici : `https://hdeu-dcat.data.health.europa.eu/resource/authority/{healthcategories,health-theme}/…` (#219), après un premier repointage vers `http://healthdataportal.eu/…` (#6) |
| `DatasetType.yml` | Libellés `fr` et `en` | Plusieurs libellés du HDH diffèrent des libellés officiels, parfois avec un autre sens : `APROF` (« Données professionnelles » au lieu de « Profil d’application »), `ATTO_LEX`, `ATTO_PUB`. L'exporteur les émet en `skos:prefLabel` depuis #231. `PERSONAL_DATA` et `Other` sont absents de la liste officielle consultée (version 20240925-0) : leurs libellés sont gardés. | Table « Dataset type » de l'Office des publications, `catalogue/dataset-types.rdf` publié avec le validateur officiel — 2026-12-22 | Corrigé ici (#231) |
| `FileType.yml` | `Other` | `…/file-type/OTHER` n'est pas dans la liste européenne : le validateur officiel y voit une violation. Les 213 autres codes y sont. | Table « File type » de l'Office des publications, publiée avec le validateur officiel de la Release 8 — 2026-12-22 | Retiré ici (#251) |
| `hdap-validator-sensitivity-shape.ttl` | `healthdcatap:hasCodeValues` | La shape du HDH exige un nœud avec `dct:identifier` et `skos:inScheme`. La Release 8 exige un littéral : un export conforme serait exclu par notre validation embarquée. | HealthDCAT-AP Release 8, `shapes/{public,restricted,non-public}-shapes.ttl` publiés avec le validateur officiel — 2026-12-22 | Adapté dans #220, puis shape retirée (#221) |
| `hdap-validator-sensitivity-shape.ttl` | Publisher et HDAB | La shape du HDH exige `foaf:homepage` et `foaf:mbox`, plus `publisherType`, `publisherNote` et `trustedDataHolder` pour le publisher. La Release 8 exige un `cv:contactPoint` ; le type et la note deviennent `dct:type` et `dct:description`, facultatifs, et `trustedDataHolder` est retiré. | HealthDCAT-AP Release 8, `shapes/{public,restricted,non-public}-shapes.ttl` publiés avec le validateur officiel — 2026-12-22 | Adapté dans #222, puis shape retirée (#221) |
| `hdap-validator-sensitivity-shape.ttl` | Colonnes de `csvw:Table` | La shape du HDH exige `csvw:titles`, le terme du W3C. La Release 8 exige `csvw:title`. | HealthDCAT-AP Release 8, `shapes/{public,restricted,non-public}-shapes.ttl` publiés avec le validateur officiel — 2026-12-22 | Adapté dans #222, puis shape retirée (#221) |
| `PublisherType.yml` | URI et liste des codes | Le HDH a 11 codes sous `http://healthdataportal.eu/…`. Le vocabulaire européen en a 36, avec d'autres identifiants. | HealthDCAT-AP Release 8, `catalogue/publisher-type.rdf` publié avec le validateur officiel — 2026-12-22 | Corrigé ici (#222) : codes du HDH gardés avec une URI européenne, codes manquants ajoutés. `International Health Organization` n'a pas d'équivalent exact : `public-health-org` est le plus proche |
| `ApplicableRegulations.yml` | Liste des textes | Le HDH ne connaît que le règlement 2023/138 (données de forte valeur). La Release 8 cite le règlement EHDS (2025/327), son exemple officiel celui sur la gouvernance des données (2022/868), et elle demande une URI, sans liste fermée. | HealthDCAT-AP Release 8, « applicable legislation » et `examples/example-healthdcat-dataset.ttl` ; export avec les trois règlements et une loi française accepté par le validateur officiel dans les trois profils — 2026-12-23 | Complété ici (#293) : les deux règlements, et toute URI absolue |

`HealthHistory` (retiré par erreur du côté du registre `datahub-data-gov-registry`,
MR `!9`, alors que c'est un terme DPV-PD valide et actif) n'est **pas** un
écart HDH vs HealthDCAT-AP — c'est un écart entre le registre AP-HP et le
vocabulaire réel de l'exporteur, déjà signalé et clos sur
`datahub-data-gov-registry#25` (voir #85).

## Pertes à l'ingestion HDH

Le Catalogue HDH ne conserve pas le Turtle poussé (`POST /ingest/datasets`) : il le
charge dans un graphe temporaire, le relit dans son modèle (`FullDatasetSerializer`) puis
réécrit son propre RDF (`app/turtle/services.py`, `_full_dataset_from_turtle_string`).
Toute propriété sans champ dans ce modèle disparaît, sans erreur. Ces propriétés restent
valides en HealthDCAT-AP : l'exporteur continue de les émettre (export Turtle, ouverture
européenne #132) : la spec fait foi, pas ce que le Catalogue conserve.

| Propriété émise | Sort côté HDH | Source HDH | Émise par |
|---|---|---|---|
| `dcat:landingPage` | Perdue : lue par le parseur, mais le modèle n'a pas de champ | `app/form/services/rdf_graph_parser.py` (`_parse_dataset_from_graph`) | #145 |
| `foaf:page` | Perdue : idem | idem | #145 |
| `dct:relation` (direct) | Perdue : non lue. Le lien vers le DataProduct parent n'apparaît donc plus dans le Catalogue HDH | idem | #222 (ADR-0006) |
| `dct:isPartOf`, `dct:hasPart`, `dcat:inSeries` | Perdues : non lues | idem | non émises (ADR-0006) |
| `dcat:qualifiedRelation` | Conservée, mais la cible `dct:relation` est réémise comme `dcat:DataService` (`dct:title` et `dcat:endpointURL` = l'IRI cible) ; un rôle hors vocabulaire `RoleQualifiedRelation` (relations IANA) est libellé « NA » | `app/form/serializers/dataset.py` (`to_turtle`) | non émise depuis #222 (ADR-0006) |
| `cv:contactPoint` du publisher et du HDAB, `dct:type` et `dct:description` du publisher | Perdus : le parseur lit encore `foaf:homepage`, `foaf:mbox`, `healthdcatap:publisherType`, `healthdcatap:publisherNote` et `healthdcatap:trustedDataHolder` | `app/form/services/rdf_graph_parser.py` (`_parse_dataset_from_graph`) | #222 |
| `healthdcatap:hasVariables` (`csvw:TableGroup`) et ses tables | Perdues : non lues. Le parseur cherche les tables d'un échantillon par la propriété `csvw:Table`, et le titre des colonnes en `csvw:titles` | `app/form/services/rdf_graph_parser.py` (`_parse_tables_from_graph`) | #222 |
| `healthdcatap:hasStructuredData` | Perdue : non lue | `app/form/services/rdf_graph_parser.py` | dérivée |
| `dpv:hasPersonalData` | Perdue : le parseur lit `dpvpd:personalData` | `app/form/services/rdf_graph_parser.py` (`_parse_dataset_from_graph`) | `healthdcatap.personalData` |
| `dpv:hasLegalBasis` (URI du DPV) | Perdue : le parseur attend un nœud avec `dct:source` ou `dct:description` | idem | `healthdcatap.legalBasis` |
| `dct:conformsTo` | Perdue : lue, mais le modèle n'a pas de champ | idem | #228 |
| `dct:license` du jeu, des distributions et des échantillons | Perdue : non lue | `app/form/services/rdf_graph_parser.py` | #261 |
| `dct:rights` (nœud `dct:RightsStatement`) | Perdue : le modèle attend une URL HTTP, pas un nœud local | `app/form/serializers/distribution.py` | licence |
| `dcat:mediaType`, `dct:issued`, `dct:modified` des distributions et des échantillons | Perdues : non lues (constaté le 2026-12-28) | `app/form/services/rdf_graph_parser.py` (`_parse_distributions_from_graph`) | mapping des distributions |
| `dcat:downloadURL` d'une distribution | Perdue : lue seulement pour un échantillon | `app/form/services/rdf_graph_parser.py` (`_parse_distributions_from_graph`) | `healthdcatap.downloadUrl` |
| `dcat:accessService` d'une distribution | Conservée en partie : seuls `dct:title`, `dcat:endpointURL`, une `dcatap:applicableLegislation` et `dct:publisher` sont gardés. S'il y en a plusieurs, un seul est lu, sans ordre garanti. Sans `dct:title`, il disparaît à la réécriture | `app/form/services/rdf_graph_parser.py` (`_parse_distributions_from_graph`), `app/form/serializers/distribution.py` | non émise (#194) |
| `dcat:DataService` autonome (avec `dcat:servesDataset`) | Perdu : le parseur ne suit que le dataset, ses distributions et ses échantillons | `app/form/services/rdf_graph_parser.py` | non émis (#194) |

D'autres valeurs sont gardées, mais modifiées :

| Propriété émise | Valeur relue |
|---|---|
| `dct:identifier` | Remplacé par `<URL du site du Catalogue>/datasets/<id HDH>` : l'URI de base de l'adoptant disparaît (`app/form/services/form_services.py`) |
| `healthdcatap:healthCategory`, `healthdcatap:healthTheme`, `dcat:theme`, `dct:type` | URI gardée, mais `skos:prefLabel "NA"@en` ajouté, car elle est absente des vocabulaires du HDH ou n'y est pas retrouvée |
| `dct:title` des distributions et échantillons, `dcat:keyword`, `dct:alternative` | `@en` ajouté : une valeur sans langue est lue comme de l'anglais (`get_multilingual_values`) |
| `dct:issued` | `xsd:date` réécrit en `xsd:dateTime` |
| `dct:modified` | Remplacé par la date de l'envoi, et ajouté s'il manque |
| `healthdcatap:populationCoverage` | Langue `@fr` retirée |
| `dct:temporal`, `healthdcatap:retentionPeriod` | Si le jeu n'en a pas : période vide ajoutée |
| Toute URL | Réécrite sous sa forme normale : `/` final du site, port par défaut retiré, accents et `'` encodés |
| `dcat:byteSize` à 0 | Perdue : le HDH n'écrit que les tailles non nulles |
| Contact du créateur | Un `cv:contactPoint` est ajouté, copie de `foaf:mbox` et `foaf:homepage` |
| Distributions et échantillons | `dct:isPartOf` ajouté, vers le jeu |
| Tout texte avec `"` | `"` remplacé par `'` |
| Tout texte avec `\` | **Corrompu** : la barre n'est pas échappée. `C:\new` devient `C:`, un saut de ligne, `ew`. Devant une espace, elle donne une erreur 500. `verify-hdh` le signale comme un écart |

Les neuf dernières lignes ont été constatées le 2026-12-28 (#309), sur le même commit. Le HDH ajoute aussi des classes et
des libellés de vocabulaire, que seule la liste détaille.

L'API répond 200 dans tous ces cas : `push-hdh` annonce un succès et ne peut pas signaler ces pertes.
`verify-hdh` les relit et les compare à une liste, `src/dh_healthdcat/emit/hdh_known_changes.yml`, à tenir à
jour avec ces tableaux (#309).

Une valeur fait refuser le jeu entier, avec une erreur 500 :

| Propriété émise | Refus | Source HDH | Émise par |
|---|---|---|---|
| `healthdcatap:hasCodeValues`, en texte | Le modèle attend une URL (`HttpUrl`), alors que la Release 8 attend un littéral. Constaté avec `CCAM` ; `NABM`, `CIP13` et `UCD` sont émis de la même façon. Un graphe `…_tmp` reste dans Fuseki à chaque essai | `app/form/serializers/common.py` (`ClassificationsSerializer`) | `healthdcatap.coding`, terminologies nationales |

Constaté le 2026-12-28 par un push réel sur un Catalogue local, commit `fc5149f` (2026-06-19). Décision (#354) :
le signaler au HDH et garder l'export, qui est conforme.

**Push réel du 2026-12-23** : deux jeux `NON_PUBLIC` synthétiques, conformes à la Release 8, créés puis
mis à jour sur un Catalogue local, même commit, et relus par `GET /turtle/{id}`. Les pertes du publisher
et du HDAB, celles des lignes `hasVariables` à `dcat:downloadURL`, et la seconde
table y ont été constatées. La mise à jour garde les identifiants et le contenu, sans doublon. Les
autres lignes viennent de la seule lecture du code. La préproduction de la PDS, qui valide en Release 8,
peut se comporter autrement.

Vérifié sur le clone `healthdatahub/catalogue-de-metadonnees` au commit `fc5149f`
(2026-06-19), le 2026-10-29. Les deux lignes #194 ont été vérifiées sur le même commit les
2026-12-21 et 2026-12-22, par lecture du code, sans push réel.

## Historique

- 2026-09-18 (#85) : audit initial de `PersonalData.yml` contre DPV v2.3,
  suite à `datahub-data-gov-registry#25`.
- 2026-09-18 (#86) : décision initiale de retirer `Death` localement (PR #89),
  **revenue en arrière** — la politique retenue est de rester conforme au
  contenu du HDH tel qu'il est vendu, et de consolider les écarts ici plutôt
  que de les corriger fichier par fichier.
- 2026-10-29 (#146, #147) : pertes à l'ingestion HDH, constatées en préparant
  ADR-0006.
- 2026-12-22 (#194) : sort des `dcat:DataService` à l'ingestion HDH.
- 2026-12-22 (#218, ADR-0007) : la documentation officielle devient la référence ; la
  correction locale d'un fichier vendu est désormais permise.
- 2026-12-22 (#222) : structure Release 8 ; pertes du publisher, du HDAB et du lien vers le
  parent relues dans le code du HDH, même commit, sans push réel.
- 2026-12-22 (#227) : les 73 URI de `PersonalData.yml` comparées une à une au DPV PD v2.3 (pas les libellés,
  comparés dans #239).
  L'audit de #85 donnait `pd#` comme cible ; la Release 8 impose `dpv-pd#`.
- 2026-12-22 (#239) : les 71 libellés français et anglais de `PersonalData.yml` comparés aux
  définitions du DPV PD v2.3. Les 58 autres libellés français et les 70 autres
  libellés anglais conviennent.
- 2026-12-22 (#221) : la sensitivity shape du HDH est retirée du dépôt ; la validation embarquée
  applique les règles officielles de la Release 8.
- 2026-12-22 (#251) : les 214 URI de `FileType.yml` comparées à la liste européenne ; seule `Other` en est absente.
- 2026-12-23 (#293) : `ApplicableRegulations.yml` complété, et ouvert à toute URI absolue.
- 2026-12-23 : pertes et modifications constatées par un push réel sur un Catalogue HDH local.

- 2026-12-28 (#309) : changements relus sur six jeux envoyés à un Catalogue local, et gardés comme données de test.

## Ajouter un écart

1. Vérifier l'entrée contre la spec DPV/HealthDCAT-AP en vigueur (citer la
   version et la date).
2. Corriger le fichier vendu, ou ouvrir un ticket si la correction demande un choix.
3. Ajouter une ligne au tableau ci-dessus : écart, source, date, correction ou ticket.
4. Signaler l'écart au HDH quand un canal existe.
