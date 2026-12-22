# Mapping DataHub ↔ HealthDCAT-AP

Documentation vivante du mapping implémenté par `src/dh_healthdcat/`. Reflète
le code réel, vérifié par les règles officielles de HealthDCAT-AP Release 8
(`src/dh_healthdcat/validate/release8/`, ADR-0007).

## Principe

**DataProduct → `dcat:Dataset`.** Les Datasets DataHub membres deviennent
`dcat:distribution` (par défaut) ou `adms:sample` (s'ils portent le tag
`dcat:sample`). Leur `schemaMetadata` devient `csvw:Table`/`csvw:Column`.
Si le DataProduct déclare au moins un **output port** (`outputPort` de
l'association), seuls les ports deviennent des `dcat:distribution` ; les autres
assets sont ignorés, sauf les échantillons tagués `dcat:sample` (ADR-0006).
Un asset qui n'est pas un Dataset DataHub (dashboard, chart, `api` du serveur
1.9, `service` du serveur 1.10…) n'est pas exporté : WARNING s'il aurait été lu,
rien s'il est hors des ports. Une `api` ne devient pas un `dcat:DataService` :
voir `docs/research/datahub-1.8-dataproduct.md`, § 3 (#194).

Un asset membre de plusieurs DataProducts reçoit une distribution distincte
dans chacun, avec un WARNING :

- partage entre deux DataProducts sélectionnés : sur le second (#144) ;
- partage avec un DataProduct hors sélection : d'après l'aspect asset
  `dataProducts` (serveur 1.8+, absent en 1.7 : rien n'est signalé), #189.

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
| `dcat:keyword` | NP, R | `globalTags` (hors `dcat:sample`) | |
| `dcat:theme` | M | constante `.../data-theme/HEAL` (voir note) | |
| `dct:type` | NP | `healthdcatap.datasetType` → `DatasetType` | |
| `dct:accessRights` | M, =1 | `healthdcatap.accessRights` → `AccessRights` | |
| `dcatap:applicableLegislation` | M | `healthdcatap.applicableLegislation` → `ApplicableRegulations` | |
| `dct:publisher` | R | `healthdcatap.publisher{Name,Homepage,Email,Type,Note}` : `foaf:name`, `cv:contactPoint` (voir note), `dct:type` → `PublisherType` et `dct:description`, facultatifs | agents.py |
| `dct:creator` | | `healthdcatap.creator{Name,Homepage,Email}` | agents.py |
| `dcat:contactPoint` | NP, R | `healthdcatap.contactPoint{Name,Email,Url}` : un email ou une URL suffit | agents.py |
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
| `dct:license` | | `healthdcatap.license`, URI absolue ; un texte libre → WARNING, gardé seulement dans `dct:rights` | dataproduct.py |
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
| `dct:relation` | | `dataProductProperties.parentDataProduct` (serveur 1.8+) : `{base_uri}/dataset/{id du parent}` (son `dct:identifier`) ; parent direct seulement, émis même si le parent n'est pas sélectionné ; absent (serveur 1.7, client 1.7.0) → rien n'est émis ; valeur qui n'est pas un URN de DataProduct, ou identifiant inutilisable en IRI → WARNING, ignorée (ADR-0006, #222) | dataproduct.py |
| `dqv:hasQualityAnnotation` | | entités `ASSERTION` | **P2, non implémenté** |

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
  compléter.
- **Élément exigé** (HDAB, ou point de contact d'un jeu `NON_PUBLIC`) : ERROR ; il est écrit
  tel quel avec `--no-strict`.

### Note — adresses et emails (#242)

`reader/addresses.py` contrôle toutes les valeurs libres émises en IRI : pages web, `license`,
`isReferencedBy`, `spatialCoverage`, `accessUrl`, `downloadUrl`, `externalUrl`, liens de
`institutionalMemory`.

- **Adresse** : schéma obligatoire (`https://www.x.fr`, pas `www.x.fr`), ni espace ni
  `< > " { } | \ ^` ou accent grave. Les espaces autour sont retirées.
- **Email** : une seule adresse. Un `mailto:` saisi par erreur est retiré.
- **Valeur invalide** : ignorée avec un WARNING, jamais complétée ni encodée. Le champ compte
  ensuite comme absent : s'il est exigé, le jeu est exclu, sans effet sur les autres.

Un jeu que rdflib refuse encore d'écrire (identifiant de DataProduct avec une espace, par
exemple) est exclu avec une ERROR, même avec `--no-strict`. Avec `--split-per-dataset`, les
caractères réservés de l'identifiant sont encodés dans le nom du fichier (`a?b` → `a%3Fb.ttl`).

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
| `dcat:accessURL` | M | sinon omis | `healthdcatap.accessUrl` (`entityTypes:[dataset]`), repli `datasetProperties.externalUrl` |
| `dcat:byteSize` (`xsd:nonNegativeInteger`) | | | `datasetProfile.sizeInBytes` (aspect **timeseries**, lu via `ReadContext.get_dataset_profile` → `graph.get_latest_timeseries_value`) |
| `dct:format` | R | | `healthdcatap.distributionFormat`, sinon déduit de l'extension du **nom technique** du dataset (jamais du displayName, qui ne la porte pas) |
| `dct:rights` (nœud `dct:RightsStatement`, pas un littéral direct — exigé `sh:BlankNodeOrIRI`) | | | texte de `healthdcatap.license` du DataProduct, URI ou texte libre |
| `dcatap:applicableLegislation` | M | M | hérité du DataProduct |
| `dct:title` / `dct:description` | | | `datasetProperties.name`/`.description`, fusion `editableDatasetProperties` |
| `adms:status` | | | `healthdcatap.distributionStatus` → `DistributionStatus` ; `deprecation.deprecated` écrase en `WITHDRAWN` |
| `csvw:Table` → `csvw:column` | | | `schemaMetadata.fields` ; `csvw:name` = `fieldPath` brut ; `csvw:title` = chemin lisible (`adresse.ville` pour une colonne imbriquée) ; `dct:description` = description saisie dans l'interface (`editableSchemaMetadata`), sinon celle de l'ingestion (`schemaMetadata`). Obligatoire en Release 8 : à défaut, le titre de la colonne, avec un WARNING par table (#222, #241) |

## Vocabulaires (`mapping/vocab/`)

11 fichiers vendus depuis
`hdh/.../controlled_vocabulary/controled_voc_dicts/` (voir `vocab/README.md`
pour la liste et la procédure de resynchronisation), plus quatre fichiers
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
  sont listées. Câblé dans `reader/dataproduct.py` ; toute autre valeur est ignorée
  avec un WARNING.
- **`DistributionStatus.yml`** — `COMPLETED` / `WITHDRAWN` → NAL EU Publications
  Office `.../distribution-status/*`. Câblé dans `reader/dataset.py` (`adms:status`) ;
  une dépréciation DataHub écrase en `WITHDRAWN`.

Toute résolution échoue explicitement (`UnknownVocabularyValueError`) plutôt
que de retomber sur un `skos:prefLabel "NA"@en` silencieux comme le fait le
HDH à l'ingestion (`resolve()`) ; le reader dégrade ces échecs en
`Severity.WARNING` via `resolve_or_warn()`/`resolve_many_or_warn()` pour ne
pas faire échouer tout l'export d'un DataProduct par ailleurs valide.

## Extension `assets.yml` (Phase 0)

Voir le fichier lui-même (`aphp/datahub-sample/setup/assets.yml`) pour le
détail exact.

- **29 structured properties** `entityTypes:[dataProduct]` : les 12 portant
  l'identité du publisher/creator/hdab, plus identifiants, vocabulaires
  contrôlés, contact, dates, rétention (voir tableau ci-dessus).
- **4 structured properties** `entityTypes:[dataset]` : `accessUrl`,
  `downloadUrl`, `distributionFormat`, `distributionStatus`.
- **1 Tag** : `dcat:sample`, marque les assets à exporter en `adms:sample`
  plutôt qu'en `dcat:distribution`.

## Reste à faire

| Sujet | Portée | Priorité |
|---|---|---|
| `healthdcatap:analytics` | Non exporté | P2 |
| `locn:address` (pays du HDAB) | `Agent.country` est lu et résolu mais jamais câblé dans `mapping/agent.py` (non exigé par la Release 8) | P2 |
| `prov:qualifiedAttribution` (dataController/dataProcessor) | Propriétés existantes non reprises, pas d'équivalent HealthDCAT-AP direct | P2 |
| `dqv:hasQualityAnnotation` | Entités `ASSERTION` (quality-layer) non lues | P2 |
| `healthdcatap.publishingFrequency` allowedValue `IRREGULAR` | Le vocabulaire HDH `Frequency` attend `IRREG` — écart détecté par `resolve_or_warn` (dégradé en avertissement, pas d'échec) | à corriger dans `assets.yml` |
| `healthdcatap.retentionPeriod` (ancienne, texte ISO 8601) | Dépréciée au profit de `retentionPeriodStart`/`retentionPeriodEnd`, toujours déclarée dans `assets.yml` mais plus exportée | à retirer une fois la curation terminée |
