# Contrats d'entrée et de sortie fermés

Status: accepted

## Contexte

La traduction est déterministe : mêmes valeurs lues, même graphe. Mais des valeurs que
personne n'a prévues la traversent sans refus, et chacune finit en correctif isolé. Constaté
sur la 0.8.0 (`3ee8ae5`) :

- Une SP `SINGLE` à plusieurs valeurs rendait la première, sans anomalie. `accessRights` à
  `PUBLIC` et `NON_PUBLIC` donnait donc l'un ou l'autre, selon l'ordre reçu.
- L'exporteur lit la cardinalité et le type déclarés par le serveur, mais ne les compare pas à
  `sp_definitions.yml`.
- L'aspect `status` n'est pas lu : un asset supprimé logiquement reste exportable.
- `issued: "2026-12-24n'importe quoi"` est accepté, comme un âge minimum de 90 pour un maximum de 5.
- Une même information a plusieurs sources : `dcat:accessURL` vient d'une SP ou d'`externalUrl`,
  `adms:status` d'une SP ou de `deprecation`, `dct:format` d'une SP ou du nom du fichier.

En sortie, SHACL ne ferme rien : aucune règle embarquée de la Release 8 n'utilise `sh:closed`.
Une propriété qu'elles ne nomment pas passe sans remarque. `vcard:fn` et `csvw:primaryKey`,
émises aujourd'hui, sont dans ce cas. « Conforme » veut dire « aucune règle violée », pas « tout ce
qui sort est voulu ».

## Décisions

1. **Trois étapes, deux contrats.** Le réseau reste aux deux bouts.

   ```
   DataHub ─lire→ instantané ─[contrat d'entrée]→ pivot ─traduire→ graphe ─[contrat de sortie]→ fichier / HDH
   ```

2. **Contrat d'entrée.** `sp_definitions.yml` décrit les SP, l'annexe B de la spec les champs
   natifs lus. **Chaque information a une seule source** (décision du 2026-12-25) : la SP ou le champ
   natif, selon celui dont le sens est le plus proche de la propriété RDF. Aucune autre source ne
   remplace une valeur absente, invalide ou ambiguë. Chaque valeur a une seule issue :

   | Issue | Effet |
   |---|---|
   | absente | ERROR si la Release 8 l'exige, WARNING si elle la recommande |
   | acceptée | va dans le pivot, sous sa forme normale |
   | ignorée | WARNING, qui cite la valeur et le champ à corriger |
   | refusée | ERROR, tout le DataProduct est exclu (décision 3) |

   Est **refusé** : un asset supprimé dans DataHub, et une SP que le serveur définit autrement
   (décision 3). Un DataProduct supprimé est illisible. Un parent supprimé est seulement ignoré.

   Une **valeur invalide sur un champ facultatif ne bloque pas** : elle est ignorée et tracée
   (décision du 2026-12-24). L'exporteur ne choisit jamais à la place du steward : des bornes
   inversées, ou plusieurs valeurs pour une SP `SINGLE`, sont tous ignorés. Sur un champ exigé, la
   valeur ignorée laisse le champ absent, donc le jeu est exclu.

   La **clé primaire** d'une table suit la règle de l'interface DataHub (décision du 2026-12-28,
   #343) : la clé de la source, et la clé saisie seulement si la source n'en déclare pas. DataHub ne
   prévoit cette saisie que pour ce cas ; les deux ensemble donnent un WARNING.

   Un nom de contact absent donne aussi un WARNING (décision du 2026-12-28, #344) : la Release 8 ne le
   liste pas, mais l'ontologie vCard, qui définit le terme, en demande un (ADR-0007).

   La **même valeur répétée** dans une SP `SINGLE` est gardée, mais tracée par un WARNING (décision
   du 2026-12-27) : aucune saisie en trop ne passe en silence.

3. **Un refus bloque tout le DataProduct, jamais les autres** (décision du 2026-12-24). Que l'écart
   porte sur le DataProduct ou sur un de ses assets, le jeu est exclu. Les autres jeux continuent,
   et le code de sortie vaut 1. Les avertissements actuels (valeur ignorée, échantillon sans
   `accessUrl` omis) ne changent pas.

   Un asset supprimé dans DataHub mais encore cité par le DataProduct est un écart. Un asset hors
   output port, que l'export ne lit pas, n'en est jamais un.

   La règle vaut aussi pour une **définition du serveur** dont le type ou la cardinalité diffère de
   `sp_definitions.yml` : seuls sont exclus les jeux qui remplissent cette SP, eux-mêmes ou par un
   asset. Une SP que tous remplissent, comme `accessRights`, les exclut donc tous, un message par
   jeu. `string` et `rich_text` sont équivalents.

4. **L'instantané est la seule entrée de la traduction.** Les aspects lus sont écrits en JSON
   trié, avec les URN dans l'ordre de l'export : triées, ou celui de `--urn`. Rejouer un instantané
   donne le même fichier à l'octet près. Du profil d'un asset, seule la taille est gardée : le reste,
   que l'export ne lit pas, contient des valeurs réelles des données (décision du 2026-12-28, #306).

5. **Contrat de sortie.** `output_contract.yml` liste, par classe RDF, les propriétés émises,
   leur cardinalité et la nature de leur valeur. Tout triplet hors de cette liste est un **bug de
   l'exporteur** : une exception qui arrête la commande, jamais une anomalie adressée au
   steward. Une propriété qu'aucune règle officielle ne nomme y porte sa justification.

6. **SHACL reste, après le contrat de sortie.** Le contrat dit « rien d'imprévu ne sort », SHACL
   dit « ce qui sort respecte la Release 8 ». Le validateur officiel reste l'arbitre (ADR-0007).

7. **Bilan de conservation.** Chaque valeur lue est émise, ignorée ou refusée. Une valeur lue sans
   issue est un bug. C'est le test qui remplace l'ajout de cas un par un.

8. **Le HDH est un troisième contrat, hors de notre contrôle.** Il répond 200 même quand il perd
   des propriétés. `push-hdh` garde donc le Turtle envoyé, à côté de l'état de poussée, en local
   ou sur S3. Une commande de contrôle relit `GET /turtle/{id}` et le compare à ce Turtle : toute
   perte absente de la liste connue (`docs/research/hdh-healthdcat-ap-gaps.md`) est signalée.

## Mise en œuvre

Exigences, critères d'acceptation et découpage en tickets :
[`docs/specs/feature-contrats-fermes.md`](../specs/feature-contrats-fermes.md).

## Options écartées

- **Ajouter `sh:closed` aux règles embarquées** : elles ne seraient plus celles du validateur
  officiel, et la CI vérifie justement qu'elles relèvent les mêmes violations.
- **Arrêter tout l'export sur un écart de définition** : priverait de publication des jeux que
  l'écart ne touche pas.
- **Écarter seulement l'asset en écart** : publierait un jeu incomplet, sans que son lecteur le
  sache.
- **Garder des sources de repli** (`externalUrl` pour `accessUrl`, par exemple) : le steward ne sait
  plus quel champ corriger, et l'export publie une valeur saisie dans un autre sens.
- **Comparer le HDH à un nouvel export** : une modification faite depuis dans DataHub passerait pour
  une perte.
- **Continuer par cas de test** : ne prouve que les cas auxquels on a pensé.

## Conséquences

- Des jeux exportés aujourd'hui seront exclus. C'est voulu, mais les notes de version doivent le dire.
- Un jeu déjà envoyé au HDH, puis exclu, y garde sa dernière version jusqu'à sa correction.
- Ajouter une propriété demande de modifier le contrat en plus du mapping.
