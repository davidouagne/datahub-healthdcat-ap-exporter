"""Résolution de l'instance du Catalogue de métadonnées —
docs/specs/feature-catalogue-instance-config.md.

Sépare strictement l'I/O (`find_config_file`, `load_config`) de la décision : une
fonction par commande, `resolve_export`, `resolve_push` et `resolve_verification`, rend tous
ses réglages en un seul appel. C'est ce qui rend la précédence
`--hdh-url` > `$HDH_URL` > profil testable sans réseau, sans fichier, sans
`monkeypatch` sur `os.environ` (REQ-007) — même contrainte que le reste du
dépôt (CONTRIBUTING.md, « Lancer les tests »). Elles reçoivent `config` et `env` déjà
construits ; c'est `cli.py` qui fait le pont vers le système de fichiers et
`os.environ` réels."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import yaml

from dh_healthdcat.reader.values import is_absolute_iri

DEFAULT_API_KEY_ENV = "HDH_API_KEY"
CONFIG_FILENAME = ".dh-healthdcat.yml"
DEFAULT_STATE_PATH = Path(".dh-healthdcat-state.json")

_DEFAULT_PORTS = {"http": 80, "https": 443}

# Clés d'un identifiant S3, une fois mises en minuscules sans séparateur (REQ-502).
_S3_CREDENTIAL_KEY = re.compile(
    r"(aws|s3)?(accesskey(id)?|secret(access)?key|(session|security)token)|(aws|s3)secret"
)
_S3_CREDENTIALS_HINT = (
    "n'est pas autorisé dans un fichier de configuration versionnable — définissez les variables "
    "d'environnement AWS_ACCESS_KEY_ID et AWS_SECRET_ACCESS_KEY à la place."
)


class ConfigError(Exception):
    """Erreur de configuration : le message porte le profil et/ou le fichier
    concernés, pour agir sans relire le code. Jamais un repli silencieux
    (REQ-004) — une `ConfigError` non attrapée doit interrompre le traitement
    avant tout appel réseau."""


class MissingApiKeyError(ConfigError):
    """Aucune clé API pour une commande qui en a besoin."""


@dataclass(frozen=True, slots=True)
class S3Location:
    """Dossier `s3://bucket/prefix`, sur AWS ou à l'adresse `endpoint_url`."""

    bucket: str
    prefix: str  # sans `/` aux extrémités ; vide pour la racine du bucket
    endpoint_url: str | None = None


@dataclass(frozen=True, slots=True)
class Profile:
    name: str
    url: str | None = None
    api_key_env: str | None = None
    base_uri: str | None = None
    state_file: Path | S3Location | None = None
    s3_endpoint_url: str | None = None


@dataclass(frozen=True, slots=True)
class Config:
    path: Path | None
    profiles: dict[str, Profile] = field(default_factory=dict)
    default_profile: str | None = None


@dataclass(frozen=True, slots=True)
class ExportSettings:
    base_uri: str


@dataclass(frozen=True, slots=True)
class PushSettings:
    url: str  # normalisée
    api_key: str = field(repr=False)
    base_uri: str
    state_location: Path | S3Location
    profile_name: str | None


@dataclass(frozen=True, slots=True)
class VerificationSettings:
    url: str  # normalisée
    state_location: Path | S3Location
    api_key: str | None = field(repr=False)


def normalize_url(raw: str) -> str:
    """Unique normalisation d'URL du dépôt (REQ-010) : alimente à la fois
    `HdhClient(base_url=...)` et la clé d'instance de `PushRegistry`, pour
    qu'ils ne puissent jamais diverger."""

    parts = urlsplit(raw.strip())
    scheme = parts.scheme.lower()
    hostname = (parts.hostname or "").lower()
    port = parts.port
    if port is not None and _DEFAULT_PORTS.get(scheme) == port:
        port = None
    netloc = hostname if port is None else f"{hostname}:{port}"
    path = parts.path.rstrip("/")
    return urlunsplit((scheme, netloc, path, "", ""))


