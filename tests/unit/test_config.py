"""Résolution de l'instance du Catalogue de métadonnées (config.py) —
docs/specs/feature-catalogue-instance-config.md.

Trois couches testées séparément, comme selection.py sépare filtre pur et
appel réseau :

1. `normalize_url` — fonction pure, l'unique normalisation du dépôt (REQ-010).
2. `find_config_file`/`load_config` — I/O sur `tmp_path`, jamais sur le
   répertoire courant ou le home réels du poste qui exécute la suite.
3. `resolve_export`, `resolve_push`, `resolve_verification` — fonctions pures
   (REQ-007) : `env` est toujours injecté en dict, jamais lu depuis
   `os.environ` réel, donc aucun `monkeypatch` requis nulle part dans ce
   fichier."""

from __future__ import annotations

from pathlib import Path

import pytest

from dh_healthdcat.config import (
    DEFAULT_API_KEY_ENV,
    Config,
    ConfigError,
    Profile,
    PushSettings,
    S3Location,
    find_config_file,
    load_config,
    normalize_url,
    resolve_export,
    resolve_push,
    resolve_verification,
)


class TestNormalizeUrl:
    def test_lowercases_scheme_and_host(self):
        assert normalize_url("HTTPS://Exemple.FR") == "https://exemple.fr"

    def test_strips_default_https_port(self):
        assert normalize_url("https://Exemple.fr:443/api/") == "https://exemple.fr/api"

    def test_strips_default_http_port(self):
        assert normalize_url("http://exemple.fr:80") == "http://exemple.fr"

    def test_keeps_non_default_port(self):
        assert normalize_url("https://exemple.fr:8443") == "https://exemple.fr:8443"

    def test_strips_trailing_slash_without_path(self):
        assert normalize_url("https://exemple.fr/") == "https://exemple.fr"

    def test_strips_multiple_trailing_slashes(self):
        assert normalize_url("https://exemple.fr/api//") == "https://exemple.fr/api"


class TestFindConfigFile:
    def test_explicit_path_used_when_present(self, tmp_path):
        explicit = tmp_path / "custom.yml"
        explicit.write_text("profiles: {}\n", encoding="utf-8")

        found = find_config_file(
            explicit=explicit, env={}, cwd=tmp_path / "cwd", home=tmp_path / "home"
        )

        assert found == explicit

    def test_explicit_path_missing_raises(self, tmp_path):
        with pytest.raises(ConfigError, match="introuvable"):
            find_config_file(explicit=tmp_path / "absent.yml", env={}, cwd=tmp_path, home=tmp_path)

    def test_explicit_path_pointing_at_a_directory_raises(self, tmp_path):
        directory = tmp_path / "not-a-file"
        directory.mkdir()

        with pytest.raises(ConfigError, match="introuvable"):
            find_config_file(explicit=directory, env={}, cwd=tmp_path, home=tmp_path)

    def test_env_path_used_when_present(self, tmp_path):
        env_path = tmp_path / "from-env.yml"
        env_path.write_text("profiles: {}\n", encoding="utf-8")

        found = find_config_file(
            explicit=None, env={"HDH_CONFIG": str(env_path)}, cwd=tmp_path, home=tmp_path
        )

        assert found == env_path

    def test_env_path_missing_raises(self, tmp_path):
        with pytest.raises(ConfigError, match="HDH_CONFIG"):
            find_config_file(
                explicit=None,
                env={"HDH_CONFIG": str(tmp_path / "absent.yml")},
                cwd=tmp_path,
                home=tmp_path,
            )

    def test_cwd_wins_over_home_no_merge(self, tmp_path):
        cwd = tmp_path / "cwd"
        home = tmp_path / "home"
        cwd.mkdir()
        home.mkdir()
        (cwd / ".dh-healthdcat.yml").write_text("profiles: {}\n", encoding="utf-8")
        (home / ".dh-healthdcat.yml").write_text("profiles: {}\n", encoding="utf-8")

        found = find_config_file(explicit=None, env={}, cwd=cwd, home=home)

        assert found == cwd / ".dh-healthdcat.yml"

    def test_home_used_when_cwd_absent(self, tmp_path):
        cwd = tmp_path / "cwd"
        home = tmp_path / "home"
        cwd.mkdir()
        home.mkdir()
        (home / ".dh-healthdcat.yml").write_text("profiles: {}\n", encoding="utf-8")

        found = find_config_file(explicit=None, env={}, cwd=cwd, home=home)

        assert found == home / ".dh-healthdcat.yml"

    def test_returns_none_when_neither_exists(self, tmp_path):
        cwd = tmp_path / "cwd"
        home = tmp_path / "home"
        cwd.mkdir()
        home.mkdir()

        assert find_config_file(explicit=None, env={}, cwd=cwd, home=home) is None


