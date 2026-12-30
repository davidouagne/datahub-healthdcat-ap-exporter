# datahub-healthdcat-ap-exporter

Traduit les métadonnées d'un catalogue DataHub en RDF HealthDCAT-AP, pour un fichier
Turtle ou l'API du Catalogue de métadonnées du Health Data Hub (HDH).

## Langage

### Côté DataHub

**DataProduct**:
L'entité DataHub qui devient un `dcat:Dataset`. La racine de chaque graphe produit.
_Avoid_: dataset (réservé à `dcat:Dataset`), jeu de données

**Asset**:
Un Dataset DataHub membre d'un DataProduct. Devient une `dcat:distribution`, ou un
`adms:sample` s'il porte le tag `dcat:sample`.
_Avoid_: distribution (c'est la sortie, pas la source), fichier

**Structured property (SP)**:
Un champ typé `healthdcatap.*` porté par un DataProduct ou un asset, contenant une
valeur HealthDCAT-AP (code de vocabulaire, date, texte). Ce projet publie les définitions
canoniques des SP ; chaque adoptant les crée dans son propre DataHub. L'ancien préfixe
`fr.aphp.healthdcat.*` n'est plus lu.
_Avoid_: custom property, propriété personnalisée, tag

**Adoptant**:
Une organisation qui exploite l'exporteur sur son propre DataHub. L'AP-HP est l'adoptant
d'origine, pas un cas particulier du code.
_Avoid_: client, utilisateur (ambigu avec la personne qui lance la CLI), établissement

**URI de base**:
L'espace de noms HTTP appartenant à l'adoptant, sous lequel l'exporteur forge les
identifiants de ses jeux de données (`dct:identifier`). Toujours déclarée explicitement,
jamais devinée.
_Avoid_: base URL, namespace, domaine

**Version DataHub supportée**:
Une version du *serveur* DataHub (GMS) contre laquelle l'exporteur est vérifié et garanti
fonctionner. La plage annoncée ne contient que des versions vérifiées ; une version à
venir n'en fait partie qu'après vérification. La version de la bibliothèque cliente n'est
pas un engagement.
_Avoid_: version de DataHub (ambigu serveur/client), version acryl-datahub

**Instantané**:
Le fichier JSON qui garde tout ce qu'un export a lu dans DataHub, pour le refaire sans DataHub
(ADR-0008). Il ne contient ni connexion, ni URI de base.
_Avoid_: dump, cache, sauvegarde, snapshot (hors noms d'options et de code)

### Côté HealthDCAT-AP / RDF

**Modèle pivot**:
Les dataclasses (`HealthDataset`, `Distribution`, …) qui portent uniquement des valeurs
déjà résolues, entre le reader DataHub et le mapping RDF. Ne connaît ni DataHub ni RDF.
_Avoid_: DTO, représentation intermédiaire, modèle interne

**Vocabulaire d'auteur**:
Un fichier `mapping/vocab/*.yml` écrit par ce projet (pas repris du HDH), mappant des
codes courts vers des URIs d'autorité.
_Avoid_: custom vocab, vocabulaire local

**Vocabulaire vendu**:
Un fichier `mapping/vocab/*.yml` issu des dictionnaires du Catalogue HDH, puis corrigé là où
la documentation officielle (HealthDCAT-AP, DPV) le contredit : c'est elle qui fait foi
(ADR-0007). Écarts et corrections consignés dans `docs/research/hdh-healthdcat-ap-gaps.md`.
_Avoid_: vocabulaire importé, vocabulaire miroir

**HDAB**:
Health Data Access Body au sens EHDS ; porté par `healthdcatap:hdab`.
_Avoid_: organisme d'accès, autorité EHDS

### Envoi au HDH

**Registre des envois**:
Ce que l'exporteur sait de ce que chaque instance du HDH a reçu : l'id de chaque jeu et le
dernier Turtle envoyé.
_Avoid_: journal, historique (il ne garde que le dernier envoi), cache

**État de poussée**:
Le fichier du registre des envois qui garde l'id HDH de chaque DataProduct, par instance. Le perdre
ferait créer les jeux en double.
_Avoid_: registre (il comprend aussi les Turtle envoyés), fichier de suivi

**Création non confirmée**:
Une création envoyée au HDH dont l'exporteur ne connaît pas le résultat : le jeu existe peut-être
dans le Catalogue. L'état de poussée la garde jusqu'à ce que le steward ait vérifié.
_Avoid_: création en cours, échec de création (le HDH a répondu : refus, ou erreur 500), verrou

### Profils & validation

**Contrat d'entrée**:
Ce que l'exporteur accepte de lire dans DataHub, et l'issue de chaque valeur : émise, ignorée
avec un avertissement, ou refusée, ce qui exclut le jeu (ADR-0008). Aucune ne disparaît en silence.
_Avoid_: validation d'entrée, schéma

**Contrat de sortie**:
La liste des classes et propriétés RDF que l'exporteur peut émettre, avec la nature et le nombre
de leurs valeurs (ADR-0008). Un écart est un bug de l'exporteur : il arrête la commande.
_Avoid_: shape, profil, validation embarquée

**Validation embarquée**:
Le contrôle SHACL fait par l'exporteur avant tout envoi et par `dh-healthdcat validate`,
sans réseau ni Docker, avec les règles du validateur officiel. Elle doit relever les mêmes
violations que lui, sans le remplacer comme arbitre (ADR-0007). Avant #221, elle appliquait
la « sensitivity shape » du HDH, retirée depuis.
_Avoid_: sensitivity shape, shape HDH, validation SHACL locale

**Validateur officiel**:
Le validateur HealthData@EU de la Commission européenne, exécuté avec la configuration
publiée pour la release cible. Seul arbitre de la conformité d'un export (ADR-0007).
_Avoid_: validateur HDH, pyshacl, validateur SHACL (ambigu), validation embarquée

**Release cible**:
La version de HealthDCAT-AP que l'exporteur vise : la **Release 8** (projet de spécification
de la Commission européenne), vocabulaires et structure, jusqu'à la sortie de la Release 9
(ADR-0007). Avant le 2026-12-22, la cible était la Release 7 (« R7 » dans les ADR
et commentaires antérieurs).
_Avoid_: profil officiel, spec EC, version HealthDCAT-AP (ambigu avec celle du Catalogue)

**Champ exigé**:
Une propriété dont la Release 8 relève l'absence comme une violation, parfois pour un seul
profil (`NON_PUBLIC`). Son absence exclut le jeu de l'export.
_Avoid_: champ obligatoire (ambigu avec les exigences du HDH), champ requis

**Champ recommandé**:
Une propriété dont la Release 8 signale l'absence par un avertissement. N'exclut jamais un jeu.
_Avoid_: champ facultatif (comprend aussi les champs que la Release 8 ne recommande pas)

**Écart résiduel**:
Une violation relevée par le validateur officiel et pas encore corrigée, consignée avec son
ticket. L'objectif est de n'en avoir aucune (ADR-0007).
_Avoid_: divergence, non-conformité, bug