def normalize_base_uri(raw: object) -> str:
    """URI de base : URI http(s) absolue, sans `/` final (les identifiants
    sont forgés en `<base>/dataset/<id>`), ni requête ni fragment, qui
    avaleraient cette suite. `ValueError` sinon."""

    if not isinstance(raw, str):
        raise ValueError(f"doit être une chaîne (reçu {raw!r}).")
    value = raw.strip()
    # `is_absolute_iri` d'abord : `urlsplit` lève sur `http://[x` et retire des caractères.
    parts = urlsplit(value) if is_absolute_iri(value) else None
    if parts is None or parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"doit être une URI http(s) absolue (reçu {raw!r}).")
    try:
        _ = parts.port
    except ValueError:
        raise ValueError(f"a un port invalide (reçu {raw!r}).") from None
    if "?" in value or "#" in value:
        raise ValueError(f"ne doit contenir ni `?` ni `#` (reçu {raw!r}).")
    return value.rstrip("/")


def _parse_state_location(raw: object) -> Path | S3Location:
    """Chemin local ou `s3://bucket/prefixe`. `ValueError` sinon ; le message ne reprend pas
    une URL, où un identifiant a pu être glissé."""

    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"doit être un chemin ou une URL s3://bucket/prefixe (reçu {raw!r}).")
    value = raw.strip()
    scheme, separator, rest = value.partition("://")
    if not separator:
        if value.lower().startswith("s3:"):
            raise ValueError(f"doit commencer par s3:// (reçu {raw!r}).")
        return Path(value)
    if "@" in rest:  # avant tout découpage : un secret AWS peut contenir `/`
        raise ValueError(f"contient un identifiant, ce qui {_S3_CREDENTIALS_HINT}")
    bucket, _, prefix = rest.partition("/")
    if scheme.lower() != "s3" or not bucket or re.search(r"[?#\s]", rest):
        raise ValueError(
            "doit être un chemin ou une URL s3://bucket/prefixe, sans espace, ni `?`, ni `#`."
        )
    return S3Location(bucket=bucket, prefix=prefix.strip("/"))


def _parse_s3_endpoint(raw: object) -> str:
    """Adresse http(s) d'un S3 hors AWS. `ValueError` sinon."""

    if isinstance(raw, str) and "@" in raw:
        raise ValueError(f"contient un identifiant, ce qui {_S3_CREDENTIALS_HINT}")
    if isinstance(raw, str) and re.search(r"[?#]", raw):  # sans la reprendre : voir ci-dessus
        raise ValueError("ne doit contenir ni `?` ni `#`.")
    return normalize_base_uri(raw)


def _keys(node: object) -> Iterator[str]:
    """Toutes les clés d'un document YAML, à toute profondeur."""

    if isinstance(node, dict):
        for key, value in node.items():
            yield str(key)
            yield from _keys(value)
    elif isinstance(node, list):
        for value in node:
            yield from _keys(value)


def _refuse_s3_credentials(raw: object, path: Path) -> None:
    for key in _keys(raw):
        if _S3_CREDENTIAL_KEY.fullmatch(re.sub(r"[-_ ]", "", key.lower())):
            raise ConfigError(f"`{key}` ({path}) {_S3_CREDENTIALS_HINT}")


def find_config_file(
    *, explicit: Path | None, env: Mapping[str, str], cwd: Path, home: Path
) -> Path | None:
    """Résout le chemin du fichier de configuration : `--config` (explicite)
    > `$HDH_CONFIG` > `<cwd>/.dh-healthdcat.yml` > `<home>/.dh-healthdcat.yml`
    — premier trouvé gagne, sans fusion (REQ-002).

    Un chemin explicite (option ou variable) introuvable est une erreur ;
    l'absence des deux chemins implicites ne l'est pas (renvoie None : aucune
    configuration ne s'applique)."""

    if explicit is not None:
        if not explicit.is_file():
            raise ConfigError(f"Fichier de configuration introuvable : {explicit}")
        return explicit

    env_path = env.get("HDH_CONFIG")
    if env_path:
        path = Path(env_path)
        if not path.is_file():
            raise ConfigError(f"Fichier de configuration introuvable (HDH_CONFIG) : {path}")
        return path

    cwd_path = cwd / CONFIG_FILENAME
    if cwd_path.is_file():
        return cwd_path

    home_path = home / CONFIG_FILENAME
    if home_path.is_file():
        return home_path

    return None