class TestLoadConfig:
    def test_loads_profiles_and_default(self, tmp_path):
        path = tmp_path / "config.yml"
        path.write_text(
            "default_profile: dev\n"
            "profiles:\n"
            "  dev:\n"
            "    url: https://dev.test\n"
            "    api_key_env: DEV_KEY\n"
            "  prod:\n"
            "    url: https://prod.test\n",
            encoding="utf-8",
        )

        config = load_config(path)

        assert config.path == path
        assert config.default_profile == "dev"
        assert config.profiles["dev"] == Profile(
            name="dev", url="https://dev.test", api_key_env="DEV_KEY"
        )
        assert config.profiles["prod"] == Profile(
            name="prod", url="https://prod.test", api_key_env=None
        )

    def test_empty_file_yields_no_profiles(self, tmp_path):
        path = tmp_path / "config.yml"
        path.write_text("", encoding="utf-8")

        config = load_config(path)

        assert config.profiles == {}
        assert config.default_profile is None

    def test_rejects_literal_api_key(self, tmp_path):
        path = tmp_path / "config.yml"
        path.write_text(
            "profiles:\n  prod:\n    url: https://prod.test\n    api_key: mdc_secret\n",
            encoding="utf-8",
        )

        with pytest.raises(ConfigError, match="prod") as excinfo:
            load_config(path)

        assert "api_key_env" in str(excinfo.value)
        assert str(path) in str(excinfo.value)

    def test_rejects_unknown_default_profile(self, tmp_path):
        path = tmp_path / "config.yml"
        path.write_text(
            "default_profile: preprod\nprofiles:\n  dev:\n    url: https://dev.test\n",
            encoding="utf-8",
        )

        with pytest.raises(ConfigError, match="preprod"):
            load_config(path)

    def test_malformed_yaml_raises(self, tmp_path):
        path = tmp_path / "config.yml"
        path.write_text("profiles: [this is not a mapping\n", encoding="utf-8")

        with pytest.raises(ConfigError):
            load_config(path)

    def test_rejects_non_string_url(self, tmp_path):
        """Un `url:` non quoté que YAML interprète comme un nombre (ex. un
        port oublié) doit être une erreur explicite, pas un crash de
        `normalize_url` en aval."""

        path = tmp_path / "config.yml"
        path.write_text("profiles:\n  prod:\n    url: 8443\n", encoding="utf-8")

        with pytest.raises(ConfigError, match="prod"):
            load_config(path)

    def test_rejects_non_string_api_key_env(self, tmp_path):
        path = tmp_path / "config.yml"
        path.write_text(
            "profiles:\n  prod:\n    url: https://prod.test\n    api_key_env: 123\n",
            encoding="utf-8",
        )

        with pytest.raises(ConfigError, match="prod"):
            load_config(path)


API_KEYS = {
    "CLI_KEY": "clé de CLI_KEY",
    "PROFILE_KEY": "clé de PROFILE_KEY",
    DEFAULT_API_KEY_ENV: "clé par défaut",
}


def _push(*, config: Config | None, env: dict[str, str], **options: str | None) -> PushSettings:
    """`resolve_push`, où un test ne donne que les options qu'il vise."""

    given = dict.fromkeys(("cli_url", "cli_profile", "cli_state_file", "cli_api_key_env"))
    given |= {"cli_base_uri": "https://example.org", "cli_api_key": "mdc_x"}
    return resolve_push(config=config, env=env, **{**given, **options})


