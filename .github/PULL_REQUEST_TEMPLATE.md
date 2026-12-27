<!--
Merge par rebase : chaque commit de la branche atterrit tel quel sur `main` et
est lu par release-please. Le titre de PR n'entre pas dans l'historique.
-->

## Résumé

<!-- Quoi et pourquoi, en quelques lignes. -->

## Checklist

- [ ] Chaque commit est signé DCO (`git commit -s`) et est un Conventional Commit valide (`build` / `chore` / `ci` / `deps` / `docs` / `feat` / `fix` / `perf` / `refactor` / `revert` / `style` / `test`), en-tête ≤ 100 caractères, sans point final.
- [ ] Historique de branche propre, sans commit de merge (rebase interactif avant ouverture, mise à jour par rebase) — tous les commits atterrissent tels quels sur `main`.
- [ ] `uv run pytest` passe.
- [ ] Si une correspondance de champ DataHub → HealthDCAT-AP a changé : `docs/mapping.md` est à jour.
- [ ] Si un vocabulaire contrôlé (`mapping/vocab/*.yml`) a changé : la valeur exacte a été vérifiée dans la documentation officielle et avec le validateur officiel (`scripts/validate-official.sh`).
- [ ] Si la plage `acryl-datahub` est élargie : contrôle Docker passé sur X.Y (`scripts/verify-datahub-version.sh X.Y.Z`, voir `CONTRIBUTING.md`). Ne s'applique pas aux montées de patch.
