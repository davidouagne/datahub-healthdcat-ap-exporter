# Changelog

## [0.11.0](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.10.0...v0.11.0) (2026-12-30)


### ⚠ BREAKING CHANGES

* `push-hdh` sans clé API sort avec le code 2 au lieu de 1. Adapter les scripts qui testent ce code.
* `export-file --base-uri …` avec un profil inconnu sort avec le code 2 au lieu d'exporter. Corriger ou retirer `--profile` et `$HDH_PROFILE`.
* un état de poussée à l'ancien format `{urn: id}`, sans numéro de version, est refusé avant tout envoi. Aucune version publiée ne l'a écrit.

### Features

* garder les envois au HDH dans un seul registre ([653e2db](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/653e2dba343253f8337d6e849e76d868e4573adb)), refs [#359](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/359)


### Bug Fixes

* ne pas recréer un jeu dont la création n'est pas confirmée ([4075748](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/40757484f1230b34601f93aebd6219a5860f2a5b)), refs [#364](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/364)
* refuser un profil inconnu même avec --base-uri ([2355627](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/235562725860230ca1eb6823e25364d5f8b0c573))
* sortir avec le code 2 quand la clé API manque ([0b8ee24](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/0b8ee2460b3b51522b07abb4ab9a194251cb8cc4)), refs [#363](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/363)

## [0.10.0](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.9.0...v0.10.0) (2026-12-28)


### ⚠ BREAKING CHANGES

* `csvw:primaryKey` n'est plus sur `csvw:Table`. La lire sur le `csvw:Schema` que cite `csvw:tableSchema`.

### Features

* déduire dcat:mediaType du format et retirer le commentaire de période ([4b3e039](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/4b3e03985626c209e33f4ca4191d87b92bf8fba2)), refs [#345](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/345)
* émettre la clé primaire sur le schéma de la table ([c9665f9](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/c9665f9bdae905474bc6513f6a3738d502ce8257))
* enregistrer un instantané et rejouer un export sans DataHub ([974f7f8](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/974f7f84e07d0b853bfe04c16b223c89da2fb660)), refs [#306](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/306)
* garder l'état de poussée en local ou sur S3 ([1fd2f03](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/1fd2f033015f8604dbb53d0cef04bcbf82cf6739)), refs [#307](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/307)
* garder le Turtle envoyé au HDH à côté de l'état de poussée ([5b48b29](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/5b48b29d3e813203843f0f684d024fdd5e25f64d)), refs [#308](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/308)
* refuser tout triplet hors du contrat de sortie ([1159568](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/11595685396fa2e14a14e376be8b1516162c76d4)), refs [#303](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/303)
* signaler un contact sans nom ([adf10bf](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/adf10bffa394d9a22f26e593490d89c4d1c16d84)), refs [#344](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/344)
* vérifier ce que le HDH a conservé avec verify-hdh ([36f7f98](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/36f7f986ea9ed041f5cbbd2f5f3e6af2b01f3f54)), refs [#309](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/309)


### Bug Fixes

* écrire le JSON-LD et le N-Triples dans un ordre stable ([9abd1aa](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/9abd1aaa68c44c9f8a5d7e461500b55410482b9c)), refs [#306](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/306)
* signaler les valeurs qui se perdaient sans trace ([a96e94f](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/a96e94fb2f9777da95650e7de473b7a2221bc1fc)), refs [#302](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/302)

## [0.9.0](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.8.1...v0.9.0) (2026-12-27)


### ⚠ BREAKING CHANGES

* un DataProduct supprimé dans DataHub est ignoré, même demandé par `--urn`. Un asset supprimé mais encore cité exclut son DataProduct : le retirer ou le restaurer. Un parent supprimé n'est plus cité par `dct:relation`.
* un jeu est exclu si une de ses SP `healthdcatap.*` remplies a, sur le serveur DataHub, un type ou une cardinalité différents de ceux du paquet, même si le champ est facultatif. `string` et `rich_text` sont équivalents.
* un jeu dont une SP `SINGLE` exigée a plusieurs valeurs différentes est exclu. Si le champ est facultatif, il est absent de l'export.
* des jeux exportés jusqu'ici seront exclus : une distribution sans SP `accessUrl` valide, même avec un `externalUrl`, et un jeu NON_PUBLIC sans tag, même avec des termes de glossaire. Sans la SP `distributionFormat`, `dct:format` est absent. Une dépréciation DataHub ne change plus `adms:status`. Un point de contact sans nom est émis sans `vcard:fn`.

### Features

* exclure un jeu dont une SP est définie autrement ([c471b4a](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/c471b4acee0f0ea5890b71621ae4d9a4d9ffa05c))
* lire chaque information dans une seule source DataHub ([9cd8138](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/9cd81385860a3cc2ccdc2aabc9fee896ca7be9ef))


### Bug Fixes

* contrôler les dates en entier et ignorer les bornes inversées ([a2d07cb](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/a2d07cb2a07c972c4a139db2659e22de693d42c6)), refs [#299](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/299)
* ignorer une SP SINGLE à plusieurs valeurs différentes ([67b166c](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/67b166c0bf9689fb70248f60f3c6b0ed0b9df988))
* ne plus citer un parent effacé définitivement ([8fc9898](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/8fc9898b7a6bd9352d5aa08b5dd1996325632256)), refs [#301](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/301)
* ne plus exporter un élément supprimé dans DataHub ([af5d8cf](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/af5d8cff09d8554db2eadaa93e97f9383face9b0))
* refuser les horodatages mal formés que Python tolère ([031c58b](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/031c58bed9053e0e18a60f96d7f4ae1c8a63d673))
* signaler une valeur répétée dans une SP SINGLE ([b2f7cc4](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/b2f7cc4d3bea6984e329fc98ba76d0614966b349)), refs [#298](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/298)

## [0.8.1](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.8.0...v0.8.1) (2026-12-27)


### Bug Fixes

* trier les DataProducts trouvés par la recherche ([8872d78](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/8872d7823b3d525a8c747b7afb7c245755292f2b)), refs [#305](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/305)

## [0.8.0](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.7.0...v0.8.0) (2026-12-23)


### ⚠ BREAKING CHANGES

* le `dct:identifier` d'un DataProduct dont l'id contient « : » change : `urn:li:dataProduct:cardio:venues` donne `{base_uri}/dataset/cardio:venues` au lieu de `{base_uri}/dataset/venues`. Avec `--split-per-dataset`, son fichier s'appelle `cardio%3Avenues.ttl`. Un id qui contient une espace avant son dernier « : » est désormais refusé, comme tout id inutilisable dans une IRI.

### Features

* citer le règlement EHDS et tout autre texte de loi ([257ea37](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/257ea376a28f0f785d9ab546854f5b08fbe5acef)), refs [#293](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/293)


### Bug Fixes

* continuer l'envoi après une erreur du HDH mal formée ([e3f3482](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/e3f34829c7bad2853522eabf3daec9c1ad8c71c6)), refs [#269](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/269)
* continuer l'envoi après une réponse illisible du HDH ([ed4e4d3](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/ed4e4d3b74d3417243969dd8cae9072183ad87e4)), refs [#269](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/269)
* garder en entier l'id d'un DataProduct ([6f3d348](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/6f3d3481aa4d1b71a84b1a67991602e647ea1d92)), refs [#268](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/268)
* ignorer les valeurs vides, négatives ou hors limites ([a8fea4b](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/a8fea4bf969abbba131f5ec434e4a28b52fe45a3)), refs [#279](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/279)
* ne plus citer un jeu exclu comme partageant un asset ([8739a44](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/8739a445d96f4d5a55fee533883cf85c69ff50dc)), refs [#286](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/286)
* ne plus écraser un fichier au même nom, à la casse près ([5551e4e](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/5551e4ee600c6626c2b7ec16ceb49434f37c26c5)), refs [#271](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/271)
* ne plus exporter le tag dcat:sample comme mot-clé ([227d816](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/227d81664fffca5bc09be6f3377ee7f3d7378204)), refs [#268](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/268)
* ne plus perdre l'id du HDH si l'état ne s'écrit pas ([75d0160](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/75d0160defcff82986839f1e6421198540048b89)), refs [#280](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/280)
* prévenir du doublon après une création à l'issue inconnue ([ad474aa](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/ad474aa7d0e6921d94b03c7c4d944921e185995d)), refs [#274](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/274)
* refuser un format inconnu et signaler un fichier non écrit ([994ff20](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/994ff201d97c67924578b713ceb4950cf22829c6)), refs [#271](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/271)
* refuser un littéral mal typé avant l'envoi au HDH ([6430f9c](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/6430f9c1a39170a10cfba0b49db5312183568b89)), refs [#281](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/281)
* refuser une URI de base invalide au démarrage ([d5b5f95](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/d5b5f95dc6df58ec3550e5db6375d9c04eb8001f)), refs [#279](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/279)
* reprendre le titre d'un asset modifié dans DataHub ([93c990f](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/93c990f713f76f04cb12c0474941d40b4669e099)), refs [#285](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/285)


### Documentation

* corriger l'exemple d'export en un fichier par jeu ([63a7d80](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/63a7d80f7d07570f3dbd4c4bf40aec2a60ea1b05))
* expliquer comment lancer un catalogue HDH local ([4c8095a](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/4c8095a1b622434a72b0e4f78053e583727fdb37))
* recenser les pertes constatées lors d'un push au HDH ([71a8163](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/71a8163d78666c35b76728b33cbb7c2d779e30f1))

## [0.7.0](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.6.0...v0.7.0) (2026-12-22)


### ⚠ BREAKING CHANGES

* `healthdcatap.license` et `healthdcatap.referenceSpecification` ne se saisissent plus sur un asset (Dataset DataHub), seulement sur le DataProduct. Selon sa documentation, DataHub refuse de retirer un type d'entité d'une propriété existante : recréer l'instance DataHub, puis y charger les définitions et les métadonnées. Ne pas supprimer ces propriétés pour les recréer sous le même nom : DataHub le refuse tant que ses index n'ont pas été nettoyés.

### Features

* dire dans chaque anomalie quel champ de quel asset corriger ([2ad3b9a](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/2ad3b9a7ab205c889c39781c07c473965464d6ac)), refs [#262](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/262)
* émettre la licence sur chaque distribution ([3fe6e4a](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/3fe6e4a077df6ebf3c4015ac9cc82e38a7c2de65)), refs [#261](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/261)


### Bug Fixes

* ignorer une valeur numérique infinie au lieu d'échouer ([0f8da5d](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/0f8da5dd8c9ef122511c7ec67bafb09cef22415b)), refs [#255](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/255)
* réserver license et referenceSpecification au DataProduct ([7a958e9](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/7a958e920a32aba4802e3bb417d4b029f7b1a9e4))

## [0.6.0](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.5.0...v0.6.0) (2026-12-22)


Pour passer de la 0.5.0 à la 0.6.0, suivre le guide de migration : [`docs/migration-0.6.0.md`](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/blob/v0.6.0/docs/migration-0.6.0.md).

### ⚠ BREAKING CHANGES

* `Other` n'est plus une valeur de `healthdcatap.distributionFormat`. DataHub refuse de retirer une valeur autorisée : suivre le guide de migration, qui fait charger les définitions deux fois.
* `dh-healthdcat validate` refuse des fichiers qu'il acceptait : URI hors des vocabulaires européens, types RDF manquants, fichier sans dcat:Dataset ou jeu sans dct:accessRights connu.
* les adresses web et emails invalides sont ignorés, ce qui peut exclure des jeux exportés jusqu'ici. Vérifier dans DataHub l'`accessUrl` des distributions, le contact du HDAB et, pour un jeu `NON_PUBLIC`, le point de contact (guide de migration, § 5). Une `license` en texte libre n'est plus émise en `dct:license`, seulement en `dct:rights`, et `FR-75` est ignoré dans `spatialCoverage`.
* le lien vers le DataProduct parent passe de `dcat:qualifiedRelation`, avec le rôle `up`, à `dct:relation`.
* les colonnes émettent csvw:title au lieu de csvw:titles.
* le publisher et le HDAB n'émettent plus foaf:mbox, foaf:homepage, healthdcatap:publisherType, healthdcatap:publisherNote ni healthdcatap:trustedDataHolder. La structured property `healthdcatap.trustedDataHolder` n'est plus lue ni définie.
* les valeurs `Death` et `Other` de `healthdcatap.personalData` ne sont plus admises : elles sont ignorées avec un avertissement. Les IRI émises pour `Identifying` et `Behavioral` changent. DataHub refuse de retirer une valeur autorisée : suivre le guide de migration, qui fait charger les définitions deux fois.
* une valeur de `healthdcatap.referenceSpecification` absente du vocabulaire européen n'est plus exportée (ignorée avec un avertissement). Le repli `<URI de base>/conformsTo/<code>` disparaît, et les IRI émises pour HL7-FHIR-R4, OMOP-CDM-5.4 et HL7v2 changent.

### Features

* décrire publisher et HDAB selon la Release 8 ([994cdf6](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/994cdf61d3456c4263272b06d493b8ff36862b4c))
* lier le DataProduct parent par dct:relation ([0dd5cce](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/0dd5cce95a44e4b93f808631fb1e50b1598dee05)), refs [#222](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/222)
* n'exclure un jeu que sur les champs exigés par la Release 8 ([45ed9b7](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/45ed9b7ac2aacf55e80ab543f76284d76ae99aee)), refs [#247](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/247)
* titrer et décrire les variables selon la Release 8 ([9c0cb10](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/9c0cb10d53efc88c73efbc29e0be8275d87a6a85)), refs [#222](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/222)
* valider avec les règles officielles de la Release 8 ([c16b5c2](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/c16b5c202157bd9df69fc243cd5e8263a5ce9c87))


### Bug Fixes

* aligner les libellés des types de jeux de données ([a8b3698](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/a8b36985eb602984a9192ca0fa3a798dd5898167)), refs [#231](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/231)
* corriger les libellés de personalData selon le DPV ([8e95448](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/8e95448756b518be7879bdc7da4dcebc1378345c)), refs [#239](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/239)
* déclarer le type RDF des ressources citées ([a6ad2b2](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/a6ad2b27ceb28879168d04ee6a64c062522bdb72)), refs [#231](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/231)
* émettre les catégories et thèmes en URI européennes ([74e17dd](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/74e17dde27c5ea7afbc4a47eb28f09ae55e3e815)), refs [#219](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/219)
* émettre les systèmes de codage sous la forme Release 8 ([9e9d951](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/9e9d9519ae9740972ad6aab240d7e09eedb7e0ab)), refs [#220](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/220)
* ignorer les adresses et emails invalides ([f60e2fb](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/f60e2fb4e4ac91e45a10ce29038b7988e8c1fbc7))
* limiter conformsTo au vocabulaire européen des standards ([f611d14](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/f611d14ff0a28f22f75d2850b3649d18c721d89e)), refs [#228](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/228)
* limiter personalData aux termes existants du DPV ([d644237](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/d644237fdda5175e007eb00bd4de6b66c5a746a9))
* lire les descriptions de colonnes de l'interface ([e8c222e](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/e8c222ed6dc620cc6041f350d0e7a7ec0eb11fa8)), refs [#241](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/241)
* ne plus citer assets.yml dans un avertissement ([cb4c30d](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/cb4c30de6c5d3c66090be4efbf277ed11332396a)), refs [#249](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/249)
* ne plus exporter le format Other ([7c68f20](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/7c68f20d0739c7a3d49f766359735392fccd1157))


### Documentation

* adopter la documentation officielle et la Release 8 ([704b4cd](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/704b4cdb95065e0eb44e45ed15ce2213648d8e64)), refs [#218](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/218)
* désigner le validateur officiel comme arbitre ([83a7f0c](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/83a7f0caca2be0a19da2ec35b9d7c61abcd08fad))
* étendre la recherche Data Product à DataHub 1.10 ([60d38e8](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/60d38e8c6cabdbf7b47c22d675cc0fadae8dc306)), refs [#194](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/194)
* expliquer pourquoi charger les définitions deux fois ([03fa4b4](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/03fa4b437e0a265ebc1a4ce3999815fc67506ac6)), refs [#238](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/238)
* garder les terminologies nationales en texte ([a19df0a](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/a19df0aa9303f1760ea546eb3b67823aa6815b7b))
* guider la migration vers la 0.6.0 ([e9f3d58](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/e9f3d5824968a906562d389b934963e397e9c09f)), refs [#238](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/238)
* retirer le backlog de la documentation du mapping ([63232c8](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/63232c8f150eccb563bb836c2c90808ad3753660)), refs [#226](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/226)
* un export validé doit être accepté par la PDS ([346c3ed](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/346c3ed0297b09e245959c55bdcc76a17a48c92e))
* vérifier les vocabulaires avec le validateur officiel ([34a23b2](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/34a23b22706e5b30c5c8ad777d0bc5e871b2343d))
* viser la conformité totale à la Release 8 ([fd3ea6e](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/fd3ea6ef70ecf7eaff0247acdfe5f8488f391a6a))

## [0.5.0](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.4.4...v0.5.0) (2026-12-21)


### Features

* supporter le serveur DataHub 1.10 ([d8a04aa](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/d8a04aa1cc9b86c5b91231fbd61b7dcc84866a6f)), refs [#210](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/210)
* supporter Python 3.13 ([17d122e](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/17d122e6c256c6a5fc8f70acfde9d7eae5fdd914)), refs [#211](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/211)

## [0.4.4](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.4.3...v0.4.4) (2026-12-21)


### Dependencies

* Bump acryl-datahub from 1.9.0.4 to 1.9.0.6 ([e9d2d67](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/e9d2d67d2e2cc1bbe8e92e942dd4c5d8f523b7b8))
* Bump the prod-minor-patch group with 2 updates ([d9b5ce2](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/d9b5ce2ef1d0044910c4ee7b60c0cfef8dc0cd5f))

## [0.4.3](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.4.2...v0.4.3) (2026-12-14)


### Dependencies

* Bump acryl-datahub from 1.9.0.3 to 1.9.0.4 ([69cd4ff](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/69cd4ff664637cafd05a7af32335247e4b0572a9))

## [0.4.2](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.4.1...v0.4.2) (2026-12-07)


### Dependencies

* Bump acryl-datahub from 1.9.0.2 to 1.9.0.3 ([f210474](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/f2104743000fe058ac96f530b2e94950308d6696))
* Bump filelock from 4.2.4 to 4.3.0 ([fbf12c7](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/fbf12c76a091b76c30ab5f664ee20665a72638fc))

## [0.4.1](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.4.0...v0.4.1) (2026-11-30)


### Dependencies

* Bump acryl-datahub from 1.9.0 to 1.9.0.2 ([c99517a](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/c99517ac7678beed233a48167481d5ee759dd9eb))
* Bump the prod-minor-patch group across 1 directory with 4 updates ([7e51f6d](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/7e51f6d0c00df74802cc3ea773a96f6658be108d))

## [0.4.0](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.3.3...v0.4.0) (2026-11-23)


### Features

* exporter la hiérarchie parentDataProduct ([891f9e4](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/891f9e406c4c2d6293fa97d12d56286c12cd0e25)), closes [#146](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/146)
* signaler un asset partagé avec un DataProduct hors sélection ([994736a](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/994736a4e023b7325c8ff36b7b82747a085ab6bb)), closes [#189](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/189)
* supporter le serveur DataHub 1.8 ([d4d1d37](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/d4d1d37773f437aca8f59d2f8a5e8cee97836aef)), closes [#141](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/141)
* supporter le serveur DataHub 1.9 ([67c5884](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/67c5884196e905ce6f450156d3b4830f47148fc2)), closes [#191](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/191)


### Bug Fixes

* ignorer un asset qui n'est pas un Dataset au lieu d'échouer ([02ecb30](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/02ecb30d304a696685e26f175d3b7f1016ab345d)), closes [#191](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/191)


### Documentation

* consigner la sonde GMS 1.7 de l'aspect dataProducts ([01ab2a1](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/01ab2a1120935e59f552d451c1681b6583792622))
* mettre à jour l'état des tickets de la recherche 1.8 ([47af948](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/47af948f95b2c3fd8845742c2a27f545108a7a7a))
* noter dans la recherche 1.8 l'élargissement et l'absence de bruit ([949d0c8](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/949d0c8f658d65029da4a358d7d062cc9e731e3c)), closes [#141](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/141)

## [0.3.3](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.3.2...v0.3.3) (2026-11-16)


### Dependencies

* Bump acryl-datahub from 1.7.0.19 to 1.7.0.20 ([071c307](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/071c307eb0f094154a313599b71187ea47b869c9))
* Bump typer from 0.28.0 to 0.29.1 in the prod-minor-patch group ([601ffe3](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/601ffe37cac570625baa553369a4e3e7357c486c))

## [0.3.2](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.3.1...v0.3.2) (2026-11-09)


### Dependencies

* Bump typer from 0.27.3 to 0.28.0 in the prod-minor-patch group ([e722ca0](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/e722ca0bc60973b9f74a1f83b2e556bbc208ce4f))

## [0.3.1](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.3.0...v0.3.1) (2026-11-02)


### Dependencies

* Bump acryl-datahub from 1.7.0.17 to 1.7.0.19 ([dffbddc](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/dffbddcf4e1f8abeafaeb21d9ee26195b11cc3da))
* Bump pyshacl from 0.40.1 to 0.40.2 in the prod-minor-patch group ([08dba5d](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/08dba5d6e4ee493cbd0a180ee27eee361e72f789))

## [0.3.0](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.2.0...v0.3.0) (2026-10-29)


### ⚠ BREAKING CHANGES

* la valeur `NFS` de `healthdcatap.coding` n'est plus reconnue (ignorée avec un avertissement) ; la remplacer par `NABM`. Les IRI émises pour CIP13, UCD, CCAM et NABM changent.
* `--base-uri` n'a plus de défaut (`https://eds.aphp.fr`) et le repli `urn:aphp:conformsTo:<code>` disparaît. Déclarer `base_uri` dans le profil ou passer `--base-uri` à `export-file` et `push-hdh`.
* les SP `fr.aphp.healthdcat.*` ne sont plus lues. Les définitions (`dh-healthdcat properties`) et les valeurs doivent être migrées vers `healthdcatap.*` avant de monter de version.
* acryl-datahub >= 1.7 et < 1.8 est désormais requis. Un environnement qui impose un acryl-datahub plus ancien, ou d'une mineure non encore vérifiée, ne peut plus installer l'exporteur sans forcer la résolution.

### Features

* avertir si le serveur DataHub est hors de la plage supportée ([c8edb92](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/c8edb9234297d5a200d2bc48a1a5107017a200c2)), closes [#128](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/128)
* exporter dcat:landingPage et foaf:page ([3dabe4b](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/3dabe4b6f550cd5ac13fbc00b67a3aaf1c800ae7)), closes [#145](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/145)
* lanceur local d'un serveur DataHub isolé par version ([5aa454f](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/5aa454f2b66802acd9a7b8f01f53b8926a4513c3)), closes [#170](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/170)
* lire les structured properties sous le préfixe healthdcatap ([7e78057](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/7e78057bc16db96019eb2e3f58a1e9cf66adc961)), closes [#135](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/135)
* livrer les définitions des SP et la commande properties ([0a97c45](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/0a97c457a3ed6e5dd88a958616044cbb75178553)), closes [#134](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/134)
* ne publier que les output ports d'un Data Product ([5868297](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/5868297bf212e4d056b32416e589308470335d7f)), closes [#147](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/147)
* rendre l'URI de base obligatoire ([a45ddc7](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/a45ddc7571ac39bebb91150c051785fe5cb95ef2)), closes [#136](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/136)
* URIs de l'ANS pour les systèmes de codage français ([a8bc3a9](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/a8bc3a9b3cde16576fcfe8e95ff879675eddbeae)), closes [#138](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/138)


### Bug Fixes

* émettre dct:modified depuis les distributions ([5059fe2](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/5059fe21ed593ba33a317510613e734d7b8b4d13)), closes [#143](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/143)
* ne demander à DataHub que les aspects lus ([f5d7e5f](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/f5d7e5ff22d95d612d390bba6ec83e7f076abcf8)), closes [#142](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/142)
* ne supprimer que les volumes du projet après le contrôle Docker ([eb2713d](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/eb2713de47f214ba078c48c630c2dce6ca4b32d1)), closes [#170](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/170)
* relever le plancher de typer à 0.16 ([abf9762](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/abf976277b8fd6f666b04123ac53dc6377b512fb)), closes [#127](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/127)
* un nœud de distribution par DataProduct pour un asset partagé ([a7ee466](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/a7ee4667b1fb7830a924c01c9b07f14ae15a894f)), closes [#144](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/144)


### Dependencies

* Bump msgpack from 1.2.2 to 1.2.3 ([6aac09e](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/6aac09e0b3be975fd6814dcdcce71f4a1dc05bb2))


### Documentation

* ADR-0004 politique de support des versions DataHub ([cd08972](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/cd08972d0e98411c85fc44b75180761ffcb2ced0)), closes [#124](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/124)
* ADR-0005 contrat des structured properties healthdcatap.* ([1cb4331](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/1cb43318fa67be87abfa279acccd6d7676f5ab37)), closes [#125](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/125)
* ADR-0006, hiérarchie de Data Products et output ports ([3b9a756](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/3b9a756fb8e708c31d918c5ef2f2b143e41e945e))
* guide de migration vers la 0.3.0 ([57475b6](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/57475b61c761cf5a31fcb6abd1ca088c0aa1225d)), closes [#140](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/140)
* lancer les scripts shell sous Windows avec Git Bash ([8488097](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/848809718517b0fae8e68a80e2ead251f735e33c)), closes [#170](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/170)
* note de recherche sur les URIs des systèmes de codage ([3763ef5](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/3763ef530182264b1079ccb962b413106e353b5a)), closes [#137](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/137)
* présenter l'exporteur pour tout adoptant ([c07da2c](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/c07da2c9572a86fe97aa984ac9b60f01f018552b)), closes [#139](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/139)
* procédure d'élargissement de la plage DataHub ([b3ced16](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/b3ced16b0a54b0f35384a7725e115952404dbfd7)), closes [#131](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/131)
* recherche sur le Data Product de DataHub 1.8 ([1cc296d](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/1cc296d9b269e05f27e14c283f6bb31ef8de82cf)), closes [#124](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/124)
* versionner les specs sous docs/specs ([371d8ba](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/371d8baf1e24f9e75b510a8fd0b1832f2bdaf0e8))


### Build System

* restreindre acryl-datahub à la plage vérifiée &gt;=1.7,&lt;1.8 ([afd1180](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/afd1180f5c45fa3e9a4b503ded77987b3bb6868f)), closes [#127](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/127)

## [0.2.0](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.1.9...v0.2.0) (2026-10-26)


### ⚠ BREAKING CHANGES

* Python 3.11 minimum. Les utilisateurs en 3.10 restent sur la série 0.1.x.

### Features

* abandonner Python 3.10, en fin de vie ([22bef55](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/22bef552828682d639dcb3c69055bccac33f0dd6))


### Dependencies

* acryl-datahub 1.7.0.14 → 1.7.0.16, certifi 2026.7.22 → 2026.10.19 ([3fba98c](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/3fba98c1e4137972d2436144d0ad42cab934257c))
* Bump acryl-datahub from 1.7.0.16 to 1.7.0.17 ([9b6d757](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/9b6d7574db80fba02b57e9c056a454c4ca7dbd0a))


### Documentation

* **adr:** release patch sur montée de dépendance de prod ([3fba98c](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/3fba98c1e4137972d2436144d0ad42cab934257c))

## [0.1.9](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.1.8...v0.1.9) (2026-10-05)


### Documentation

* activer les Dependabot security updates (ADR-0003) ([4dd6140](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/4dd61405cf265b3e480bf4748e26f31cd86ace6c))


### Dependencies

* urllib3 2.7.0 → 2.8.0 : corrige PYSEC-2026-4175, PYSEC-2026-4176 et PYSEC-2026-4177 ([6b3940b](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/6b3940b6efae5f1739b647f4e85d5aa9b218dd23))

## [0.1.8](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.1.7...v0.1.8) (2026-09-20)


### Documentation

* corriger l'état du ruleset tags-v et du dépôt jumeau ([495efa9](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/495efa90c4b9a2f9a918848fedb7ca0c52593d83))
* corriger l'état du ruleset tags-v et du dépôt jumeau ([3e32e23](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/3e32e23cffbe999696df669bc536726f29a8a568))
* ruleset main comme unique protection de branche ([9a757ab](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/9a757ab46f6dd4860ef2a02c02a074a3ad8aa960))
* ruleset main comme unique protection de branche ([6b87bea](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/6b87bea3e7d316d377d887c121f0762f16aecf77))

## [0.1.7](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.1.6...v0.1.7) (2026-09-18)


### Documentation

* flag PersonalData.yml namespace mix and Death term vs DPV-PD spec ([a44355c](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/a44355cede3e1fa2964d2d6931ec846acbc11c7a))
* flag PersonalData.yml namespace mix and Death term vs DPV-PD spec ([c702260](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/c70226070fc4e1071c4dadd6bd368e3f4ff8a168))
* revert local Death removal, consolidate HDH vs HealthDCAT-AP gaps ([1a86b4d](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/1a86b4d474811cb04a025585039e2d53ccced3ce))
* revert local Death removal, consolidate HDH vs HealthDCAT-AP gaps ([6380124](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/638012485e3a7b7bdb07f226b73afcc969f1d2ec))

## [0.1.6](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.1.5...v0.1.6) (2026-09-17)


### Documentation

* add Python versions badge to README ([48ff23e](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/48ff23e2165a3bb15eda22ef8391ffbbc5506fff))
* switch the Python versions badge to a static one ([3d90788](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/3d9078894ac49ea5f077fc8a9d45c9af6fdde0f2))
* switch the Python versions badge to a static one ([8497abb](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/8497abb620f614978a008906ba117495699ee7e8))

## [0.1.5](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.1.4...v0.1.5) (2026-09-14)


### Documentation

* publish the shared CI/CD, security & quality standard ([f73b400](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/f73b400e2a4f7650075b721116422ede591f1528))
* publish the shared CI/CD, security & quality standard ([af84194](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/af8419482a577273bb3a9a1da28b7ca334da519d))
* reconcile ADR-0003 with the CI/CD standardization pass ([965e086](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/965e0864ab30b581b760e5fde1b86707c11a58d7))
* reconcile ADR-0003 with the CI/CD standardization pass ([500112e](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/500112eee4a4e9b6f921ecf3a9dad5c4e006641a))

## [0.1.4](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.1.3...v0.1.4) (2026-09-02)


### Bug Fixes

* **release:** garder fromJSON du sync uv.lock + dispatch de rattrapage ([ac29cd9](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/ac29cd92ec3880cdf25ae373a9d8784b2982fd00))
* **release:** garder fromJSON du sync uv.lock + dispatch de rattrapage ([481b650](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/481b6501698a6901f071afdd1302db17181d1975))

## [0.1.3](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.1.2...v0.1.3) (2026-09-02)


### Bug Fixes

* **audit:** job pip-audit vert + signalement par issue fiabilisé ([63d878e](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/63d878e28d7d31c2cc76c68360d84a5f5fcefe1d))
* **audit:** job vert + issue seule, et répare le signalement ([c1d2705](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/c1d270574b0b36c0ebf7dab8a8b244aa365e5837))
* **release:** recaler uv.lock sur le bump de version ([d06155c](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/d06155c906d99bb3393c1be1e4ec6b77afb3b301))
* **release:** recaler uv.lock sur le bump de version ([dd2a2f5](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/dd2a2f5ef738cef6a3ffbbfce0cc66b05ccfdfe5))

## [0.1.2](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.1.1...v0.1.2) (2026-08-28)


### Bug Fixes

* ruleset tags v* sans bypass Integration ni règle creation ([96869e6](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/96869e6cff122a0d4124c3b6543f7972b74f6d60))
* ruleset tags v* sans bypass Integration ni règle creation ([d5c0ce6](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/d5c0ce67ce08b79911881aa18cdc5c6498b1218e))

## [0.1.1](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/compare/v0.1.0...v0.1.1) (2026-08-28)


### Bug Fixes

* signoff release-please via le fichier de config ([ada5620](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/ada56208854f8584aa176b251e529a5fce450401))
* signoff release-please via le fichier de config, pas l'input ([26f2cff](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/26f2cff2c63090275938521a67c3369c78375e37))
* tolérer les corps de commit longs de Dependabot dans commitlint ([46d02d2](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/46d02d2e82aed6b4830f1109abe7d39e50aff9eb))
* tolérer les corps de commit longs de Dependabot dans commitlint ([34b8f7b](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/34b8f7b2ad995e921edab3bfa24df7c78ad2279d))


### Documentation

* badges CI / Codecov / PyPI / licence dans le README ([a2fe10f](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/a2fe10f707575da51c54d1f06bffedea3a312f77))
* badges CI / Codecov / PyPI / licence dans le README ([9a57021](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/9a570213401eefe2e7b9d2df3ede32acb940296a))
* consolider les notes de recherche CI/CD sur main ([f961893](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/f961893221a714aeae0d1291f128a52bd54f3491))
* JSON reproductible des rulesets main et v* ([e19ec4b](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/e19ec4bd59d27ca6361b9c2a6eb4c4d59148bd3d))
* JSON reproductible des rulesets main et v* ([#27](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/27)) ([2df33f9](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/2df33f988e1d2b584cd6108a1ba929d8ccaa9837))
* research — Dependabot support for uv (map [#17](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/17), ticket [#21](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/21)) ([1058efd](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/1058efdf3ea3dce28feaf9999d0e6b39e4ca6c66))
* research — PyPI Trusted Publishing + OIDC (map [#17](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/17), ticket [#23](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/23)) ([5cc793f](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/5cc793f33839233ce4d1335389e2471c4ba0730b))
* research — release-please for Python + PyPI (map [#17](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/17), ticket [#22](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/22)) ([d372369](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/commit/d372369c802826b628a892dbf88785cca6c51028))