class TestResolvePush:
    def test_cli_url_wins_over_env_and_profile(self):
        config = Config(
            path=None, profiles={"prod": Profile(name="prod", url="https://profile.test")}
        )

        resolved = _push(
            config=config,
            env={"HDH_URL": "https://env.test"},
            cli_url="https://cli.test",
            cli_profile="prod",
            cli_api_key_env=None,
        )

        assert resolved.url == "https://cli.test"

    def test_env_url_wins_over_profile(self):
        config = Config(
            path=None, profiles={"prod": Profile(name="prod", url="https://profile.test")}
        )

        resolved = _push(
            config=config,
            env={"HDH_URL": "https://env.test"},
            cli_url=None,
            cli_profile="prod",
            cli_api_key_env=None,
        )

        assert resolved.url == "https://env.test"

    def test_profile_url_used_when_no_override(self):
        config = Config(
            path=None, profiles={"prod": Profile(name="prod", url="https://profile.test")}
        )

        resolved = _push(
            config=config, env={}, cli_url=None, cli_profile="prod", cli_api_key_env=None
        )

        assert resolved.url == "https://profile.test"
        assert resolved.profile_name == "prod"

    def test_url_is_normalized(self):
        config = Config(
            path=None, profiles={"prod": Profile(name="prod", url="https://Profile.test:443/")}
        )

        resolved = _push(
            config=config, env={}, cli_url=None, cli_profile="prod", cli_api_key_env=None
        )

        assert resolved.url == "https://profile.test"

    def test_no_url_anywhere_raises(self):
        with pytest.raises(ConfigError, match="URL"):
            _push(config=None, env={}, cli_url=None, cli_profile=None, cli_api_key_env=None)

    def test_unknown_profile_raises_listing_known_profiles(self):
        config = Config(
            path=None,
            profiles={
                "dev": Profile(name="dev", url="https://dev.test"),
                "prod": Profile(name="prod", url="https://prod.test"),
            },
        )

        with pytest.raises(ConfigError, match="dev") as excinfo:
            _push(config=config, env={}, cli_url=None, cli_profile="preprd", cli_api_key_env=None)

        assert "prod" in str(excinfo.value)

    def test_unknown_profile_raises_even_when_cli_url_given(self):
        """REQ-004 : un nom de profil inconnu est toujours une erreur, jamais
        un repli — même si l'URL est par ailleurs disponible autrement."""

        config = Config(path=None, profiles={"dev": Profile(name="dev", url="https://dev.test")})

        with pytest.raises(ConfigError, match="preprd"):
            _push(
                config=config,
                env={},
                cli_url="https://cli.test",
                cli_profile="preprd",
                cli_api_key_env=None,
            )

    def test_sole_profile_used_when_no_selection(self):
        config = Config(path=None, profiles={"only": Profile(name="only", url="https://only.test")})

        resolved = _push(
            config=config, env={}, cli_url=None, cli_profile=None, cli_api_key_env=None
        )

        assert resolved.profile_name == "only"
        assert resolved.url == "https://only.test"

    def test_no_profile_selected_when_several_exist_and_url_given(self):
        config = Config(
            path=None,
            profiles={
                "dev": Profile(name="dev", url="https://dev.test"),
                "prod": Profile(name="prod", url="https://prod.test"),
            },
        )

        resolved = _push(
            config=config,
            env={},
            cli_url="https://cli.test",
            cli_profile=None,
            cli_api_key_env=None,
        )

        assert resolved.profile_name is None
        assert resolved.url == "https://cli.test"

    def test_default_profile_used_over_sole_profile_rule(self):
        config = Config(
            path=None,
            profiles={
                "dev": Profile(name="dev", url="https://dev.test"),
                "prod": Profile(name="prod", url="https://prod.test"),
            },
            default_profile="prod",
        )

        resolved = _push(
            config=config, env={}, cli_url=None, cli_profile=None, cli_api_key_env=None
        )

        assert resolved.profile_name == "prod"

    def test_cli_profile_wins_over_env_profile_and_default(self):
        config = Config(
            path=None,
            profiles={
                "dev": Profile(name="dev", url="https://dev.test"),
                "prod": Profile(name="prod", url="https://prod.test"),
            },
            default_profile="prod",
        )

        resolved = _push(
            config=config,
            env={"HDH_PROFILE": "prod"},
            cli_url=None,
            cli_profile="dev",
            cli_api_key_env=None,
        )

        assert resolved.profile_name == "dev"

    def test_cli_api_key_env_wins_over_profile_and_default(self):
        config = Config(
            path=None,
            profiles={
                "prod": Profile(name="prod", url="https://prod.test", api_key_env="PROFILE_KEY")
            },
        )

        resolved = _push(
            config=config,
            env=API_KEYS,
            cli_api_key=None,
            cli_url=None,
            cli_profile="prod",
            cli_api_key_env="CLI_KEY",
        )

        assert resolved.api_key == "clé de CLI_KEY"

    def test_profile_api_key_env_used_when_no_cli_override(self):
        config = Config(
            path=None,
            profiles={
                "prod": Profile(name="prod", url="https://prod.test", api_key_env="PROFILE_KEY")
            },
        )

        resolved = _push(
            config=config,
            env=API_KEYS,
            cli_api_key=None,
            cli_url=None,
            cli_profile="prod",
            cli_api_key_env=None,
        )

        assert resolved.api_key == "clé de PROFILE_KEY"

    def test_default_api_key_env_when_nothing_declared(self):
        resolved = _push(
            config=None,
            env=API_KEYS,
            cli_api_key=None,
            cli_url="https://cli.test",
            cli_profile=None,
            cli_api_key_env=None,
        )

        assert resolved.api_key == "clé par défaut"

    def test_resolution_is_field_by_field_not_source_by_source(self):
        """REQ-005 : --profile prod --api-key-env K prend l'URL du profil et
        la variable de clé donnée en ligne de commande, jamais l'un ou
        l'autre en bloc."""

        config = Config(
            path=None,
            profiles={
                "prod": Profile(name="prod", url="https://prod.test", api_key_env="PROFILE_KEY")
            },
        )

        resolved = _push(
            config=config,
            env=API_KEYS,
            cli_api_key=None,
            cli_url=None,
            cli_profile="prod",
            cli_api_key_env="CLI_KEY",
        )

        assert resolved.url == "https://prod.test"
        assert resolved.api_key == "clé de CLI_KEY"

    def test_empty_api_key_option_falls_back_to_the_environment(self):
        resolved = _push(config=None, env=API_KEYS, cli_url="https://cli.test", cli_api_key="")

        assert resolved.api_key == "clé par défaut"


