"""Pipeline unifié : lecture -> mapping -> rapport d'issues -> contrat de sortie ->
validation SHACL -> décision. Seam unique traversé par `export-file`, `push-hdh` et les
tests (docs/specs/feature-export-pipeline.md) — `cli.py` ne fait plus que
traduire les outcomes produits ici en présentation terminal.

`prepare()` produit une séquence d'outcomes typés, un par DataProduct
sélectionné :

- `Prepared` — jeu prêt à être écrit ou poussé (pivot + graphe RDF + rapport
  SHACL, y compris quand ce rapport est non conforme sous `strict=False`).
- `Unreadable` — le DataProduct est supprimé dans DataHub, ou n'y a pas de
  nom exploitable (invalide ou introuvable) : `read_data_product` a levé
  `ValueError`. Exclu dans tous les cas : il n'y a pas de graphe à écrire.
- `Rejected` — lisible, mais anomalies ERROR et/ou non-conformité SHACL, sous
  `strict=True` ; ou graphe que rdflib refuse d'écrire (`writable=False`, ex.
  identifiant de DataProduct avec une espace), quel que soit `strict` : l'inclure
  ferait échouer l'écriture de tout le lot (#242).

`strict` est le seul paramètre qui porte la politique de conformité : c'est ce
qui distingue `export-file` (`--strict/--no-strict`) de `push-hdh` (toujours
`strict=True`, jamais de `--no-strict` — ne pas envoyer de données invalides
au HDH est une propriété de sûreté, pas une préférence configurable).

Un graphe hors du contrat de sortie (`mapping/output_contract.py`) lève une
`OutputContractError`, qui arrête la commande : c'est un bug de l'exporteur, pas une
anomalie à corriger dans DataHub (ADR-0008).

Chaque étape rend ses anomalies : lecture (`HealthDataset.reading_issues`), assets
partagés, mapping, écriture. `prepare()` les réunit dans l'outcome, dans cet
ordre, et décide."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from functools import partial

from rdflib import Graph, Literal, URIRef

from dh_healthdcat.emit.hdh_client import HdhTarget
from dh_healthdcat.emit.push_registry import (
    PushRegistry,
    PushRegistryError,
    RetryableCreationError,
    StateWriteError,
)
from dh_healthdcat.hdh_catalog import HdhCatalogError
from dh_healthdcat.mapping.dataset import map_dataset
from dh_healthdcat.mapping.output_contract import check_output
from dh_healthdcat.model import HealthDataset, Severity, ValidationIssue, has_errors
from dh_healthdcat.reader.dataproduct import read_data_product
from dh_healthdcat.reader.graph import ReadContext
from dh_healthdcat.reader.values import is_absolute_iri
from dh_healthdcat.validate.shacl import ShaclResult, validate_graph


@dataclass(frozen=True, slots=True)
class Prepared:
    """Jeu prêt à être écrit (export-file) ou poussé (push-hdh)."""

    urn: str
    dataset: HealthDataset
    issues: tuple[ValidationIssue, ...]
    graph: Graph
    shacl: ShaclResult


@dataclass(frozen=True, slots=True)
class Unreadable:
    """Le DataProduct est supprimé dans DataHub, ou n'y a pas de
    dataProductProperties.name exploitable — invalide ou introuvable."""

    urn: str
    reason: str


@dataclass(frozen=True, slots=True)
class Rejected:
    """Lisible mais invalide : anomalies ERROR et/ou non-conformité SHACL,
    exclu par la politique stricte ; ou impossible à écrire (`writable=False`),
    ce que `--no-strict` ne peut pas forcer."""

    urn: str
    dataset: HealthDataset
    issues: tuple[ValidationIssue, ...]
    shacl: ShaclResult
    writable: bool = True


Outcome = Prepared | Unreadable | Rejected


def prepare(
    ctx: ReadContext,
    urns: Iterable[str],
    *,
    base_uri: str,
    strict: bool = True,
) -> Iterator[Outcome]:
    ordered_urns = list(urns)  # parcourue une fois, puis consultée en entier
    selection = frozenset(ordered_urns)
    # URN d'asset → (URN, titre) du 1ᵉʳ DataProduct retenu qui l'exporte
    first_owner: dict[str, tuple[str, str]] = {}
    for urn in ordered_urns:
        try:
            dataset = read_data_product(ctx, urn, base_uri=base_uri)
        except ValueError as exc:
            yield Unreadable(urn=urn, reason=str(exc))
            continue

        mapped = map_dataset(dataset)
        graph = mapped.graph
        check_output(graph, urn)  # lève : un écart est un bug de l'exporteur
        shacl = validate_graph(graph)
        issues = (
            *dataset.reading_issues,
            *_shared_assets(dataset, first_owner),
            *_assets_shared_outside_selection(dataset, selection),
            *mapped.issues,
        )

        if (reason := _unwritable_reason(graph)) is not None:
            unwritable = ValidationIssue(
                severity=Severity.ERROR,
                dataset_name=dataset.title,
                dataset_urn=urn,
                rdf_property="(écriture RDF)",
                datahub_field="dataProductKey.id",
                message=f"jeu {dataset.dataset_id!r} impossible à écrire ({reason})",
            )
            yield Rejected(
                urn=urn,
                dataset=dataset,
                issues=(*issues, unwritable),
                shacl=shacl,
                writable=False,
            )
            continue

        # Un DataProduct invalide est exclu de l'export, pas le lot entier :
        # les autres jeux sélectionnés ne doivent pas payer pour celui-ci
        # (voir investigation --tag aphp:access, qui a fait échouer un export
        # entier à cause de DataProducts de production sans rapport avec le
        # filtre, jamais peuplés en propriétés HealthDCAT-AP).
        if strict and (has_errors(issues) or not shacl.conforms):
            yield Rejected(urn=urn, dataset=dataset, issues=issues, shacl=shacl)
            continue

        # Seulement ici : un DataProduct exclu n'exporte pas ses assets (#286).
        for distribution in dataset.exported_assets:
            first_owner.setdefault(distribution.source_urn, (urn, dataset.title))
        yield Prepared(urn=urn, dataset=dataset, issues=issues, graph=graph, shacl=shacl)


def _unwritable_reason(graph: Graph) -> str | None:
    """Pourquoi `graph` ne peut pas être écrit puis relu, ou None. rdflib
    n'écarte pas toutes les IRI invalides : avec un saut de ligne, il écrit un
    N-Triples illisible, d'où le contrôle de chaque nœud en plus de l'essai.

    L'essai se fait en Turtle quel que soit le format demandé : le JSON-LD accepte
    d'écrire une IRI invalide, que le destinataire ne saurait pas relire."""

    for node in graph.all_nodes():
        if isinstance(node, URIRef) and not is_absolute_iri(str(node)):
            return f"IRI invalide : {str(node)!r}"
        if isinstance(node, Literal) and not _is_utf8(str(node)):  # rdflib écrirait « ? »
            return f"texte sans forme UTF-8 : {str(node)!r}"
    try:
        graph.serialize(format="turtle", encoding="utf-8")
    except Exception as exc:  # rdflib lève une `Exception` nue sur une IRI invalide
        return str(exc)
    return None


