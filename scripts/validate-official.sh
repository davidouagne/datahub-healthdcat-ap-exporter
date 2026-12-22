#!/usr/bin/env bash
# Conformité Release 8 par le validateur officiel (ADR-0007 § 5).
#
#   scripts/validate-official.sh [fichier.ttl ...]
#
# Sans argument, valide les exports de référence (tests/integration/expected/), puis
# les exports complets et non conformes (tests/integration/conformance/). Compare
# aussi les violations à celles de la validation embarquée (#221).
# Sortie : 0 conforme aux écarts résiduels, 1 écart nouveau, entrée inutile ou
# désaccord avec la validation embarquée, 2 défaut du contrôle lui-même.
#
# Télécharge les fichiers officiels au premier passage (36 Mo, sommes vérifiées,
# gardés dans .cache/), démarre le validateur sur un port libre et supprime ce
# conteneur à la fin. Prérequis : Docker. De 2 à 4 minutes, surtout le
# démarrage : la configuration officielle est utilisée telle quelle, et précharge
# ses trois profils.
set -euo pipefail

# Figée par empreinte : l'éditeur ne publie pas forcément un tag par version.
image="isaitb/shacl-validator@sha256:81ed09f65e98ad08ca4b3b5a55bcb4818fa4fcd0f40bf283010a010aa95f29a8"
startup_timeout=600

case "${1:-}" in
  -h | --help) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
esac

fail() { echo "ERREUR DU CONTRÔLE : $*" >&2; exit 2; }

for file in "$@"; do
  [ -f "$file" ] || fail "fichier introuvable : $file"
done

root="$(cd "$(dirname "$0")/.." && pwd)"
# Sous Git Bash, Docker et Python attendent un chemin Windows.
if command -v cygpath >/dev/null; then root="$(cygpath -m "$root")"; fi
cache="$root/.cache/validateur-officiel"
export PYTHONIOENCODING=utf-8

validator() { uv run --project "$root" python "$root/scripts/official_validator.py" "$@"; }

validator fetch "$cache"

echo "Démarrage du validateur (2 à 4 min)…"
# MSYS_NO_PATHCONV : Git Bash réécrirait les chemins internes au conteneur.
container="$(MSYS_NO_PATHCONV=1 docker run -d -p 127.0.0.1::8080 \
  -v "$cache/resources:/validator/resources:ro" \
  -e validator.resourceRoot=/validator/resources/ "$image")" \
  || fail "démarrage du conteneur impossible"
trap 'docker rm -f "$container" >/dev/null' EXIT

deadline=$((SECONDS + startup_timeout))
until [[ "$(docker logs "$container" 2>&1)" == *"Started Application"* ]]; do
  if [ "$(docker inspect -f '{{.State.Running}}' "$container")" != true ] \
    || [ "$SECONDS" -ge "$deadline" ]; then
    docker logs --tail 30 "$container" >&2
    fail "le validateur n'a pas démarré"
  fi
  sleep 2
done

address="$(docker port "$container" 8080/tcp | head -n 1)"
validator check "$cache" "http://$address" "$@"
