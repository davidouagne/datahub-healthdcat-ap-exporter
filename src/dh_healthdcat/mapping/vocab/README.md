# Vocabulaires contrôlés

La plupart des fichiers de ce dossier sont issus (vendus) des
dictionnaires de vocabulaire du catalogue HDH :

`hdh/catalogue-de-metadonnees/api/app/tableur_rdf_extractor/controlled_vocabulary/controled_voc_dicts/`

Ils sont dupliqués ici plutôt que référencés par chemin pour que ce dépôt reste
autonome (pas de dépendance de build sur un autre dépôt AP-HP). **En cas de
divergence, la documentation officielle fait foi** (HealthDCAT-AP, DPV ; ADR-0007) :
le fichier est corrigé ici, et la correction consignée. Une resynchronisation avec
le HDH ne doit pas l'écraser.

Fichiers vendus : `AccessRights`, `ApplicableRegulations`, `Booleans`,
`DatasetType`, `FileType`, `Frequency`, `HealthCategories`, `HealthTheme`,
`PersonalData`, `PublicationsEuropAuthorityCountry`,
`PublicationsEuropAuthorityLanguage`, `PublisherType`.

⚠️ Écarts connus entre ces fichiers vendus et la spec HealthDCAT-AP/DPV
officielle (namespace `PersonalData.yml`, terme `Death` sans équivalent DPV,
hôte `HealthCategories`/`HealthTheme`, corrigé ici) : consolidés dans
[`docs/research/hdh-healthdcat-ap-gaps.md`](../../../../docs/research/hdh-healthdcat-ap-gaps.md),
avec la politique appliquée et les corrections faites ou prévues.

Quatre fichiers sont d'auteur (pas vendus du HDH, qui ne publie pas de
dictionnaire équivalent) :

- `LegalBasis.yml` : mapping des 12 codes `A6-1-*`/`A9-2-*` de
  `healthdcatap.legalBasis` vers l'extension GDPR du Data Privacy
  Vocabulary (`https://w3id.org/dpv/legal/eu/gdpr#`). Les 12 identifiants ont
  été vérifiés terme à terme contre cette source le 2026-08-14 ; à revalider si
  le DPV publie une nouvelle version majeure.
- `CodingSystem.yml` : les 9 codes de `healthdcatap.coding`. `vocabulary_list`
  porte les URI du vocabulaire européen (Release 8, vérifiées le 2026-12-22) ;
  `code_values`, le texte des terminologies nationales `CIP13`/`UCD`/`CCAM`/`NABM`,
  avec les `CodeSystem.url` du SMT de l'ANS vérifiées le 2026-10-29 (voir
  `docs/research/coding-system-uris.md`).
- `ReferenceSpecification.yml` : `HL7-FHIR-R4` / `OMOP-CDM-5.4` / `HL7v2` de
  `healthdcatap.referenceSpecification` (→ `dct:conformsTo`) vers leurs
  URIs canoniques, vérifiées contre les sources primaires le 2026-08-28 (voir
  `docs/research/reference-specification-uris.md`). Tout autre code (p. ex.
  `OSIRIS`) retombe sur `<URI de base>/conformsTo/<code>` côté
  `reader/dataproduct.py`.
- `DistributionStatus.yml` : `COMPLETED` / `WITHDRAWN` de
  `healthdcatap.distributionStatus` (→ `adms:status`) vers le NAL EU
  Publications Office `.../distribution-status/*` (sous-ensemble retenu par le
  registre). Câblé dans `reader/dataset.py` ; une dépréciation DataHub écrase
  en `WITHDRAWN`.
