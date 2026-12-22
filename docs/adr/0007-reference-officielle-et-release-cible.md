# Documentation officielle comme référence, Release 8 comme cible

Status: accepted

Contexte : triage du 2026-12-22 de
[#218](https://github.com/davidouagne/datahub-healthdcat-ap-exporter/issues/218), après le
retour de la Plateforme des données de santé (PDS, ex-HDH) sur deux exports de test. Sa
préproduction valide en **HealthDCAT-AP Release 8** et les refuse sur trois propriétés :
`healthCategory`, `healthTheme` et `hasCodingSystem`. À chaque fois, l'URI n'appartient pas
au vocabulaire européen attendu.

Deux choix antérieurs expliquent ces refus :

- L'ADR-0001 § 3 a retenu l'espace de noms `http://healthdataportal.eu/resource/authority/…`,
  faute de vocabulaire officiel. La
  [Release 8](https://data.health.europa.eu/healthdcat-ap/releases/release-8/) en publie un,
  sous `https://hdeu-dcat.data.health.europa.eu/resource/authority/`, et le rend obligatoire.
- Le projet tenait le code publié du Catalogue HDH pour référence, sans jamais corriger un
  vocabulaire vendu. Or ce code n'est pas à jour par rapport à la Release 8.

## Décisions

1. **La documentation officielle fait foi.** Dans l'ordre : la spec HealthDCAT-AP de la
   release cible, puis les vocabulaires officiels qu'elle désigne (DG SANTE, Office des
   publications de l'UE, DPV). Le code du HDH n'est plus une référence ; il renseigne
   seulement sur ce que le Catalogue sait lire.

2. **Un vocabulaire vendu se corrige ici** quand la documentation officielle le contredit.
   Chaque correction est consignée dans `docs/research/hdh-healthdcat-ap-gaps.md`, avec sa
   source et sa date. Une resynchronisation avec le HDH ne doit pas l'écraser.

3. **Vocabulaires : Release 8 dès maintenant**, pour `healthCategory`, `healthTheme`,
   `hasCodingSystem` et `conformsTo`. Une seule release cible, sans option de configuration.

4. **Structure : attendre la Release 9** et la documentation de l'API d'ingestion de la PDS.
   D'ici là, les écarts de propriétés et de classes avec la Release 8 (#222) sont des écarts
   résiduels acceptés. Le type de publisher en fait partie : la Release 8 change à la fois sa
   propriété (`dct:type` au lieu de `healthdcatap:publisherType`) et ses codes.

5. **Le validateur officiel est l'arbitre.** La conformité se confirme avec le validateur
   HealthData@EU de la Commission européenne : l'image `isaitb/shacl-validator` et la
   configuration publiée avec la release cible (#230). Ni la sensitivity shape, ni l'API ou la
   préproduction du HDH ne servent plus à la confirmer. Les écarts résiduels figurent dans une
   liste versionnée de violations acceptées ; toute violation nouvelle est un échec.

## Options écartées

- **Attendre la Release 9 pour tout** : un seul changement au lieu de deux, mais des exports
  refusés en préproduction jusque-là.
- **Release configurable** : couvrirait à la fois la production et la préproduction de la
  PDS, au prix de deux jeux de vocabulaires et de shapes à maintenir.
- **Garder « le HDH fait foi »**, avec ou sans exception pour les URI exigées en
  préproduction : ferait dépendre la conformité d'un code en retard sur la spec.
- **Valider avec pyshacl et les seules règles officielles** : pyshacl refuse une règle de
  `non-public-shapes.ttl`, et un essai sans les règles de type et de vocabulaire a manqué une
  partie des violations.

## Conséquences

- **Remplace** le § 3 de l'ADR-0001 et sa « Revalidation R8 », et **révise** les URI de son
  § 2 (`conformsTo`).
- La mise en œuvre est suivie dans #219 (catégories et thèmes), #220 (systèmes de codage),
  #228 (`conformsTo`) et #227 (`PersonalData`, où la décision 2 rouvre les choix de #85 et
  #86). Jusqu'à leur livraison, l'exporteur émet encore les anciennes URI.
- **Codes sans entrée européenne** (terminologies françaises, spécifications propres à un
  adoptant) : non tranché ici. Une même règle devra couvrir #220 et #228.
- **État au 2026-12-22.** Sur l'export de référence `datahub-1.10.ttl`, le validateur officiel
  relève 31 violations, contre 0 sur l'exemple de la spec. Il en reste 25 avec les URI de la
  Release 8 : surtout des types RDF non déclarés (#231) et les écarts de structure (#222).
- **Sensitivity shape.** Elle reste dans la validation embarquée et les tests en attendant #230
  et #221, sans valeur de preuve.
- **Risque accepté.** Un export conforme peut mal passer à l'import de la PDS : le Catalogue
  peut ne pas reconnaître une URI récente et afficher un libellé vide ou « NA ». L'effet sur
  sa production n'est pas vérifié ; la question est posée à la PDS.
- **Listes de codes.** Le 2026-12-22, le serveur des vocabulaires européens renvoyait un RDF
  vide. Les listes se lisent dans les fichiers publiés avec le validateur.
- La Release 8 est encore un projet de spécification de la Commission européenne. La cible
  est réexaminée à la publication de la Release 9 (#223).
