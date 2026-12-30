"""CLI `dh-healthdcat` — export-file (Lot 2), validate et push-hdh (Lot 3),
verify-hdh (#309).

Ne prend plus aucune décision d'inclusion/exclusion : `pipeline.py` orchestre
lecture -> mapping -> validation SHACL -> décision et produit une séquence
d'outcomes typés (spec-feature-export-pipeline.md). Ce module se contente de
traduire chaque outcome en couleur de sortie, en compteur agrégé et en code de
sortie du processus."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

import typer
from rdflib import Graph

from dh_healthdcat import pipeline
from dh_healthdcat.emit.files import ExportFormat, FileReport, write_export
from dh_healthdcat.emit.storage import LocalFile, StorageError
from dh_healthdcat.model import HealthDataset, Severity, ValidationIssue, has_errors
from dh_healthdcat.reader import snapshot
from dh_healthdcat.reader.graph import ReadContext, from_env
from dh_healthdcat.reader.snapshot import SnapshotError, SnapshotRecorder
from dh_healthdcat.selection import TagMode, select_data_product_urns
from dh_healthdcat.validate.shacl import ShaclResult, validate_graph

if TYPE_CHECKING:
    from dh_healthdcat import verification
    from dh_healthdcat.config import Config, Resolved, S3Location
    from dh_healthdcat.emit.hdh_comparison import Difference
    from dh_healthdcat.emit.push_registry import PushRegistry

app = typer.Typer(add_completion=False, help="Exporteur DataHub -> HealthDCAT-AP")


def _echo_issues(issues: tuple[ValidationIssue, ...]) -> None:
    for issue in issues:
        color = typer.colors.RED if issue.severity is Severity.ERROR else typer.colors.YELLOW
        typer.secho(str(issue), fg=color, err=True)


def _echo_shacl_violation(dataset: HealthDataset, shacl: ShaclResult) -> None:
    if not shacl.conforms:
        typer.secho(
            f'DataProduct "{dataset.title}" : non conforme SHACL', fg=typer.colors.RED, err=True
        )
        typer.echo(shacl.report_text, err=True)


def _echo_unrecorded(outcome: pipeline.Unrecorded, *, registry: PushRegistry) -> None:
    """Jeu envoyé dont l'id n'est pas enregistré (#280) : le steward doit pouvoir
    l'ajouter lui-même à l'état de poussée."""

    title = outcome.dataset.title
    if outcome.action is pipeline.PushAction.CREATED:
        lines = [
            f'ÉCHEC "{title}" : créé au HDH sous l\'id {outcome.hdh_id}, mais {outcome.error}.',
            "Ce jeu ne sera pas renvoyé tant que cet id manque. Corrigez d'abord la cause, puis "
            "ajoutez l'id aux autres dans l'état de poussée :",
            registry.example_with(outcome.urn, outcome.hdh_id),
        ]
    else:
        lines = [
            f'ÉCHEC "{title}" ({outcome.urn}) : mis à jour au HDH sous l\'id {outcome.hdh_id}, '
            f"mais {outcome.error}."
        ]
    typer.secho("\n".join(lines), fg=typer.colors.RED, err=True)
    _echo_stopped(outcome.not_sent)


def _echo_stopped(not_sent: tuple[str, ...]) -> None:
    if not_sent:
        typer.secho(
            f"Envoi arrêté : {len(not_sent)} jeu(x) suivant(s) non traité(s).",
            fg=typer.colors.RED,
            err=True,
        )


def _echo_unconfirmed(outcome: pipeline.Unconfirmed, *, registry: PushRegistry) -> None:
    """Création non confirmée (#364) : ce que le steward doit vérifier, puis écrire."""

    lines = [
        f'NON ENVOYÉ "{outcome.dataset.title}" : sa création, notée le {outcome.since}, '
        "n'a pas été confirmée. Le jeu existe peut-être déjà : vérifiez dans le Catalogue, puis "
        f"corrigez l'état de poussée {registry.location}.",
        "S'il existe, ajoutez son id aux autres :",
        registry.example_with(outcome.urn, "<id du jeu dans le Catalogue>"),
        f'S\'il n\'existe pas, retirez "{outcome.urn}" de la section "unconfirmed".',
    ]
    typer.secho("\n".join(lines), fg=typer.colors.RED, err=True)


def _resolve_target_or_exit(
    *,
    cli_url: str | None,
    cli_profile: str | None,
    cli_config: Path | None,
    cli_api_key_env: str | None,
) -> Resolved:
    import os

    from dh_healthdcat import config as config_module

    try:
        return config_module.resolve_target(
            config=_load_config(cli_config),
            env=os.environ,
            cli_url=cli_url,
            cli_profile=cli_profile,
            cli_api_key_env=cli_api_key_env,
        )
    except config_module.ConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc


def _load_config(cli_config: Path | None) -> Config | None:
    """Fichier de configuration résolu (`--config` > `$HDH_CONFIG` > `./` >
    `~`), ou None. Lève `ConfigError`."""

    import os

    from dh_healthdcat import config as config_module

    config_path = config_module.find_config_file(
        explicit=cli_config, env=os.environ, cwd=Path.cwd(), home=Path.home()
    )
    return config_module.load_config(config_path) if config_path else None


def _resolve_base_uri_or_exit(
    *, cli_base_uri: str | None, cli_profile: str | None, cli_config: Path | None
) -> str:
    """URI de base (`--base-uri` > profil), résolue avant tout appel réseau ;
    absente ou invalide : erreur de configuration, code 2."""

    import os

    from dh_healthdcat import config as config_module

    try:
        return config_module.resolve_base_uri(
            config=_load_config(cli_config),
            env=os.environ,
            cli_base_uri=cli_base_uri,
            cli_profile=cli_profile,
        )
    except config_module.ConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc


def _check_server_version_or_exit(ctx: ReadContext, *, strict_version: bool) -> None:
    """Compare la version du serveur DataHub à la plage supportée (ADR-0004 §5) :
    avertit et continue, ou échoue avec `--strict-version`."""

    from dh_healthdcat import datahub_version

    message = datahub_version.check(ctx.server_info(), datahub_version.supported_range())
    if message is None:
        return
    if strict_version:
        typer.secho(f"{message} (--strict-version)", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    typer.secho(message, fg=typer.colors.YELLOW, err=True)


def _check_sp_prefix_or_exit(ctx: ReadContext) -> None:
    """Arrêt unique et explicite si l'instance n'a que des SP à l'ancien
    préfixe (ADR-0005 §2), plutôt qu'une anomalie par propriété manquante."""

    from dh_healthdcat import sp

    message = sp.legacy_prefix_error(ctx.property_definitions)
    if message is not None:
        typer.secho(message, fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)


def _select_or_exit(
    ctx: ReadContext,
    *,
    urn: list[str],
    domain: list[str],
    tag: list[str],
    tag_mode: str,
    exclude_tag: list[str],
) -> list[str]:
    try:
        selected = select_data_product_urns(
            ctx,
            urns=urn,
            domains=domain,
            tags=tag,
            tag_mode=cast(TagMode, tag_mode),
            exclude_tags=exclude_tag,
            on_warning=lambda m: typer.secho(m, fg=typer.colors.YELLOW, err=True),
        )
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc

    if not selected:
        typer.secho(
            "Aucun DataProduct ne correspond aux filtres.", fg=typer.colors.YELLOW, err=True
        )
        raise typer.Exit(code=1)

    return selected


@dataclass
class _ExportTally:
    """Bilan d'`export-file`, rempli au fil des outcomes puis des fichiers écrits."""

    excluded: int = 0
    invalid: bool = False  # au moins un jeu illisible, en erreur ou non conforme
    forceable: bool = False  # au moins un jeu exclu que `--no-strict` écrirait
    write_failed: bool = False


def _echo_and_keep(
    outcomes: Iterable[pipeline.Outcome], tally: _ExportTally
) -> Iterator[tuple[HealthDataset, Graph]]:
    """Affiche chaque outcome, et ne rend que les jeux à écrire."""

    for outcome in outcomes:
        if isinstance(outcome, pipeline.Unreadable):
            typer.secho(f"IGNORÉ {outcome.urn} : {outcome.reason}", fg=typer.colors.RED, err=True)
            tally.invalid = True
            tally.excluded += 1
            continue

        dataset = outcome.dataset
        _echo_issues(outcome.issues)
        if has_errors(outcome.issues) or not outcome.shacl.conforms:
            tally.invalid = True
        _echo_shacl_violation(dataset, outcome.shacl)

        if isinstance(outcome, pipeline.Rejected):
            tally.forceable = tally.forceable or outcome.writable
            hint = " (--no-strict pour forcer)" if outcome.writable else ""
            typer.secho(
                f'  -> "{dataset.title}" exclu de l\'export : erreurs ci-dessus{hint}',
                fg=typer.colors.YELLOW,
                err=True,
            )
            tally.excluded += 1
            continue

        yield dataset, outcome.graph


def _echo_files(
    reports: Iterable[FileReport], tally: _ExportTally, *, split: bool
) -> list[FileReport]:
    """Affiche chaque fichier, et rend ceux qui ont été écrits."""

    written: list[FileReport] = []
    for report in reports:
        if report.error is None:
            written.append(report)
            if split:
                typer.echo(f"  -> {report.path}")
            continue
        tally.write_failed = True
        tally.excluded += len(report.titles)
        subject = f'  -> "{report.titles[0]}" non écrit' if split else "Export non écrit"
        typer.secho(f"{subject} : {report.error}", fg=typer.colors.RED, err=True)
    return written


def _check_snapshot_options_or_exit(
    *,
    save_snapshot: Path | None,
    from_snapshot: Path | None,
    output: Path,
    selection: dict[str, list[str]],
) -> None:
    """`selection` : valeurs des options de sélection, par nom d'option."""

    message = None
    if from_snapshot is not None:
        given = [option for option, values in selection.items() if values]
        if given:
            message = (
                f"--from-snapshot refuse {', '.join(given)} : l'instantané contient déjà la "
                "sélection."
            )
        elif save_snapshot is not None:
            message = "--from-snapshot refuse --save-snapshot : rien n'est lu dans DataHub."
    path = from_snapshot or save_snapshot
    if message is None and path is not None and path.resolve() == output.resolve():
        message = f"--output et l'instantané désignent le même fichier : {output}."
    if message is not None:
        typer.secho(message, fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)


def _load_snapshot_or_exit(path: Path) -> tuple[ReadContext, list[str]]:
    try:
        return snapshot.load(path.read_bytes())
    except (OSError, SnapshotError) as exc:
        typer.secho(f"Instantané {path} refusé : {exc}.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc


def _save_snapshot(recorder: SnapshotRecorder, selected: list[str], path: Path) -> bool:
    """False si l'instantané n'a pas pu être écrit."""

    try:
        LocalFile(path).write(recorder.dump(selected))
    except (StorageError, SnapshotError) as exc:
        typer.secho(f"Instantané {path} non écrit : {exc}.", fg=typer.colors.RED, err=True)
        return False
    typer.echo(f"Instantané écrit : {path} (peut contenir des noms et des emails de contact)")
    return True


@app.command("export-file")
def export_file(
    output: Path = typer.Option(
        ..., "--output", "-o", help="Fichier ou dossier de sortie (voir --split-per-dataset)"
    ),
    urn: list[str] = typer.Option(
        [],
        "--urn",
        help=(
            "URN de DataProduct à exporter (répétable). Sans valeur : tout le "
            "catalogue. Prioritaire sur --domain/--tag/--exclude-tag."
        ),
    ),
    domain: list[str] = typer.Option(
        [], "--domain", help="Filtre par domaine (urn ou id, répétable)"
    ),
    tag: list[str] = typer.Option([], "--tag", help="Filtre par tag (urn ou nom, répétable)"),
    tag_mode: str = typer.Option(
        "any", "--tag-mode", help="any (au moins un des --tag, défaut) | all (tous les --tag)"
    ),
    exclude_tag: list[str] = typer.Option(
        [], "--exclude-tag", help="Exclut les DataProducts portant ce tag (urn ou nom, répétable)"
    ),
    fmt: ExportFormat = typer.Option(ExportFormat.TURTLE, "--format", help="Format RDF"),
    split_per_dataset: bool = typer.Option(
        False, "--split-per-dataset", help="Un fichier par DataProduct dans --output (dossier)"
    ),
    base_uri: str | None = typer.Option(
        None,
        "--base-uri",
        help="URI de base de l'adoptant (dct:identifier) ; sinon celle du profil",
    ),
    profile: str | None = typer.Option(
        None,
        "--profile",
        help="Profil du fichier de configuration qui porte base_uri (mêmes règles que push-hdh)",
    ),
    config: Path | None = typer.Option(
        None,
        "--config",
        help=(
            "Fichier de configuration "
            "(sinon $HDH_CONFIG, ./.dh-healthdcat.yml, ~/.dh-healthdcat.yml)"
        ),
    ),
    strict: bool = typer.Option(
        True,
        "--strict/--no-strict",
        help="Échoue si un jeu a une ERREUR SHACL (désactiver pour un export exploratoire)",
    ),
    strict_version: bool = typer.Option(
        False,
        "--strict-version",
        help="Échoue si le serveur DataHub est hors de la plage supportée ou non reconnu",
    ),
    save_snapshot: Path | None = typer.Option(
        None,
        "--save-snapshot",
        help=(
            "Enregistre aussi dans ce fichier JSON tout ce qui a été lu dans DataHub "
            "(peut contenir des noms et des emails de contact)"
        ),
    ),
    from_snapshot: Path | None = typer.Option(
        None,
        "--from-snapshot",
        help=(
            "Refait l'export depuis un fichier de --save-snapshot, sans DataHub. "
            "Exclut --urn/--domain/--tag/--exclude-tag."
        ),
    ),
) -> None:
    """Exporte le catalogue DataHub (DataProducts) en HealthDCAT-AP."""

    _check_snapshot_options_or_exit(
        save_snapshot=save_snapshot,
        from_snapshot=from_snapshot,
        output=output,
        selection={"--urn": urn, "--domain": domain, "--tag": tag, "--exclude-tag": exclude_tag},
    )
    resolved_base_uri = _resolve_base_uri_or_exit(
        cli_base_uri=base_uri, cli_profile=profile, cli_config=config
    )
    selected: list[str] | None = None
    recorder: SnapshotRecorder | None = None
    if from_snapshot is not None:
        ctx, selected = _load_snapshot_or_exit(from_snapshot)
    else:
        ctx = from_env()
        if save_snapshot is not None:
            recorder = SnapshotRecorder(ctx.source)
            ctx = ReadContext(source=recorder)  # avant toute lecture
    _check_server_version_or_exit(ctx, strict_version=strict_version)
    _check_sp_prefix_or_exit(ctx)
    if selected is None:
        selected = _select_or_exit(
            ctx, urn=urn, domain=domain, tag=tag, tag_mode=tag_mode, exclude_tag=exclude_tag
        )

    tally = _ExportTally()
    outcomes = pipeline.prepare(ctx, selected, base_uri=resolved_base_uri, strict=strict)
    reports = write_export(
        _echo_and_keep(outcomes, tally), output, fmt=fmt, split=split_per_dataset
    )
    snapshot_saved = True
    try:
        written = _echo_files(reports, tally, split=split_per_dataset)
    except SnapshotError as exc:  # il manque une lecture à l'instantané rejoué
        typer.secho(f"Export interrompu : {exc}.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    finally:
        # Même si l'export s'arrête sur une erreur : c'est elle qu'on voudra reproduire.
        if recorder is not None and save_snapshot is not None:
            snapshot_saved = _save_snapshot(recorder, selected, save_snapshot)

    suffix = f", {tally.excluded} exclu(s)" if tally.excluded else ""
    count = f"{sum(len(report.titles) for report in written)}/{len(selected)} jeu(x)"

    if split_per_dataset:
        typer.echo(f"{count} écrit(s) dans {output}{suffix}")
    elif written:
        typer.echo(f"Écrit : {output} ({written[0].triples} triplets, {count}{suffix})")
    elif not tally.write_failed:
        typer.secho(
            "Export non écrit : aucun DataProduct valide dans la sélection"
            + (" (--no-strict pour forcer)." if tally.forceable else "."),
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    if tally.write_failed or not snapshot_saved or (strict and tally.invalid):
        raise typer.Exit(code=1)


@app.command("properties")
def properties(
    output: Path = typer.Option(
        Path("structured-properties.yml"),
        "--output",
        help="Fichier à écrire, ou répertoire qui reçoit structured-properties.yml.",
    ),
) -> None:
    """Écrit les définitions des structured properties lues par l'exporteur.

    À appliquer avec `datahub properties upsert -f <fichier>` : l'exporteur
    n'écrit jamais dans DataHub (ADR-0005 §3)."""

    from dh_healthdcat import sp_definitions

    path = sp_definitions.write(output)
    count = len(sp_definitions.definitions())
    typer.secho(f"{count} définitions écrites dans {path}.", fg=typer.colors.GREEN)
    typer.echo(f"Appliquer avec : datahub properties upsert -f {path}")


@app.command("validate")
def validate(
    file: Path = typer.Argument(..., help="Fichier RDF à valider (Turtle, JSON-LD, N-Triples...)"),
    fmt: ExportFormat | None = typer.Option(
        None,
        "--format",
        help="Format RDF. Déduit de l'extension si omis.",
    ),
) -> None:
    """Valide un graphe RDF avec les règles officielles de HealthDCAT-AP Release 8.

    Sans DataHub, sans réseau et sans Docker. Chaque jeu est validé avec le profil de
    son dct:accessRights (PUBLIC, RESTRICTED ou NON_PUBLIC).

    Utile pour un fichier .ttl obtenu autrement qu'via `export-file` (édité à
    la main, produit par un autre outil, récupéré du HDH...)."""

    graph = Graph()
    try:
        # Sans format, rdflib le devine depuis l'extension.
        graph.parse(str(file), format=fmt.rdflib_name if fmt else None)
    except Exception as exc:
        typer.secho(f"Impossible de lire {file} : {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc

    result = validate_graph(graph)
    if result.conforms:
        typer.secho(result.report_text, fg=typer.colors.GREEN)
        typer.echo(f"{len(graph)} triplets lus.")
        return

    typer.secho("Non conforme :", fg=typer.colors.RED, err=True)
    typer.echo(result.report_text, err=True)
    raise typer.Exit(code=1)


def _resolve_state_location_or_exit(
    *, cli_state_file: str | None, cli_profile: str | None, cli_config: Path | None
) -> Path | S3Location:
    """Emplacement de l'état (`--state-file` > profil > fichier local) ; invalide : erreur
    de configuration, code 2."""

    import os

    from dh_healthdcat import config as config_module

    try:
        return config_module.resolve_state_location(
            config=_load_config(cli_config),
            env=os.environ,
            cli_state_file=cli_state_file,
            cli_profile=cli_profile,
        )
    except config_module.ConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc


def _open_registry_or_exit(
    location: Path | S3Location, *, instance: str, sending: bool = True
) -> PushRegistry:
    """`sending` : la commande envoie des jeux, qu'un état perdu ferait créer en double."""

    import os

    from dh_healthdcat.emit import push_registry
    from dh_healthdcat.emit.storage import state_storage

    try:
        return push_registry.PushRegistry.open(
            state_storage(location, env=os.environ), instance=instance
        )
    except push_registry.PushRegistryError as exc:
        if not sending:
            message = f"Aucun jeu vérifié : {exc}."
        elif isinstance(exc, push_registry.StateAccessError):
            message = (
                f"Aucun jeu envoyé : {exc}. Sans cet état, les jeux déjà envoyés seraient "
                "créés en double."
            )
        else:
            message = (
                f"Aucun jeu envoyé : {exc}. Corrigez ce fichier ou restaurez-en une copie : "
                "sans lui, les jeux déjà envoyés seraient créés en double."
            )
        typer.secho(message, fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc


def _echo_turtle_error(outcome: pipeline.Pushed | pipeline.Unrecorded) -> None:
    if outcome.turtle_error is not None:
        typer.secho(
            f'avertissement: "{outcome.dataset.title}" : Turtle envoyé non conservé, '
            f"{outcome.turtle_error}",
            fg=typer.colors.YELLOW,
            err=True,
        )


def _echo_push_failure(outcome: pipeline.PushFailure, *, registry: PushRegistry) -> None:
    title = outcome.dataset.title
    if isinstance(outcome, pipeline.Rejected):
        typer.secho(
            f'IGNORÉ "{title}" : invalide (voir les erreurs ci-dessus)',
            fg=typer.colors.RED,
            err=True,
        )
        if not outcome.shacl.conforms:
            typer.echo(outcome.shacl.report_text, err=True)
    elif isinstance(outcome, pipeline.PushFailed):
        typer.secho(f'ÉCHEC "{title}" : {outcome.error}', fg=typer.colors.RED, err=True)
        _echo_stopped(outcome.not_sent)
    elif isinstance(outcome, pipeline.Unconfirmed):
        _echo_unconfirmed(outcome, registry=registry)
    else:
        _echo_unrecorded(outcome, registry=registry)
        _echo_turtle_error(outcome)


def _echo_push_outcome(outcome: pipeline.PushOutcome, *, registry: PushRegistry) -> bool:
    """Affiche le résultat d'un jeu ; False si c'est un échec."""

    if isinstance(outcome, pipeline.Unreadable):
        typer.secho(f"IGNORÉ {outcome.urn} : {outcome.reason}", fg=typer.colors.RED, err=True)
        return False

    dataset = outcome.dataset
    _echo_issues(outcome.issues)

    if isinstance(outcome, pipeline.PushFailure):
        _echo_push_failure(outcome, registry=registry)
        return False

    if isinstance(outcome, pipeline.Planned):
        action = (
            f"PUT (mise à jour de {outcome.existing_id})"
            if outcome.existing_id
            else "POST (création)"
        )
        typer.echo(
            f'[dry-run] "{dataset.title}" -> {action} · {outcome.turtle_bytes} octets Turtle'
        )
        return True

    # pipeline.Pushed — story 10 : indiquer création vs mise à jour.
    action_label = "créé" if outcome.action is pipeline.PushAction.CREATED else "mis à jour"
    typer.echo(f'"{dataset.title}" -> {outcome.hdh_id} ({action_label})')
    _echo_turtle_error(outcome)
    return True


@app.command("push-hdh")
def push_hdh(
    hdh_url: str | None = typer.Option(
        None,
        "--hdh-url",
        help="Base URL du catalogue (prioritaire sur $HDH_URL et le profil sélectionné)",
    ),
    profile: str | None = typer.Option(
        None,
        "--profile",
        help=(
            "Profil déclaré dans le fichier de configuration "
            "(sinon $HDH_PROFILE, default_profile, ou l'unique profil)"
        ),
    ),
    config: Path | None = typer.Option(
        None,
        "--config",
        help=(
            "Fichier de configuration "
            "(sinon $HDH_CONFIG, ./.dh-healthdcat.yml, ~/.dh-healthdcat.yml)"
        ),
    ),
    api_key: str | None = typer.Option(
        None,
        "--api-key",
        help="Clé mdc_... (sinon lue depuis la variable résolue par --api-key-env)",
    ),
    api_key_env: str | None = typer.Option(
        None,
        "--api-key-env",
        help=(
            "Variable d'environnement portant la clé API (sinon celle du profil, sinon HDH_API_KEY)"
        ),
    ),
    urn: list[str] = typer.Option(
        [],
        "--urn",
        help=(
            "URN de DataProduct à pousser (répétable). Sans valeur : tout le "
            "catalogue. Prioritaire sur --domain/--tag/--exclude-tag."
        ),
    ),
    domain: list[str] = typer.Option(
        [], "--domain", help="Filtre par domaine (urn ou id, répétable)"
    ),
    tag: list[str] = typer.Option([], "--tag", help="Filtre par tag (urn ou nom, répétable)"),
    tag_mode: str = typer.Option(
        "any", "--tag-mode", help="any (au moins un des --tag, défaut) | all (tous les --tag)"
    ),
    exclude_tag: list[str] = typer.Option(
        [], "--exclude-tag", help="Exclut les DataProducts portant ce tag (urn ou nom, répétable)"
    ),
    base_uri: str | None = typer.Option(
        None,
        "--base-uri",
        help="URI de base de l'adoptant (dct:identifier) ; sinon celle du profil",
    ),
    state_file: str | None = typer.Option(
        None,
        "--state-file",
        help=(
            "Correspondance URN->id HDH : fichier local, ou dossier s3://bucket/prefixe "
            "(sinon state_file du profil, sinon .dh-healthdcat-state.json)"
        ),
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Valide et affiche ce qui serait envoyé, sans appel réseau d'écriture",
    ),
    strict_version: bool = typer.Option(
        False,
        "--strict-version",
        help="Échoue si le serveur DataHub est hors de la plage supportée ou non reconnu",
    ),
) -> None:
    """Pousse le catalogue DataHub (DataProducts) vers /ingest/datasets du HDH.

    Politique d'exclusion fixée à "strict" — voir `pipeline.push()` — sans
    `--no-strict` : ne jamais envoyer de données invalides au HDH est une
    propriété de sûreté, pas une préférence configurable."""

    import os

    from dh_healthdcat.emit.hdh_client import HdhClient
    from dh_healthdcat.hdh_catalog import HdhAuthError, HdhCatalogError

    resolved = _resolve_target_or_exit(
        cli_url=hdh_url, cli_profile=profile, cli_config=config, cli_api_key_env=api_key_env
    )
    resolved_base_uri = _resolve_base_uri_or_exit(
        cli_base_uri=base_uri, cli_profile=profile, cli_config=config
    )
    state_location = _resolve_state_location_or_exit(
        cli_state_file=state_file, cli_profile=profile, cli_config=config
    )

    resolved_key = api_key or os.environ.get(resolved.api_key_env)
    if not resolved_key:
        typer.secho(
            f"Aucune clé API : passez --api-key ou définissez ${resolved.api_key_env}.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    client = HdhClient(base_url=resolved.url, api_key=resolved_key)
    try:
        who = client.whoami()
    except HdhCatalogError as exc:
        reason = (
            "Clé API invalide ou rôle data-provider manquant"
            if isinstance(exc, HdhAuthError)
            else "Vérification de la clé API impossible"
        )
        typer.secho(f"{reason} : {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    profile_label = f" (profil {resolved.profile_name})" if resolved.profile_name else ""
    typer.echo(f"Connecté à {resolved.url}{profile_label} ({who}).")

    ctx = from_env()
    _check_server_version_or_exit(ctx, strict_version=strict_version)
    _check_sp_prefix_or_exit(ctx)
    selected = _select_or_exit(
        ctx, urn=urn, domain=domain, tag=tag, tag_mode=tag_mode, exclude_tag=exclude_tag
    )

    registry = _open_registry_or_exit(state_location, instance=resolved.url)
    any_failure = False

    for outcome in pipeline.push(
        ctx,
        selected,
        target=client,
        registry=registry,
        base_uri=resolved_base_uri,
        dry_run=dry_run,
    ):
        any_failure |= not _echo_push_outcome(outcome, registry=registry)

    if any_failure:
        raise typer.Exit(code=1)


def _echo_known_changes(changes: tuple[Difference, ...]) -> None:
    """Une ligne par propriété : un jeu à cent distributions perd cent fois la même."""

    by_property: dict[tuple[str, str], list[Difference]] = {}
    for change in changes:
        by_property.setdefault((change.kind, change.path), []).append(change)
    for first, *others in by_property.values():
        more = f" (et {len(others)} autre(s))" if others else ""
        typer.echo(f"  connu : {first}{more} — {first.reason}")


def _echo_verification(outcome: verification.Outcome) -> bool:
    """Affiche le résultat d'un jeu ; False si c'est un échec ou un écart."""

    from dh_healthdcat import verification

    if isinstance(outcome, verification.Unverifiable):
        typer.secho(
            f"avertissement: {outcome.urn} ({outcome.hdh_id}) : non vérifiable, aucun Turtle "
            "envoyé conservé. Le prochain push-hdh en gardera un.",
            fg=typer.colors.YELLOW,
            err=True,
        )
        return True
    if isinstance(outcome, verification.CheckFailed):
        typer.secho(
            f"ÉCHEC {outcome.urn} ({outcome.hdh_id}) : {outcome.error}",
            fg=typer.colors.RED,
            err=True,
        )
        return False

    unknown = outcome.unknown
    verdict = f"{len(unknown)} écart(s) avec le" if unknown else "conforme au"
    typer.echo(
        f'"{outcome.title or outcome.urn}" ({outcome.hdh_id}) : {verdict} Turtle envoyé, '
        f"{len(outcome.known)} changement(s) connu(s) du HDH"
    )
    for difference in unknown:
        typer.secho(f"  ÉCART : {difference}", fg=typer.colors.RED, err=True)
    _echo_known_changes(outcome.known)
    return not unknown


@app.command("verify-hdh")
def verify_hdh(
    hdh_url: str | None = typer.Option(
        None,
        "--hdh-url",
        help="Base URL du catalogue (prioritaire sur $HDH_URL et le profil sélectionné)",
    ),
    profile: str | None = typer.Option(
        None, "--profile", help="Profil du fichier de configuration (mêmes règles que push-hdh)"
    ),
    config: Path | None = typer.Option(
        None,
        "--config",
        help=(
            "Fichier de configuration "
            "(sinon $HDH_CONFIG, ./.dh-healthdcat.yml, ~/.dh-healthdcat.yml)"
        ),
    ),
    state_file: str | None = typer.Option(
        None,
        "--state-file",
        help="État de poussée de push-hdh : fichier local, ou dossier s3://bucket/prefixe",
    ),
) -> None:
    """Compare ce que le HDH a conservé au Turtle envoyé par push-hdh.

    N'écrit rien et ne lit pas DataHub. Code de sortie 1 si un jeu a un écart qui n'est pas
    un changement connu du HDH, ou ne peut pas être lu."""

    import os

    from dh_healthdcat import verification
    from dh_healthdcat.emit.hdh_client import HdhClient

    resolved = _resolve_target_or_exit(
        cli_url=hdh_url, cli_profile=profile, cli_config=config, cli_api_key_env=None
    )
    location = _resolve_state_location_or_exit(
        cli_state_file=state_file, cli_profile=profile, cli_config=config
    )
    registry = _open_registry_or_exit(location, instance=resolved.url, sending=False)
    if not registry.known_ids():
        # Pas un succès : l'URL ou l'emplacement de l'état est sans doute faux.
        typer.secho(
            f"Aucun jeu à vérifier : l'état de poussée {registry.location} n'en a aucun pour "
            f"{resolved.url}.",
            fg=typer.colors.YELLOW,
            err=True,
        )
        raise typer.Exit(code=1)

    client = HdhClient(base_url=resolved.url, api_key=os.environ.get(resolved.api_key_env, ""))
    results = [_echo_verification(outcome) for outcome in verification.verify(registry, client)]
    if not all(results):
        raise typer.Exit(code=1)


def main() -> None:
    app()


if __name__ == "__main__":  # pragma: no cover - point d'entrée process, pas de test en-process
    main()