def _load_profile(name: str, raw_body: object, path: Path) -> Profile:
    body = raw_body or {}
    if not isinstance(body, dict):
        raise ConfigError(f"Profil {name!r} invalide ({path}) : attendu un mapping")
    if "api_key" in body:
        raise ConfigError(
            f"Profil {name!r} ({path}) : `api_key` en clair n'est pas autorisé dans un fichier "
            "de configuration versionnable — déclarez `api_key_env` (nom de variable "
            "d'environnement) à la place."
        )
    url = body.get("url")
    api_key_env = body.get("api_key_env")
    base_uri = body.get("base_uri")
    if url is not None and not isinstance(url, str):
        raise ConfigError(f"Profil {name!r} ({path}) : `url` doit être une chaîne (reçu {url!r}).")
    if api_key_env is not None and not isinstance(api_key_env, str):
        raise ConfigError(
            f"Profil {name!r} ({path}) : `api_key_env` doit être une chaîne (reçu {api_key_env!r})."
        )
    if base_uri is not None:
        try:
            base_uri = normalize_base_uri(base_uri)
        except ValueError as exc:
            raise ConfigError(f"Profil {name!r} ({path}) : `base_uri` {exc}") from None
    state_file = body.get("state_file")
    if "state_file" in body:  # présent mais vide : refusé, plutôt que pris pour le défaut
        try:
            state_file = _parse_state_location(state_file)
        except ValueError as exc:
            raise ConfigError(f"Profil {name!r} ({path}) : `state_file` {exc}") from None
        if isinstance(state_file, Path):  # aucun shell n'a développé `~`
            state_file = state_file.expanduser()
    s3_endpoint_url = body.get("s3_endpoint_url")
    if "s3_endpoint_url" in body:
        try:
            s3_endpoint_url = _parse_s3_endpoint(s3_endpoint_url)
        except ValueError as exc:
            raise ConfigError(f"Profil {name!r} ({path}) : `s3_endpoint_url` {exc}") from None
    return Profile(
        name=name,
        url=url,
        api_key_env=api_key_env,
        base_uri=base_uri,
        state_file=state_file,
        s3_endpoint_url=s3_endpoint_url,
    )


def load_config(path: Path) -> Config:
    """Charge et valide le fichier YAML de configuration."""

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Fichier de configuration invalide ({path}) : {exc}") from exc

    raw = raw or {}
    if not isinstance(raw, dict):
        raise ConfigError(
            f"Fichier de configuration invalide ({path}) : attendu un mapping en racine"
        )

    _refuse_s3_credentials(raw, path)

    raw_profiles = raw.get("profiles") or {}
    if not isinstance(raw_profiles, dict):
        raise ConfigError(
            f"Fichier de configuration invalide ({path}) : `profiles` doit être un mapping"
        )

    profiles = {name: _load_profile(name, body, path) for name, body in raw_profiles.items()}

    default_profile = raw.get("default_profile")
    if default_profile is not None and default_profile not in profiles:
        known = ", ".join(sorted(profiles)) or "aucun"
        raise ConfigError(
            f"`default_profile: {default_profile}` ({path}) ne correspond à "
            f"aucun profil déclaré ({known})."
        )

    return Config(path=path, profiles=profiles, default_profile=default_profile)


def select_profile(
    *, config: Config | None, env: Mapping[str, str], cli_profile: str | None
) -> Profile | None:
    """Profil retenu : `--profile` > `$HDH_PROFILE` > `default_profile` >
    l'unique profil déclaré ; None si aucun ne s'applique."""

    config = config or Config(path=None)
    profile_name = cli_profile or env.get("HDH_PROFILE") or config.default_profile
    if profile_name is None and len(config.profiles) == 1:
        (profile_name,) = config.profiles
    if profile_name is None:
        return None
    profile = config.profiles.get(profile_name)
    if profile is None:
        known = ", ".join(sorted(config.profiles)) or "aucun"
        location = f" ({config.path})" if config.path else ""
        raise ConfigError(
            f"Profil {profile_name!r} inconnu{location} — profils déclarés : {known}."
        )
    return profile


