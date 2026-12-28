# Mapping DataHub ↔ HealthDCAT-AP

Documentation vivante du mapping implémenté par `src/dh_healthdcat/`. Reflète
le code réel, vérifié par les règles officielles de HealthDCAT-AP Release 8
(`src/dh_healthdcat/validate/release8/`, ADR-0007).

## Principe

**DataProduct → `dcat:Dataset`.** La Plateforme des données de santé (PDS, ex-HDH) a
confirmé cette correspondance en décembre 2026. Les Datasets DataHub membres deviennent
`dcat:distribution` (par défaut) ou `adms:sample` (s'ils portent le tag
`dcat:sample`). Leur `schemaMetadata` devient `csvw:Table`, `csvw:Schema` et `csvw:Column`.
Si le DataProduct déclare au moins un **output port** (`outputPort` de
l'association), seuls les ports deviennent des `dcat:distribution` ; les autres
assets sont ignorés, sauf les échantillons tagués `dcat:sample` (ADR-0006).
Un asset qui n'est pas un Dataset DataHub (dashboard, chart, `api` du serveur
1.9, `service` du serveur 1.10…) n'est pas exporté : WARNING s'il aurait été lu,
rien s'il est hors des ports. Une `api` ne devient pas un `dcat:DataService` :
voir `docs/research/datahub-1.8-dataproduct.md`, § 3 (#194).

Un asset membre de plusieurs DataProducts reçoit une distribution distincte
dans chacun, avec un WARNING :

- partage entre deux DataProducts sélectionnés : sur le second (#144), sauf si le
  premier est exclu de l'export (#286) ;
- partage avec un DataProduct hors sélection : d'après l'aspect asset
  `dataProducts` (serveur 1.8+, absent en 1.7 : rien n'est signalé), #189.

**Contrat de sortie** (ADR-0008, #303). `mapping/output_contract.yml` liste, par classe RDF, chaque
propriété que l'exporteur peut émettre : nombre maximal, nature, type ou langue. Un écart est un bug de
l'exporteur : la commande s'arrête et le message nomme la classe, la propriété et le DataProduct.
Ce n'est pas une saisie à corriger dans DataHub, mais un défaut à signaler au projet.

## Espaces de noms (`mapping/namespaces.py`)

Alignés sur `queries.yaml:prefixes_ttl` côté HDH. `DCT` est un alias de
`rdflib.namespace.DCTERMS`.

## Correspondance DataProduct → `dcat:Dataset`

`M` = exigé par la Release 8 : son absence est une ERROR et exclut le jeu ·
`NP` = exigé d'un jeu `NON_PUBLIC` seulement · `R` = recommandé par la Release 8 : son
absence donne un WARNING · `⚙️` = dérivé/calculé, pas une saisie.

`NP, R` : ERROR en `NON_PUBLIC`, WARNING sinon. `NP` seul : ERROR en `NON_PUBLIC`, rien
sinon. Un droit d'accès absent exclut le jeu ; les champs `NP` sont alors traités comme ceux
d'un jeu `PUBLIC`. La liste est dans `mapping/requirements.py`, et
`tests/unit/test_required_fields.py` la compare aux règles officielles (#247). La Release 8
recommande d'autres champs, dont l'absence n'est pas encore signalée (#224).

| Propriété | | Source DataHub | Module |
|---|---|---|---|
| `a dcat:Dataset, dcat:Resource` | ⚙️ | constante | dataset.py |
| `dct:identifier` (`xsd:anyURI`) | M | `{base_uri}/dataset/{dataProductKey.id}` (URI de base de l'adoptant, obligatoire : `--base-uri` ou `base_uri` du profil) | dataproduct.py |
| `dct:title` | M | `dataProductProperties.name` | dataproduct.py |
| `dct:description` | M | `dataProductProperties.description` | dataproduct.py |
| `dct:alternative` | | `healthdcatap.acronym` | |
| `dcat:keyword` | NP, R | `globalTags` (hors `dcat:sample`) ; tag sans nom → WARNING, ignoré | |
| `dcat:theme` | M | constante `.../data-theme/HEAL` (voir note) | |
| `dct:type` | NP | `healthdcatap.datasetType` → `DatasetType` | |
| `dct:accessRights` | M, =1 | `healthdcatap.accessRights` → `AccessRights` | |
| `dcatap:applicableLegislation` | M | `healthdcatap.applicableLegislation` → `ApplicableRegulations`, ou URI absolue émise telle quelle ; autre valeur → WARNING, ignorée (#293) | |
| `dct:publisher` | R | `healthdcatap.publisher{Name,Homepage,Email,Type,Note}` : `foaf:name`, `cv:contactPoint` (voir note), `dct:type` → `PublisherType` et `dct:description`, facultatifs | agents.py |
| `dct:creator` | | `healthdcatap.creator{Name,Homepage,Email}` | agents.py |
| `dcat:contactPoint` | NP, R | `healthdcatap.contactPoint{Name,Email,Url}` : un email ou une URL suffit ; sans nom, `vcard:fn` est absent, avec un WARNING : la Release 8 ne le liste pas, mais l'[ontologie vCard](https://www.w3.org/2006/vcard/ns) en demande un (#344) | agents.py |
| `healthdcatap:hdab` | M, =1 | `healthdcatap.hdab{Name,Homepage,Email}` : `foaf:name`, `cv:contactPoint` (voir note) | agents.py |
| `dct:provenance` | NP | `healthdcatap.provenance` | |
| `dpv:hasPurpose` | R | `healthdcatap.purpose` | |
| `healthdcatap:healthCategory` | M | `healthdcatap.healthCategory` → `HealthCategories` | |
| `healthdcatap:healthTheme` | R | `healthdcatap.healthTheme` → `HealthTheme` | |
| `dct:spatial` | | `healthdcatap.spatialCoverage` → `PublicationsEuropAuthorityCountry` ou URI absolue ; autre valeur (ex. `FR-75`) → WARNING, ignorée | dataproduct.py |
| `dcat:distribution` | M, ≥1 | assets non tagués `dcat:sample` ; seulement les output ports si le DataProduct en déclare (ADR-0006) | dataset.py (reader) |
| `adms:sample` | R | assets tagués `dcat:sample` ; sans `dcat:accessURL`, omis avec un WARNING | dataset.py (reader) |
| `dct:language` | | `healthdcatap.language` → `PublicationsEuropAuthorityLanguage` | |
| `dct:issued` (`xsd:date`) | | `healthdcatap.issued` (un `date` — émis en `xsd:date`, pas `xsd:dateTime`) | |
| `dct:modified` (`xsd:dateTime`) | | ⚙️ le plus récent des `dct:modified` des distributions (`datasetProperties.lastModified` des assets, hors `adms:sample`) ; absent si aucun asset n'en porte. `dataProductProperties` n'a pas d'horodatage propre | dataproduct.py |
| `dct:temporal` | | `temporalCoverageStart`/`End` | |
| `dct:accrualPeriodicity` | | `publishingFrequency` → `Frequency` | |
| `dct:conformsTo` | | `referenceSpecification` → `ReferenceSpecification` (vocab d'auteur), URI du vocabulaire européen « Standard » ; une URI de cette liste passe telle quelle ; autre valeur → WARNING, ignorée (ADR-0007 § 4) | dataproduct.py |
| `dct:license` | | `healthdcatap.license`, URI absolue, reprise sur chaque distribution ; un texte libre → WARNING, gardé seulement dans `dct:rights` | dataproduct.py |
| `dct:isReferencedBy` | | `healthdcatap.isReferencedBy` ; DOI nu (`10.x/…`) ou `doi:` préfixé → `https://doi.org/…` | |
| `healthdcatap:numberOfRecords`/`numberOfUniqueIndividuals`/`min|maxTypicalAge` | | `number` | |
| `healthdcatap:populationCoverage` | | `healthdcatap.populationCoverage` | |
| `healthdcatap:retentionPeriod` | | `retentionPeriodStart`/`End` → `dct:PeriodOfTime` | |
| `healthdcatap:hasCodingSystem` | | `coding` → `CodingSystem` (vocabulaire d'auteur), URI du vocabulaire européen ; `CCAM` et `NABM` → `PROC-CODES-NAT`, émis une seule fois ; `CIP13` et `UCD` → rien | dataproduct.py |
| `healthdcatap:hasCodeValues` (texte) | | `coding`, terminologies nationales (`CCAM`, `NABM`, `CIP13`, `UCD`) : nom et URI de l'ANS, avec un WARNING (ADR-0007 § 4) | dataproduct.py |
| `dpv:hasLegalBasis` | | `legalBasis` → `LegalBasis` (vocabulaire d'auteur) | |
| `dpv:hasPersonalData` | | `healthdcatap.personalData` → `PersonalData` | Termes du DPV PD v2.3 (vérifiés le 2026-12-22), sous le préfixe `dpv-pd#` imposé par la Release 8 (#227) |
| `healthdcatap:hasStructuredData` (`xsd:boolean`, R7 1..1) | | dérivé : `true` ssi ≥1 asset émis porte un `schemaMetadata` (→ `csvw:Table`) | `model.py::HealthDataset.has_structured_data` ; toujours émis, `false` compris ; validateur HDH indifférent |
| `healthdcatap:hasVariables` → `csvw:TableGroup` (R7, `minCount 1` si `hasStructuredData`) | | ⚙️ regroupe par `csvw:table` toutes les `csvw:Table` du dataset (distributions + samples) | `dataset.py` ; émis ssi ≥1 `csvw:Table` ; nœud `<tablegroup:{uuid}>`, `dct:title` = titre du jeu |
| `dcat:landingPage` | | `dataProductProperties.externalUrl` ; valeur qui n'est pas une IRI absolue → WARNING, ignorée | dataproduct.py |
| `foaf:page` | | `institutionalMemory.elements[].url`, un par lien, sans doublon ; valeur qui n'est pas une IRI absolue → WARNING, ignorée | dataproduct.py |
| `dct:relation` | | `dataProductProperties.parentDataProduct` (serveur 1.8+) : `{base_uri}/dataset/{id du parent}` (son `dct:identifier`) ; parent direct seulement, émis même si le parent n'est pas sélectionné ; absent (serveur 1.7, client 1.7.0) → rien n'est émis ; valeur qui n'est pas un URN de DataProduct, identifiant inutilisable en IRI, ou parent supprimé ou introuvable dans DataHub → WARNING, ignorée (ADR-0006, #222, #301) | dataproduct.py |

### Note — type RDF des ressources citées

La Release 8 exige que l'export déclare la classe des ressources citées par leur URI,
par exemple `<…/frequency/DAILY> a dct:Frequency`. `mapping/cited.py` associe chaque
propriété à sa classe, sauf celles dont le validateur charge déjà le vocabulaire
(`healthCategory`, `healthTheme`, `dcat:theme`, `adms:status`). `dct:type` porte en plus son
libellé (`skos:prefLabel`) : un `skos:Concept` sans libellé est lui-même une violation.

### Note — publisher / creator / hdab

Ces trois agents sont portés par des **structured properties plates,
directement sur le `DATA_PRODUCT`**, plutôt que par un CorpGroup référencé
via un `owner`. Contrainte du connecteur d'ingestion réellement utilisé côté
AP-HP (`aphp/datahub-yaml-source`) : il ne supporte ni `kind: CORP_GROUP` ni
`kind: OWNERSHIP_TYPE`, et n'interprète pas `type: urn:li:ownershipType:...`
dans `owners:` comme un type personnalisé — seul `structuredProperties:` sur
un document `DATA_PRODUCT` est fiable. `reader/agents.py` lit ces propriétés
directement sur l'entité DataProduct.

Le publisher et le HDAB ont chacun un `cv:contactPoint` (Release 8, #222), nœud
`cv:ContactPoint` avec `cv:email` (`…Email`, texte sans `mailto:`) et `cv:contactPage`
(`…Homepage`). Un des deux suffit. Le creator garde `foaf:mbox` et `foaf:homepage`.

### Note — éléments incomplets (#247)

Un publisher sans nom, ou sans email ni page web, est une violation de la Release 8, alors
que son absence est acceptée. De même pour un creator sans nom, un point de contact sans
email ni URL et un échantillon sans `dcat:accessURL` (il est omis avec sa table).

- **Élément non exigé** : il n'est pas émis, même avec `--no-strict`, et un WARNING dit quoi
  compléter. Pour un agent ou un contact, il cite aussi les SP remplies qui sont perdues avec lui,
  comme `publisherType` et `publisherNote` d'un publisher sans nom (#302).
- **Élément exigé** (HDAB, ou point de contact d'un jeu `NON_PUBLIC`) : ERROR ; il est écrit
  tel quel avec `--no-strict`.

### Note — une seule source par information (ADR-0008, #297)

Chaque propriété RDF vient d'un seul champ DataHub. S'il est vide ou invalide, elle est
absente : aucune autre source ne le remplace. Ne sont donc pas lus : l'`externalUrl` d'un
asset, la dépréciation DataHub, l'extension du nom technique et les termes de glossaire.

Quatre cas ne sont pas des doubles sources : le titre et les descriptions saisis dans
l'interface priment sur ceux de l'ingestion ; un asset sans titre prend son nom technique ;
une colonne sans description prend son titre ; la clé primaire saisie dans DataHub sert quand la
source n'en déclare pas (#343).

### Note — SP définie autrement sur le serveur (ADR-0008, #300)

Le type et la cardinalité de chaque SP remplie sont comparés à `sp_definitions.yml`, sur le
DataProduct et sur chaque asset lu. `string` et `rich_text` sont équivalents.

- **Définition différente** : ERROR sur l'entité qui remplit la SP, une fois par SP, même si le
  champ est facultatif. Le jeu est exclu ; ceux qui ne remplissent pas cette SP ne sont pas
  touchés. Corriger la définition dans DataHub : `datahub properties upsert` seul peut être refusé,
  car DataHub ne change pas le type d'une SP, et demande un numéro de `version` pour sa cardinalité
  ([documentation](https://docs.datahub.com/docs/api/tutorials/structured-properties)).
- **SP absente du serveur** (définition supprimée ou renommée) : WARNING, sans exclusion.

### Note — SP remplie mais jamais lue (#302)

Une SP `healthdcatap.*` remplie sur une entité où l'exporteur ne la lit pas, comme `license` sur un
asset, donne un WARNING qui dit où la saisir. De même pour une SP `healthdcatap.*` qu'il ne connaît
pas. Les SP d'autres préfixes ne sont pas concernées.

### Note — éléments supprimés dans DataHub (ADR-0008, #301)

La suppression logique (`status.removed`) masque une entité dans la recherche de DataHub, mais elle
reste lisible par son URN. L'export en tient compte :

- **DataProduct supprimé** : `IGNORÉ`, même demandé par `--urn`, avec un code de sortie 1 (sauf
  `export-file --no-strict`).
- **Asset supprimé mais encore cité** : ERROR sur l'asset, à retirer du DataProduct ou à restaurer.
  Le jeu est exclu : omettre l'asset publierait un jeu incomplet. Un asset hors output port, que
  l'export ne lit pas, n'est pas concerné.
- **Parent supprimé, ou effacé définitivement** : `dct:relation` est absente, avec un WARNING ; le
  jeu est exporté.

### Note — valeurs saisies (#242, #279)

`reader/values.py` contrôle les valeurs lues dans DataHub.

- **Texte vide ou fait d'espaces** : absent, sans avertissement propre. Le repli s'applique
  s'il existe (titre et description de l'ingestion) ; un champ exigé est
  « manquant » et exclut le jeu. Les autres textes sont émis tels que saisis.
- **SP `SINGLE` à plusieurs valeurs** (ADR-0008, #298) : si elles diffèrent, toutes sont ignorées,
  avec un seul WARNING qui les cite, même si une seule est valide ; un champ exigé est alors
  « manquant ». Elles sont comparées sans les espaces autour et, pour un nombre ou une date,
  après conversion : `PUBLIC` saisi deux fois, ou `"5"` et `5.0`, forment une seule valeur, gardée
  avec un WARNING, sans les espaces autour si les saisies ne diffèrent que par elles.
- **Nombre** : entier positif ou nul. Un nombre négatif ou décimal est ignoré avec un WARNING,
  jamais arrondi.
- **Date** (#299) : `AAAA-MM-JJ`, contrôlée en entier. D'un horodatage ISO 8601 complet
  (`2026-12-24T23:30:00-05:00`), le jour tel que saisi est gardé, sans conversion de fuseau.
  Toute autre saisie est ignorée avec un WARNING : `2026-12-24?`, `2026-W52`, heure sans les
  secondes ou séparée par une espace.
- **Bornes inversées** (ADR-0008, #299) : un minimum supérieur au maximum, ou un début postérieur à
  la fin, fait ignorer les deux bornes, avec un seul WARNING. Vaut pour l'âge type, la couverture
  temporelle et la durée de conservation. Deux bornes égales, ou une borne seule, sont émises.
- **Horodatage d'asset** : en millisecondes. S'il ne donne pas une date possible, il est ignoré
  avec un WARNING.

`reader/values.py` contrôle aussi toutes les valeurs libres émises en IRI : pages web, `license`,
`isReferencedBy`, `spatialCoverage`, `accessUrl`, `downloadUrl`, `externalUrl`, liens de
`institutionalMemory`.

- **Adresse** : schéma obligatoire (`https://www.x.fr`, pas `www.x.fr`), suivi d'une adresse, ni espace ni
  `< > " { } | \ ^` ou accent grave. Les espaces autour sont retirées.
- **Email** : une seule adresse. Un `mailto:` saisi par erreur est retiré.
- **Valeur invalide** : ignorée avec un WARNING, jamais complétée ni encodée. Le champ compte
  ensuite comme absent : s'il est exigé, le jeu est exclu, sans effet sur les autres.

Un jeu impossible à écrire (identifiant de DataProduct avec une espace, ou texte sans forme
UTF-8) est exclu avec une ERROR, même avec `--no-strict`. Avec `--split-per-dataset`, les
caractères réservés de l'identifiant sont encodés dans le nom du fichier (`a?b` → `a%3Fb.ttl`).
Si deux noms ne diffèrent que par la casse, seul le premier jeu est écrit et le second est
signalé en échec : Windows et macOS confondraient les deux fichiers.

### Note — `dcat:theme`

v1 émet toujours et uniquement `.../data-theme/HEAL` (constante). Le HDH n'a
pas de vocabulaire `theme` dédié parmi ses 19 fichiers ; `HEAL` seul satisfait
déjà `dcat:theme minCount 1`. Aucune propriété `healthdcatap.theme`
n'est nécessaire tant qu'aucun besoin de thème secondaire n'est identifié.

## Correspondance Dataset DataHub → `dcat:Distribution` / `adms:sample`

Une `dcat:distribution` sans `dcat:accessURL` exclut le jeu : l'omettre cacherait une partie
des données. Un `adms:sample` sans `dcat:accessURL` est omis (voir la note sur les éléments
incomplets).

| Propriété | Distribution | Sample | Source |
|---|---|---|---|
| `dcat:accessURL` | M | sinon omis | `healthdcatap.accessUrl` (`entityTypes:[dataset]`) |
| `dcat:byteSize` (`xsd:nonNegativeInteger`) | | | `datasetProfile.sizeInBytes` (aspect **timeseries**, lu via `ReadContext.get_dataset_profile` → `graph.get_latest_timeseries_value`) |
| `dct:format` | R | | `healthdcatap.distributionFormat` → `FileType` ; valeur hors du vocabulaire (ex. `NDJSON` : choisir `JSON`) → WARNING, ignorée (#251) |
| `dcat:mediaType` | | | déduit de `healthdcatap.distributionFormat` par `MediaType` : le type IANA que la [table « File type »](http://publications.europa.eu/resource/authority/file-type) donne à ce format (`CSV` → `text/csv`). Absent, sans WARNING, si elle n'en donne aucun, en donne plusieurs (`MPEG4`), ou un type que sa forme exclut du registre de l'IANA (`SHP` → `application/x-shapefile`) (#345) |
| `dct:rights` (nœud `dct:RightsStatement`, pas un littéral direct — exigé `sh:BlankNodeOrIRI`) | | | texte de `healthdcatap.license` du DataProduct, URI ou texte libre |
| `dct:license` | R | R | `healthdcatap.license` héritée du DataProduct, si c'est une URI absolue ; quand elle manque, un seul WARNING par DataProduct, et non un par distribution (#261) |
| `dcatap:applicableLegislation` | M | M | hérité du DataProduct |
| `dct:title` / `dct:description` | | | valeur saisie dans l'interface (`editableDatasetProperties.name`/`.description`), sinon celle de l'ingestion (`datasetProperties.name`/`.description`) ; à défaut, le titre est le nom technique (#285) |
| `adms:status` | | | `healthdcatap.distributionStatus` → `DistributionStatus` |
| `csvw:Table` → `csvw:column` | | | `schemaMetadata.fields` ; `csvw:name` = `fieldPath` brut ; `csvw:title` = chemin lisible (`adresse.ville` pour une colonne imbriquée) ; `dct:description` = description saisie dans l'interface (`editableSchemaMetadata`), sinon celle de l'ingestion (`schemaMetadata`). Obligatoire en Release 8 : à défaut, le titre de la colonne, avec un WARNING par table (#222, #241). Colonne en double : la première est gardée ; description saisie pour une colonne absente du schéma : ignorée ; un WARNING dans les deux cas (#302) |
| `csvw:Table` → `csvw:tableSchema` → `csvw:Schema` | | | schéma de la table, défini par [CSVW](https://www.w3.org/ns/csvw) (W3C) et non par la Release 8 : `csvw:column`, les mêmes colonnes que la table, et `csvw:primaryKey`, le `csvw:name` de chaque colonne de la clé primaire. Clé de la source : `schemaMetadata.primaryKeys` et colonnes `isPartOfKey`, réunis ; sinon seulement, clé saisie dans DataHub (`editablePrimaryKeys`), comme dans l'interface. Clé saisie en plus de celle de la source, ou chemin qui ne désigne pas une seule colonne → WARNING, ignoré (#343) |

## Vocabulaires (`mapping/vocab/`)

11 fichiers vendus depuis
`hdh/.../controlled_vocabulary/controled_voc_dicts/` (voir `vocab/README.md`
pour la liste et la procédure de resynchronisation), plus cinq fichiers
d'auteur :

- **`LegalBasis.yml`** — mapping des 12 codes `eu-gdpr:A6-1-*`/`eu-gdpr:A9-2-*`
  vers l'extension GDPR du DPV (`https://w3id.org/dpv/legal/eu/gdpr#`).
- **`CodingSystem.yml`** — les 9 codes de `healthdcatap.coding`
  (SNOMED-CT, LOINC, ICD-10/11, ATC : vocabulaire européen « Coding System » de la
  Release 8, vérifié le 2026-12-22 ; CIP13, UCD, CCAM, NABM : texte avec la
  `CodeSystem.url` du Serveur Multi-Terminologies de l'ANS,
  `https://smt.esante.gouv.fr/terminologie-*`, CIP13 et UCD partageant celle du
  référentiel CIP/UCD ; vérifiées le 2026-10-29, cf.
  `docs/research/coding-system-uris.md`).
- **`ReferenceSpecification.yml`** — `HL7-FHIR-R4`, `OMOP-CDM-5.4` et `HL7v2` →
  entrées `FHIR`, `OMOP-CDM` et `HL7` du vocabulaire européen « Standard » (Release 8,
  vérifié le 2026-12-22), qui ne précise pas les versions. Les 25 URI officielles y
  sont listées. Nommé dans `sp_definitions.yml`, sans limiter la saisie dans DataHub ;
  toute autre valeur est ignorée avec un WARNING.
- **`DistributionStatus.yml`** — `COMPLETED` / `WITHDRAWN` → NAL EU Publications
  Office `.../distribution-status/*`. Lu dans `reader/dataset.py` (`adms:status`).
- **`MediaType.yml`** — code de `FileType` → type de média IANA, d'après la table « File type »
  de l'Office des publications (version 20250618-0, lue le 2026-12-28). Lu dans
  `mapping/distribution.py` (`dcat:mediaType`).

Parmi les fichiers vendus, `ApplicableRegulations.yml` est complété ici : 2023/138 (données de forte
valeur), 2025/327 (EHDS) et 2022/868 (gouvernance des données). Il laisse aussi passer toute URI
absolue, car la Release 8 n'impose pas de liste (#293) : DataHub ne limite donc pas la saisie à ces
codes. Un même texte saisi sous deux URI différentes est émis deux fois.

Toute résolution échoue explicitement (`UnknownVocabularyValueError`) plutôt
que de retomber sur un `skos:prefLabel "NA"@en` silencieux comme le fait le
HDH à l'ingestion (`resolve()`) ; le reader dégrade ces échecs en
`Severity.WARNING` via `resolve_or_warn()` pour ne
pas faire échouer tout l'export d'un DataProduct par ailleurs valide.
