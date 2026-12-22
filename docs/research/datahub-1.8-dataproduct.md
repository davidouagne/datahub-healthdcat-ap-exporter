# Data Product DataHub 1.8 à 1.10 : support et nouveaux alignements HealthDCAT-AP

Recherche rattachée à [#124](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/124)
(support des serveurs DataHub 1.7.x → 1.9.x, ADR-0004), étendue au serveur 1.10 le
2026-12-22. Deux questions :

1. L'exporteur supporte-t-il le modèle Data Product du serveur 1.8 ?
2. Quels alignements HealthDCAT-AP nouveaux le modèle permet-il, sans casser 1.7 ?

Vérifié le 2026-10-29 contre les sources primaires listées en fin de document.

## État des versions

- Serveur OSS **v1.8.0** publié le 2026-10-22 (branche `releases/v1.8.0`) ; **v1.9.0rc1** le
  2026-10-27.
- Aucun client `acryl-datahub` 1.8.x n'est publié sur PyPI. Le `1.8.0rc4` présent est
  *yanked* (« wrong version number ») et son schéma est **plus ancien** que 1.7.0.18
  (`dataProductProperties` en `schemaVersion` 2 contre 3) : à ignorer.
- Les clients `1.7.0.x` suivent `master` : 1.7.0.18 contient déjà les champs du serveur 1.8
  décrits ci-dessous ; 1.7.0 ne les contient pas.

> **Mise à jour du 2026-11-23 (#141).** Le client `acryl-datahub` 1.8.0 est publié (non
> *yanked*). La plage est portée à `>=1.7,<1.9`. Le contrôle Docker est passé sur un serveur
> 1.8.0 : la référence `datahub-1.8.ttl` est identique à `datahub-1.7.ttl`.

> **Mise à jour du 2026-12-22 (#210).** Le serveur **v1.10.0** est publié depuis le
> 2026-12-11, sans client `acryl-datahub` 1.10 à la date de #210 (2026-12-21). La plage est
> `>=1.7,<1.11`. Le contrôle Docker est passé sur un serveur 1.10.0 avec le client 1.9.0.6 :
> la référence `datahub-1.10.ttl` est identique à `datahub-1.9.ttl`. Il sera relancé à
> l'arrivée du client 1.10 (amendement de l'ADR-0004).

## Ce qui change dans le modèle Data Product

Comparaison des PDL `metadata-models/src/main/pegasus/com/linkedin/dataproduct/` et de
`entity-registry.yml` entre `releases/v1.7.0`, `releases/v1.8.0` et `releases/v1.9.0`,
puis entre les tags `v1.9.0` et `v1.10.0`.

| Changement | 1.7 | 1.8 | 1.9 | 1.10 | Nature |
|---|---|---|---|---|---|
| `dataProductProperties.parentDataProduct` (URN optionnel, relation `IsPartOf` vers `dataProduct`) | — | ✓ | ✓ | ✓ | additif : hiérarchie parent-enfant, sur le modèle de `parentDomain` |
| Aspect `dataProducts` sur les assets (`array[DataProductAssociation]`) | — | ✓ | ✓ | ✓ | miroir dénormalisé, **recherche seulement**, maintenu par `DataProductAssetsSideEffect` ; la source qui fait foi reste `dataProductProperties.assets` |
| `DataProductAssociation.outputPort` (booléen) | ✓ | ✓ | ✓ | ✓ | inchangé, déjà présent en 1.7 |
| `dataProductProperties.externalUrl` | ✓ | ✓ | ✓ | ✓ | inchangé |
| Type d'asset `api` dans `assets` | — | — | ✓ | ✓ | additif, ignoré avec un WARNING (#191) |
| Types d'asset `service`, `application`, `repository`, `aiAgent`, `agentSkill` dans `assets` | — | — | — | ✓ | additif, même traitement : ce ne sont pas des Datasets |
| `DataProductKey`, liste des aspects de l'entité `dataProduct` | = | = | = | = | inchangés |

En 1.10, `dataProductProperties` passe en `schemaVersion` 4 sans champ nouveau : seuls les
types d'asset admis et des annotations de recherche changent.

`dataProductProperties` ne porte **aucun** champ `lastModified`, de la 1.7 à la 1.10 :
`lastModified` existe seulement sur chaque `DataProductAssociation` (hérité de `Edge`).

Le CLI YAML (`datahub dataproduct upsert`) accepte `parent_data_product` et `output_ports`
dans les clients récents (1.7.0.18), mais toujours pas `structuredProperties`, d'où la
contrainte déjà documentée dans `reader/agents.py`.

## 1. Support : pas d'incompatibilité constatée

Sondes réalisées avec un payload au format 1.8 (`parentDataProduct` renseigné, asset avec
`outputPort`), désérialisé par `DataProductPropertiesClass.from_obj` :

| Client | `parentDataProduct` | Aspect asset `dataProducts` |
|---|---|---|
| 1.7.0 | ignoré sans erreur | inconnu : `get_entity_as_mcps` journalise `WARNING Ignoring unknown aspect type dataProducts` puis continue |
| 1.7.0.18 | lu | connu |

Conséquences :

- Le reader lit `dp.assets` (source qui fait foi) : inchangé en 1.8.
- La borne basse de la matrice CI (#127, `lowest-direct` = 1.7.0) contre un serveur 1.8
  produit **un avertissement par asset lu**. Ce n'est pas une panne, mais c'est du bruit. Le
  remède naturel : que `ReadContext.get_entity` demande explicitement les aspects que le
  reader exploite (paramètre `aspects` de `get_entity_semityped`). Ce n'est pas un
  aiguillage par version, donc c'est compatible avec ADR-0004 §4.
  *Mise à jour du 2026-11-23 :* c'est fait dans #142. Lors du contrôle Docker de #141, le
  client 1.7.0 a été lancé contre un serveur 1.8.0 : aucun `Ignoring unknown aspect type`
  dans la sortie, et un graphe identique à la référence.
- Tout nouveau champ lu doit tolérer son absence (`getattr(…, None)`) : la borne basse du
  client ne le connaît pas, et un serveur 1.7 ne le renvoie pas.

### Défaut existant découvert : `dct:modified` jamais émis

`reader/dataproduct.py` lit `dp.lastModified`, qui n'existe pas sur `DataProductProperties`.
`getattr` renvoie toujours `None`, donc `dct:modified` n'est jamais émis contre un vrai
DataHub. Les tests passent parce que `tests/fixtures/fake_datahub.py` ajoute ce champ au
faux aspect. Indépendant de la version.

## 2. Nouveaux alignements possibles

Termes vérifiés dans `shapes/ehds/hdap-validator-sensitivity-shape.ttl` (retirée depuis, #221).

| Source DataHub | Dispo | Cible HealthDCAT-AP | Contrainte SHACL | Remarque |
|---|---|---|---|---|
| `parentDataProduct` | 1.8+ | `dcat:qualifiedRelation` → `dcat:Relationship` (`dct:relation` + `dcat:hadRole`), ou `dct:relation` | `:Dataset_Shape`, `BlankNodeOrIRI` ; `:Relationship_Shape` exige `dct:relation` et `dcat:hadRole` | `dct:isPartOf` n'est pas dans la shape `Dataset`. La cible doit être l'IRI stable `{base_uri}/dataset/{id}` (= `dct:identifier` du parent), pas `dataset:{id}` que le HDH régénère. `dcat:inSeries` est écarté : une série regroupe des éditions d'un même jeu de données, pas une taxonomie. |
| `outputPort` | 1.7+ | choix `dcat:distribution` / non exporté | — | Proposition : si le Data Product déclare au moins un output port, seuls les ports deviennent des distributions ; sinon comportement actuel. Change la sortie des adoptants qui déclarent des ports. |
| `dataProductProperties.externalUrl` | 1.7+ | `dcat:landingPage` | `:Dataset_Shape`, `BlankNodeOrIRI` | non lu aujourd'hui |
| `institutionalMemory.elements[].url` | 1.7+ | `foaf:page` | `:Dataset_Shape`, `BlankNodeOrIRI` | déjà listé « non lu en v1 » dans `docs/mapping.md` |
| Aspect asset `dataProducts` | 1.8+ | contrôle, pas de triple | — | Repère un asset membre de plusieurs Data Products (autorisé depuis datahub#16387). |

### Asset partagé entre plusieurs Data Products

Le nœud d'une distribution est `node_uri("distribution", <URN de l'asset>)`
(`mapping/distribution.py`) : il ne dépend que de l'asset. Si deux Data Products exportés
dans le même graphe partagent un asset, leurs triples fusionnent sur un seul nœud ; avec
deux `dct:rights` hérités différents, la contrainte `maxCount 1` de
`:healthDistribution_Shape` est violée. Le défaut existe dès 1.7 et se repère sans
l'aspect 1.8 (en comparant les assets de la sélection). L'aspect `dataProducts` permet
seulement de le signaler même quand l'autre Data Product n'est pas sélectionné.

*Mise à jour du 2026-11-23 (#189) :* un GMS 1.7.0.1 ignore un nom d'aspect inconnu,
comme un GMS 1.8 (`entitiesV2?aspects=List(dataProducts)` → 200, `datasetKey` seul).
`dataProducts` est donc demandé à tous les serveurs de la plage ; l'avertissement
« hors sélection » n'apparaît qu'à partir d'un serveur 1.8.

### Hors périmètre 1.8

- Assets de type `api` (1.9) → candidat `dcat:DataService` / `dcat:accessService`.
  *Mise à jour du 2026-11-23 (#191) :* entité `api` (URN `urn:li:api:<id>`). Depuis #142,
  tout asset qui n'est pas un Dataset (dashboard, chart, `api`) faisait échouer l'export
  (`type d'entité absent de ASPECTS_READ`). Il est désormais ignoré avec un WARNING.
  *Mise à jour du 2026-12-22 (#194) :* pas d'export en `dcat:DataService`, voir la section
  suivante.

## 3. Assets `api` et `service` : pas de `dcat:DataService`

Question de #194, fermée sans suite le 2026-12-22. Constats tirés des PDL `api/` et
`service/` ; entre `v1.9.0` et `v1.10.0`, seules des annotations de recherche y changent.

**Une `api` n'est pas un service.** Elle décrit une opération : `GET /orders` et
`POST /orders` sont deux entités. Rien n'y fournit le `dcat:endpointURL` exigé par
`:DataService_Shape` :

| Champ | Contenu | Pourquoi il ne convient pas |
|---|---|---|
| `restApiProperties.path` | Chemin de l'opération | Relatif à l'URL de base du service, que l'`api` ne porte pas |
| `apiProperties.externalUrl` | Lien vers un registre, une documentation ou un code source | Ce n'est pas un point d'accès |
| `apiSignature.outputDatasetEdges` | Datasets dont le **schéma** décrit la réponse | Ne dit pas quelles données sont servies : ne justifie ni `dcat:servesDataset` ni `dcat:accessService` |

**Le `service` serait plus proche**, sans suffire. L'entité (`urn:li:service:<id>`) regroupe
des `api` (`serviceProperties.apis`) et peut être un asset de Data Product depuis la 1.10.
Mais :

- son seul champ dédié à une URL d'accès est `mcpServerProperties.url`, réservé aux serveurs
  MCP. Pour un service REST, il faudrait analyser le document `serviceDefinition.rawSpec` ou
  ajouter une structured property (contrat de l'ADR-0005) ;
- rien ne dit quelle distribution du Data Product le service expose ;
- le HDH ne garde qu'une partie d'un `dcat:DataService` (voir
  [hdh-healthdcat-ap-gaps.md](hdh-healthdcat-ap-gaps.md), § « Pertes à l'ingestion HDH »).

Aucun adoptant connu ne le demande. La condition de réouverture est dans
`.out-of-scope/api-assets-data-service.md`.

## Questions ouvertes

Tranchées le 2026-10-29 par ADR-0006 : relation qualifiée de rôle IANA `up` vers l'IRI
stable du parent, émise même hors sélection (l'ingestion HDH la conserve, mais réémet la
cible en `dcat:DataService`) ; ports exclusifs avec repli sur tous les assets, sans
rupture.

## Tickets

Sous-issues de #124 ouvertes à partir de cette recherche :

| Ticket | Sujet | État |
|---|---|---|
| #141 | Élargir la plage à 1.8 | fait (2026-11-23) : client 1.8.0 publié, contrôle Docker 1.8.0 passé |
| #142 | `ReadContext` demande explicitement les aspects lus | fait (2026-10-29) |
| #143 | `dct:modified` jamais émis | fait (2026-10-29) |
| #144 | Asset partagé entre DataProducts | fait (2026-10-29) |
| #145 | `dcat:landingPage` + `foaf:page` | fait (2026-10-29) |
| #146 | Hiérarchie `parentDataProduct` | fait (2026-11-23, PR #190) |
| #147 | Output ports → `dcat:distribution` | fait (2026-10-29) |
| #189 | Aspect asset `dataProducts` (asset partagé hors sélection) | fait (2026-11-23) : sonde GMS 1.7 concluante, WARNING hors sélection |
| #191 | Élargir la plage à 1.9 | fait (2026-11-23) : client 1.9.0 publié, contrôle Docker 1.9.0 passé, référence identique à 1.8 |

Hors #124 :

| Ticket | Sujet | État |
|---|---|---|
| #194 | Assets `api` → `dcat:DataService` | fermé sans suite (2026-12-22), voir § 3 |
| #210 | Élargir la plage à 1.10 | fait (2026-12-21) : contrôle Docker 1.10.0 passé avec le client 1.9.0.6, référence identique à 1.9 |

## Sources

- datahub-project/datahub, branches `releases/v1.7.0`, `releases/v1.8.0`,
  `releases/v1.9.0` : `metadata-models/src/main/pegasus/com/linkedin/dataproduct/*.pdl`,
  `metadata-models/src/main/resources/entity-registry.yml`.
- datahub-project/datahub, tags `v1.9.0` et `v1.10.0` (2026-12-22) : mêmes fichiers, plus
  `metadata-models/src/main/pegasus/com/linkedin/{api,service}/*.pdl`.
- `docs/how/updating-datahub.md` (branche `releases/v1.9.0`) : entrées « Metadata Model /
  Data Products » (`parentDataProduct`) et « GMS / search » (aspect asset `dataProducts`,
  `ResyncDataProductAssetsStep`).
- Wheels PyPI `acryl-datahub` 1.7.0, 1.7.0.18, 1.8.0rc4 (yanked) :
  `datahub/metadata/schemas/DataProduct*.avsc`, `datahub/ingestion/graph/client.py`
  (`get_entity_as_mcps`), `datahub/api/entities/dataproduct/dataproduct.py`.