def _base_uri(profile: Profile | None, cli_base_uri: str | None) -> str:
    """URI de base (ADR-0005 §4) : `--base-uri` > `base_uri` du profil. Jamais de valeur
    par défaut (REQ-004)."""

    if cli_base_uri is not None:
        try:
            return normalize_base_uri(cli_base_uri)
        except ValueError as exc:
            raise ConfigError(f"--base-uri {exc}") from None

    if profile is not None and profile.base_uri is not None:
        return profile.base_uri
    where = f"le profil {profile.name!r}" if profile else "un profil du fichier de configuration"
    raise ConfigError(
        "Aucune URI de base : passez --base-uri https://votre-domaine.example, ou déclarez "
        f"`base_uri` dans {where} (voir README, « Configuration de l'instance »)."
    )


def _state_location(profile: Profile | None, cli_state_file: str | None) -> Path | S3Location:
    """Emplacement de l'état de poussée (#307) : `--state-file` > `state_file` du profil
    > fichier local par défaut. L'adresse d'un S3 hors AWS vient toujours du profil."""

    location = profile.state_file if profile else None
    if cli_state_file is not None:
        try:
            location = _parse_state_location(cli_state_file)
        except ValueError as exc:
            raise ConfigError(f"--state-file {exc}") from None
    if isinstance(location, S3Location) and profile is not None:
        return replace(location, endpoint_url=profile.s3_endpoint_url)
    return location or DEFAULT_STATE_PATH


def _hdh_url(profile: Profile | None, env: Mapping[str, str], cli_url: str | None) -> str:
    """URL du HDH, normalisée : `--hdh-url` > `$HDH_URL` > `url` du profil (REQ-001)."""

    raw_url = cli_url or env.get("HDH_URL") or (profile.url if profile else None)
    if not raw_url:
        raise ConfigError(
            "Aucune URL de catalogue : passez --hdh-url, définissez $HDH_URL, ou déclarez `url` "
            "dans le profil sélectionné."
        )
    return normalize_url(raw_url)


def _api_key_env(profile: Profile | None, cli_api_key_env: str | None = None) -> str:
    """Variable d'environnement de la clé : `--api-key-env` > `api_key_env` du profil
    > `HDH_API_KEY`."""

    return cli_api_key_env or (profile.api_key_env if profile else None) or DEFAULT_API_KEY_ENV


def resolve_export(
    *,
    config: Config | None,
    env: Mapping[str, str],
    cli_profile: str | None,
    cli_base_uri: str | None,
) -> ExportSettings:
    """Réglages d'`export-file`. Comme `resolve_push` et `resolve_verification`, fonction
    pure (REQ-007) : `config` et `env` sont injectés. Chaque champ se résout indépendamment
    (REQ-005), et la première erreur arrête tout."""

    profile = None
    if cli_base_uri is None:
        profile = select_profile(config=config, env=env, cli_profile=cli_profile)
    return ExportSettings(base_uri=_base_uri(profile, cli_base_uri))


def resolve_push(
    *,
    config: Config | None,
    env: Mapping[str, str],
    cli_profile: str | None,
    cli_url: str | None,
    cli_base_uri: str | None,
    cli_state_file: str | None,
    cli_api_key: str | None,
    cli_api_key_env: str | None,
) -> PushSettings:
    """Réglages de `push-hdh`, dans l'ordre où leurs erreurs sont annoncées."""

    profile = select_profile(config=config, env=env, cli_profile=cli_profile)
    url = _hdh_url(profile, env, cli_url)
    base_uri = _base_uri(profile, cli_base_uri)
    state_location = _state_location(profile, cli_state_file)
    api_key_env = _api_key_env(profile, cli_api_key_env)
    api_key = cli_api_key or env.get(api_key_env)
    if not api_key:
        raise MissingApiKeyError(f"Aucune clé API : passez --api-key ou définissez ${api_key_env}.")
    return PushSettings(
        url=url,
        api_key=api_key,
        base_uri=base_uri,
        state_location=state_location,
        profile_name=profile.name if profile else None,
    )


def resolve_verification(
    *,
    config: Config | None,
    env: Mapping[str, str],
    cli_profile: str | None,
    cli_url: str | None,
    cli_state_file: str | None,
) -> VerificationSettings:
    """Réglages de `verify-hdh`, qui se passe de clé."""

    profile = select_profile(config=config, env=env, cli_profile=cli_profile)
    return VerificationSettings(
        url=_hdh_url(profile, env, cli_url),
        state_location=_state_location(profile, cli_state_file),
        api_key=env.get(_api_key_env(profile)) or None,
    )
