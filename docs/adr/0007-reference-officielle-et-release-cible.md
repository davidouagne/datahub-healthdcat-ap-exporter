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

   *Précisé le 2026-12-28 :*
   - **Où la lire** : le dépôt public de la Commission,
     [`healthdataeu/healthdcat-ap`](https://code.europa.eu/healthdataeu/healthdcat-ap), dossier
     `public/releases/release-8/` (spécification, règles, exemples). Le site `data.health.europa.eu`
     en est la publication. Le dépôt n'a pas de tag : une release peut y être modifiée sur place,
     d'où les empreintes de `tests/integration/conformance/manifest.yml`.
   - **Ce que la Release 8 ne définit pas** (la clé primaire d'une table, le nom d'un contact) suit
     la spécification qui définit le terme : ontologies du W3C (DCAT, CSVW, vCard) ou FOAF. Le code
     du HDH ne justifie jamais un choix : il sert à mesurer l'écart entre les spécifications et son
     catalogue.
   - **Transformer plutôt que supprimer** : une information présente dans DataHub et dans ces
     spécifications est exportée, avec un exemple.

2. **Un vocabulaire vendu se corrige ici** quand la documentation officielle le contredit.
   Chaque correction est consignée dans `docs/research/hdh-healthdcat-ap-gaps.md`, avec sa
   source et sa date. Une resynchronisation avec le HDH ne doit pas l'écraser.

3. **Conformité totale à la Release 8, dès maintenant** : vocabulaires et structure. Une seule
   release cible, sans option de configuration. L'objectif est **0 violation** sur les profils
   `public`, `restricted` et `non-public`. Tout est réexaminé à la sortie de la Release 9 (#223).

4. **Une URI hors des vocabulaires imposés n'est pas émise** : le validateur y voit une
   violation. L'exporteur le signale par un WARNING.
   - **Terminologies nationales** (#220) : l'information est gardée en texte dans
     `healthdcatap:hasCodeValues`, avec le nom et l'URI de l'ANS. CCAM et NABM déclarent en plus
     la catégorie européenne `PROC-CODES-NAT` dans `hasCodingSystem`. CIP13 et UCD n'ont pas de
     catégorie équivalente ; `ATC` ou `EMA-SPOR` désigneraient un autre système.
   - **Spécifications de référence** (#228) : un code sans entrée européenne est ignoré, sans
     repli sur l'URI de base.

5. **Le validateur officiel est l'arbitre.** La conformité se confirme avec le validateur
   HealthData@EU de la Commission européenne : l'image `isaitb/shacl-validator` et la
   configuration publiée avec la release cible (#230). Ni la sensitivity shape, ni l'API ou la
   préproduction du HDH ne servent plus à la confirmer. Pendant la mise en conformité, une
   liste versionnée recense les violations restantes, chacune avec son ticket ; toute violation
   nouvelle est un échec, et la liste doit finir vide.
   Un export que ce validateur accepte est conforme, et la PDS doit l'accepter : un refus ou
   une perte à l'import est un défaut de son Catalogue, à lui signaler, pas un motif pour
   changer l'export.

## Options écartées

- **Attendre la Release 9**, pour tout ou pour la seule structure : éviterait une reprise, mais
  laisserait des exports non conformes, que la PDS serait en droit de refuser.
- **Release configurable** : couvrirait à la fois la production et la préproduction de la
  PDS, au prix de deux jeux de vocabulaires et de shapes à maintenir.
- **Garder « le HDH fait foi »**, avec ou sans exception pour les URI exigées en
  préproduction : ferait dépendre la conformité d'un code en retard sur la spec.
- **Valider avec pyshacl et les seules règles officielles** : pyshacl refuse une règle de
  `non-public-shapes.ttl`, et un essai sans les règles de type et de vocabulaire a manqué une
  partie des violations. *(#221, le même jour : toutes les règles, une seule adaptée, et les
  codes des vocabulaires servent à la validation embarquée. Elle relève les mêmes violations
  sur tous les fichiers comparés, mais le validateur officiel reste l'arbitre.)*

## Conséquences

- **Remplace** le § 3 de l'ADR-0001 et sa « Revalidation R8 », et **révise** les URI de son
  § 2 (`conformsTo`). **Révise** aussi l'ADR-0005 § 4 : `conformsTo` n'a plus de repli sur
  l'URI de base.
- La mise en œuvre est suivie dans #219 (catégories et thèmes), #220 (systèmes de codage),
  #228 (`conformsTo`), #222 (structure), #231 (types RDF) et #227 (`PersonalData`, où la
  décision 2 rouvre les choix de #85 et #86). Jusqu'à leur livraison, l'exporteur émet encore l'ancienne forme.
- **État au 2026-12-22.** Sur l'export de référence `datahub-1.10.ttl`, le validateur officiel
  relève 31 violations, contre 0 sur l'exemple de la spec. Il en reste 25 avec les URI de la
  Release 8 : surtout des types RDF non déclarés (#231) et les écarts de structure (#222).
  *Atteint le même jour avec #222 : 0 violation sur les exports de référence et sur un export
  complet dans chacun des trois profils.*
- **Sensitivity shape.** Elle reste dans la validation embarquée et les tests en attendant #230
  et #221, sans valeur de preuve. Quand elle contredit la Release 8, la Release 8 l'emporte :
  elle exige par exemple `healthdcatap:publisherType`, remplacé par `dct:type`. Elle doit donc
  être retirée ou adaptée avant #222. *Adaptée dans #222, puis
  retirée dans #221 : la validation embarquée applique les règles officielles
  (`src/dh_healthdcat/validate/release8/`), et la CI les compare au validateur officiel, y
  compris sur des exports non conformes.*
- **Erreurs du mapping.** Les champs dont l'absence exclut un jeu (`HealthDataset.issues`)
  restent ceux du HDH, plus stricts que la Release 8. Les aligner est une autre décision.
  *Alignés le même jour dans #247 : seul un champ exigé par la Release 8, selon le profil du
  jeu, l'exclut. Un champ qu'elle recommande donne un WARNING ; un élément incomplet
  qu'elle n'exige pas est omis, avec un WARNING. Aucune option ne rétablit l'ancien filtre : si le
  Catalogue HDH refuse un jeu conforme, c'est à lui signaler (décision 5). La liste reste
  écrite dans le mapping, et un test la compare aux règles embarquées. Depuis #270, le
  mapping rend ces erreurs avec le graphe, et non plus dans `HealthDataset.issues`.*
- **Listes de codes.** Le 2026-12-22, le serveur des vocabulaires européens renvoyait un RDF
  vide. Les listes se lisent dans les fichiers publiés avec le validateur.
- La Release 8 est encore un projet de spécification de la Commission européenne. La cible
  est réexaminée à la publication de la Release 9 (#223).