class TestApiKeyIsNeverShown:
    def test_push_settings(self):
        settings = _push(config=None, env={}, cli_url="https://hdh.test", cli_api_key="mdc_SECRET")

        assert settings.api_key == "mdc_SECRET"
        assert "SECRET" not in repr(settings)

    def test_verification_settings(self):
        settings = resolve_verification(
            config=None,
            env={DEFAULT_API_KEY_ENV: "mdc_SECRET"},
            cli_profile=None,
            cli_url="https://hdh.test",
            cli_state_file=None,
        )

        assert settings.api_key == "mdc_SECRET"
        assert "SECRET" not in repr(settings)


class TestResolveExport:
    """URI de base (ADR-0005 §4) : `--base-uri` > `base_uri` du profil
    sélectionné, jamais de défaut. Mêmes règles de sélection de profil que
    `resolve_push`."""

    def _config(self, **profiles: str | None) -> Config:
        return Config(
            path=None,
            profiles={name: Profile(name=name, base_uri=uri) for name, uri in profiles.items()},
        )

    def test_profile_base_uri_is_used(self):
        config = self._config(prod="https://data.exemple.fr")

        assert (
            resolve_export(config=config, env={}, cli_base_uri=None, cli_profile=None).base_uri
            == "https://data.exemple.fr"
        )

    def test_option_wins_over_profile_and_is_normalized(self):
        config = self._config(prod="https://data.exemple.fr")

        assert (
            resolve_export(
                config=config, env={}, cli_base_uri="https://autre.fr/", cli_profile="prod"
            ).base_uri
            == "https://autre.fr"
        )

    def test_profile_is_selected_like_resolve_push(self):
        config = self._config(dev="https://dev.fr", prod="https://prod.fr")

        assert (
            resolve_export(
                config=config, env={"HDH_PROFILE": "prod"}, cli_base_uri=None, cli_profile=None
            ).base_uri
            == "https://prod.fr"
        )

    def test_nothing_declared_says_how_to_declare_it(self):
        with pytest.raises(ConfigError, match="--base-uri") as exc:
            resolve_export(config=None, env={}, cli_base_uri=None, cli_profile=None)

        assert "base_uri" in str(exc.value)

    def test_selected_profile_without_base_uri_is_named(self):
        config = self._config(prod=None)

        with pytest.raises(ConfigError, match="profil 'prod'"):
            resolve_export(config=config, env={}, cli_base_uri=None, cli_profile=None)

    def test_relative_option_is_rejected(self):
        with pytest.raises(ConfigError, match="--base-uri doit être une URI http"):
            resolve_export(config=None, env={}, cli_base_uri="exemple.fr", cli_profile=None)

    @pytest.mark.parametrize("value", ["https://exa mple.org", "https://x.org/a b", "http://[x"])
    def test_invalid_iri_is_rejected(self, value):
        with pytest.raises(ConfigError, match="--base-uri doit être une URI http"):
            resolve_export(config=None, env={}, cli_base_uri=value, cli_profile=None)

    def test_invalid_port_is_rejected(self):
        with pytest.raises(ConfigError, match="--base-uri a un port invalide"):
            resolve_export(config=None, env={}, cli_base_uri="https://x.org:abc", cli_profile=None)

    @pytest.mark.parametrize("value", ["https://x.org/#c", "https://x.org/?a=b", "https://x.org/#"])
    def test_query_or_fragment_is_rejected(self, value):
        with pytest.raises(ConfigError, match=r"--base-uri .*`\?` ni `#`"):
            resolve_export(config=None, env={}, cli_base_uri=value, cli_profile=None)

    def test_profile_base_uri_is_validated_at_load(self, tmp_path):
        path = tmp_path / "config.yml"
        path.write_text("profiles:\n  prod:\n    base_uri: data.exemple.fr\n", encoding="utf-8")

        with pytest.raises(ConfigError, match=r"Profil 'prod'.*`base_uri` doit être une URI http"):
            load_config(path)

    def test_profile_base_uri_is_loaded_without_trailing_slash(self, tmp_path):
        path = tmp_path / "config.yml"
        path.write_text(
            "profiles:\n  prod:\n    base_uri: https://data.exemple.fr/\n", encoding="utf-8"
        )

        assert load_config(path).profiles["prod"].base_uri == "https://data.exemple.fr"


