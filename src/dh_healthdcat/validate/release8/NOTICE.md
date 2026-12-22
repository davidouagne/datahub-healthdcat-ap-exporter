# Règles et listes de la validation embarquée

Fichiers générés par `scripts/build_embedded_rules.py` à partir de la configuration du
validateur officiel HealthDCAT-AP Release 8. Ne pas les modifier : corriger le script,
puis régénérer. Les sources et leurs sommes sont dans
`tests/integration/conformance/manifest.yml`.

Ces fichiers ne sont pas couverts par la licence Apache-2.0 du projet, mais par celles
de leurs auteurs. Conditions lues le 2026-12-22.

## `rules/` — règles SHACL

| Source | Auteur | Licence |
|---|---|---|
| [HealthDCAT-AP Release 8](https://data.health.europa.eu/healthdcat-ap/releases/release-8/) | © Union européenne (DG SANTE) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `rules/catalogue/` : [DCAT-AP 3.0.0](https://semiceu.github.io/DCAT-AP/releases/3.0.0/) | © Union européenne (SEMIC) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

Les deux spécifications placent sous CC BY 4.0 tout le contenu de leur dépôt, « unless
explicitly otherwise mentioned », sans nommer les fichiers SHACL.

**Modifications** : un en-tête, et les espaces de fin de ligne. Dans les trois fichiers
`shapes/*-shapes.ttl`, la règle sur `hasStructuredData` devient une forme à part,
`:StructuredData_Shape` : c'est une `sh:property` sans `sh:path`, que pyshacl refuse.

## `vocabularies.json` — codes des vocabulaires

Extraits réduits à ce que les règles vérifient : les codes et leur vocabulaire, sans
libellé, définition ni traduction ; plus quelques sous-classes et instances
d'ontologies du W3C, de la DCMI, de FOAF, de SPDX et de SEMIC.

| Listes | Auteur | Conditions |
|---|---|---|
| `access-right`, `continent`, `corporate-body`, `dataset-type`, `distribution-status`, `file-type`, `frequency`, `language`, `place` | Office des publications de l'UE | CC BY 4.0 (champ « License » de chaque liste sur [EU Vocabularies](https://op.europa.eu/en/web/eu-vocabularies)) |
| `country` | Office des publications de l'UE | [Avis de réutilisation de la Commission](http://publications.europa.eu/resource/authority/licence/COM_REUSE) : réutilisation autorisée si la source est citée |
| `data-theme` (14 codes), `planned-availability` (5 codes) | Office des publications de l'UE | Aucune licence indiquée sur la page de la liste |
| `coding-system`, `health-activity`, `health-theme`, `healthcategories`, `publisher-type`, `standard` | © Union européenne (DG SANTE) | CC BY 4.0, comme la Release 8 |
| `http://purl.org/adms/…` | © Union européenne (SEMIC) | [ISA Open Metadata Licence 1.1](https://joinup.ec.europa.eu/category/licence/isa-open-metadata-licence-v11) |

La notice de l'Office des publications invite à lui écrire
(op-copyright@publications.europa.eu) pour connaître les conditions de réutilisation des
EU Vocabularies. Cela n'a pas été fait.