def _is_utf8(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _assets_shared_outside_selection(
    dataset: HealthDataset, selection: frozenset[str]
) -> Iterator[ValidationIssue]:
    """Signale un asset membre, d'après l'aspect `dataProducts` (serveur 1.8+),
    d'un DataProduct que la sélection ne contient pas (#189). Un partage au sein
    de la sélection reste signalé par `_shared_assets`, une seule fois."""

    reported: set[tuple[str, str]] = set()
    for distribution in dataset.exported_assets:
        asset = distribution.source_urn
        for other in distribution.data_products:
            if other == dataset.source_urn or other in selection or (asset, other) in reported:
                continue
            reported.add((asset, other))
            # « peut » : si l'autre DataProduct déclare des ports dont cet asset
            # n'est pas, il ne l'exporte pas (ADR-0006) — invisible d'ici.
            yield _shared_asset_warning(
                dataset,
                "dataProducts",
                f"asset {asset} partagé avec le DataProduct {other}, hors sélection "
                "— la même donnée peut y être décrite aussi",
            )


def _shared_assets(
    dataset: HealthDataset, first_owner: dict[str, tuple[str, str]]
) -> Iterator[ValidationIssue]:
    """Signale un asset déjà exporté par un DataProduct précédent, retenu, de la
    sélection. Chaque DataProduct en reçoit sa propre distribution (voir
    `mapping/distribution.py::add_distribution`), mais le steward doit savoir
    que la même donnée est décrite deux fois, éventuellement avec des licences
    héritées différentes."""

    for distribution in dataset.exported_assets:
        asset = distribution.source_urn
        if not asset or asset not in first_owner:
            continue
        owner_urn, owner_title = first_owner[asset]
        if owner_urn != dataset.source_urn:
            yield _shared_asset_warning(
                dataset,
                "dataProductProperties.assets",
                f'asset {asset} partagé avec le DataProduct "{owner_title}" — '
                "exporté comme distribution distincte de chacun",
            )


def _shared_asset_warning(
    dataset: HealthDataset, datahub_field: str, message: str
) -> ValidationIssue:
    return ValidationIssue(
        severity=Severity.WARNING,
        dataset_name=dataset.title,
        dataset_urn=dataset.source_urn,
        rdf_property="dcat:distribution",
        datahub_field=datahub_field,
        message=message,
    )


class PushAction(StrEnum):
    CREATED = "created"
    UPDATED = "updated"


@dataclass(frozen=True, slots=True)
class Pushed:
    """Jeu effectivement créé ou mis à jour au HDH ; l'id est déjà dans le registre des
    envois au moment où cet outcome est émis. `turtle_error` : pourquoi le
    Turtle envoyé n'a pas pu être gardé (#308), ce qui n'est pas un échec."""

    urn: str
    dataset: HealthDataset
    issues: tuple[ValidationIssue, ...]
    action: PushAction
    hdh_id: str
    turtle_error: str | None = None


@dataclass(frozen=True, slots=True)
class Planned:
    """`--dry-run` : ce qui serait créé/mis à jour, sans appel réseau
    d'écriture ni mutation de l'état."""

    urn: str
    dataset: HealthDataset
    issues: tuple[ValidationIssue, ...]
    action: PushAction
    existing_id: str | None
    turtle_bytes: int


@dataclass(frozen=True, slots=True)
class PushFailed:
    """Échec HDH (statut d'erreur, transport ou réponse illisible) sur ce jeu
    précis, ou ancien Turtle impossible à supprimer avant l'envoi (#308) ; les
    jeux suivants du lot ne sont pas affectés (story 13). Sauf si la création n'a pas pu
    être notée dans l'état de poussée (#364) : c'est alors le dernier outcome du lot, et
    `not_sent` sont les URN suivants."""

    urn: str
    dataset: HealthDataset
    issues: tuple[ValidationIssue, ...]
    error: str
    not_sent: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Unconfirmed:
    """Jeu non envoyé : sa création, notée à la date `since`, n'a pas été confirmée (#364).
    Le steward doit vérifier dans le Catalogue, puis corriger l'état de poussée."""

    urn: str
    dataset: HealthDataset
    issues: tuple[ValidationIssue, ...]
    since: str


@dataclass(frozen=True, slots=True)
class Unrecorded:
    """Jeu créé ou mis à jour au HDH, mais dont l'id n'a pas pu être enregistré dans
    l'état de poussée (#280). Dernier outcome du lot : `not_sent` sont les URN suivants."""

    urn: str
    dataset: HealthDataset
    issues: tuple[ValidationIssue, ...]
    action: PushAction
    hdh_id: str
    error: str
    not_sent: tuple[str, ...]
    turtle_error: str | None = None  # comme dans `Pushed`


PushFailure = Rejected | PushFailed | Unconfirmed | Unrecorded  # jeu lisible, mais non poussé
PushOutcome = Pushed | Planned | Unreadable | PushFailure


def push(
    ctx: ReadContext,
    urns: Iterable[str],
    *,
    target: HdhTarget,
    registry: PushRegistry,
    base_uri: str,
    dry_run: bool = False,
) -> Iterator[PushOutcome]:
    """Créer ou mettre à jour chaque jeu préparé. `registry` garde aussitôt l'id et le Turtle
    envoyé, dans un ordre qui évite les doublons (story 8/12/18). Ne pousse jamais un jeu
    invalide : consomme `prepare(strict=True)`, politique fixée à un seul
    endroit (`push-hdh` n'expose pas de `--no-strict`, story 9).

    Un jeu dont la création n'est pas confirmée n'est pas envoyé (`Unconfirmed`, #364).

    S'arrête au premier jeu dont la création ne peut pas être notée dans l'état de poussée
    (`PushFailed`), ou dont l'id ne peut pas y être enregistré (`Unrecorded`) :
    continuer créerait d'autres jeux dont l'id serait perdu (#280)."""

    ordered_urns = list(urns)
    outcomes = prepare(ctx, ordered_urns, base_uri=base_uri, strict=True)
    for position, outcome in enumerate(outcomes, start=1):  # un outcome par URN, dans l'ordre
        if not isinstance(outcome, Prepared):
            yield outcome
            continue

        if (since := registry.unconfirmed_since(outcome.urn)) is not None:
            yield Unconfirmed(
                urn=outcome.urn, dataset=outcome.dataset, issues=outcome.issues, since=since
            )
            continue

        turtle = outcome.graph.serialize(format="turtle")
        existing_id = registry.hdh_id_for(outcome.urn)
        action = PushAction.UPDATED if existing_id else PushAction.CREATED

        if dry_run:
            yield Planned(
                urn=outcome.urn,
                dataset=outcome.dataset,
                issues=outcome.issues,
                action=action,
                existing_id=existing_id,
                turtle_bytes=len(turtle.encode("utf-8")),
            )
            continue

        try:
            sent = registry.send(outcome.urn, turtle, partial(_deliver, target, turtle))
        except StateWriteError as exc:
            yield PushFailed(
                urn=outcome.urn,
                dataset=outcome.dataset,
                issues=outcome.issues,
                error=str(exc),
                not_sent=tuple(ordered_urns[position:]),
            )
            return
        except (PushRegistryError, HdhCatalogError) as exc:
            yield PushFailed(
                urn=outcome.urn, dataset=outcome.dataset, issues=outcome.issues, error=str(exc)
            )
            continue

        if sent.id_error is not None:
            yield Unrecorded(
                urn=outcome.urn,
                dataset=outcome.dataset,
                issues=outcome.issues,
                action=action,
                hdh_id=sent.hdh_id,
                error=sent.id_error,
                turtle_error=sent.turtle_error,
                not_sent=tuple(ordered_urns[position:]),
            )
            return
        yield Pushed(
            urn=outcome.urn,
            dataset=outcome.dataset,
            issues=outcome.issues,
            action=action,
            hdh_id=sent.hdh_id,
            turtle_error=sent.turtle_error,
        )


def _deliver(target: HdhTarget, turtle: str, known_id: str | None) -> str:
    if known_id:
        return target.update_dataset(known_id, turtle)
    try:
        return target.create_dataset(turtle)
    except HdhCatalogError as exc:
        if exc.unconfirmed:
            raise
        raise RetryableCreationError(str(exc)) from exc