class TestStateLocation:
    """Emplacement de l'état de poussée (#307, REQ-501/502)."""

    def _config(self, tmp_path, body: str) -> Config:
        path = tmp_path / "config.yml"
        path.write_text(f"profiles:\n  prod:\n{body}", encoding="utf-8")
        return load_config(path)

    def _resolve(self, config: Config | None, cli_state_file: str | None = None):
        return resolve_verification(
            config=config,
            env={},
            cli_profile=None,
            cli_url="https://hdh.test",
            cli_state_file=cli_state_file,
        ).state_location

    def test_default_is_the_local_file(self):
        assert self._resolve(None) == Path(".dh-healthdcat-state.json")

    def test_s3_url_of_the_option_uses_the_endpoint_of_the_profile(self, tmp_path):
        config = self._config(tmp_path, "    s3_endpoint_url: https://s3.exemple.fr/\n")

        assert self._resolve(config, "s3://etats/a/b/") == S3Location(
            bucket="etats", prefix="a/b", endpoint_url="https://s3.exemple.fr"
        )

    def test_home_shortcut_is_expanded_in_the_profile(self, tmp_path):
        config = self._config(tmp_path, "    state_file: ~/etat.json\n")

        assert self._resolve(config) == Path.home() / "etat.json"

    @pytest.mark.parametrize(
        "location", ["", "s3://", "s3:///cle", "s3:/etats/a", "gs://etats/a", "s3://etats/a?b=c"]
    )
    def test_unusable_location_is_refused(self, location):
        with pytest.raises(ConfigError, match="--state-file"):
            self._resolve(None, location)

    @pytest.mark.parametrize(
        "line",
        [
            "aws_access_key_id: SECRET",
            "AWS_SECRET_ACCESS_KEY: SECRET",
            "aws-session-token: SECRET",
            "s3_secret_key: SECRET",
            "s3: {access_key: SECRET}",
            "secretAccessKey: SECRET",
            "aws_secret: SECRET",
            "state_file: s3://CLE:abc/SECRET@etats/a",  # un secret AWS peut contenir `/`
            "state_file: s3://CLE:SECRET@etats/a",
            "s3_endpoint_url: https://CLE:SECRET@s3.exemple.fr",
        ],
    )
    def test_file_with_s3_credentials_is_refused_without_showing_them(self, tmp_path, line):
        with pytest.raises(ConfigError, match="AWS_ACCESS_KEY_ID") as error:
            self._config(tmp_path, f"    {line}\n")

        assert "SECRET" not in str(error.value).replace("AWS_SECRET_ACCESS_KEY", "")
        assert str(tmp_path / "config.yml") in str(error.value)

    def test_s3_credentials_outside_a_profile_are_refused(self, tmp_path):
        path = tmp_path / "config.yml"
        path.write_text("aws_access_key_id: SECRET\nprofiles: {}\n", encoding="utf-8")

        with pytest.raises(ConfigError, match="AWS_ACCESS_KEY_ID"):
            load_config(path)

    @pytest.mark.parametrize(
        "line",
        [
            "state_file: 3",
            "state_file:",  # vide : sans doute un oubli, pas un choix du fichier local
            "s3_endpoint_url:",
            "s3_endpoint_url: s3.exemple.fr",
            "state_file: s3://etats/a?cle=SECRET",
            "s3_endpoint_url: https://s3.exemple.fr/?cle=SECRET",
        ],
    )
    def test_malformed_value_names_the_profile(self, tmp_path, line):
        with pytest.raises(ConfigError, match="prod") as error:
            self._config(tmp_path, f"    {line}\n")

        assert "SECRET" not in str(error.value)
