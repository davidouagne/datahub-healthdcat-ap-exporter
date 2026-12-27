"""structured properties du DataProduct → Agent / ContactPoint (modèle pivot).

`dct:publisher`, `dct:creator` et `healthdcatap:hdab` sont portés par des
structured properties **plates, directement sur le DataProduct**
(SP `publisherName`, `publisherHomepage`, …) — pas par un
CorpGroup référencé via un `ownershipType` personnalisé.

Ce choix n'est pas arbitraire : la première conception (CorpGroup +
`type: urn:li:ownershipType:healthdcat.publisher` dans `owners:`) s'est
révélée incompatible avec le connecteur d'ingestion réellement utilisé par
AP-HP (`aphp/datahub-yaml-source`). Son
`builders/common.py::build_ownership_aspect` écrit `owner.type` tel quel dans
le champ enum `OwnerClass.type`, sans jamais renseigner `typeUrn` — la
syntaxe `type: urn:li:ownershipType:...` n'y est pas interprétée comme un
type personnalisé (contrairement au SDK Python OSS `datahub dataproduct
upsert`, qui la supporte, lui). Par ailleurs, `kind: CORP_GROUP` et
`kind: OWNERSHIP_TYPE` n'existent tout simplement pas dans ce connecteur
(voir `ENTITY_DOC_TYPES_BY_KIND` dans `datahub_yaml_source/models.py`).

En revanche, `structuredProperties:` sur un document `DATA_PRODUCT` **est**
confirmé supporté (`builders/data_product.py::build_data_product`) — d'où
cette version plate, plus simple et surtout réellement chargeable.
"""

from __future__ import annotations

from dataclasses import replace

from dh_healthdcat.model import Agent, ContactPoint
from dh_healthdcat.reader.props import SpReader


def _read_base_agent(sps: SpReader, *, prefix: str) -> Agent | None:
    """Lit les SP `{prefix}Name`, `{prefix}Homepage` et `{prefix}Email`.
    Retourne None si aucune des trois n'est renseignée (rôle non utilisé sur
    ce DataProduct — ex. `dct:creator`, souvent absent)."""

    name = sps.text(f"{prefix}Name")
    homepage = sps.iri(f"{prefix}Homepage")
    email = sps.email(f"{prefix}Email")
    if not (name or homepage or email):
        return None
    return Agent(name=name or "", homepage=homepage or "", mbox=email or "")


def read_publisher(sps: SpReader) -> Agent | None:
    """dct:publisher → :HealthPublisherAgent_Shape. Lu aussi quand seuls `publisherType` ou
    `publisherNote` sont remplis : le mapping l'omet, en citant ce qui est perdu (#302)."""

    agent = _read_base_agent(sps, prefix="publisher")
    publisher_type = sps.uri("publisherType")
    publisher_note = sps.text("publisherNote")
    if agent is None and not (publisher_type or publisher_note):
        return None
    return replace(
        agent or Agent(name="", homepage="", mbox=""),
        publisher_type=publisher_type,
        publisher_note=publisher_note,
    )


def read_creator(sps: SpReader) -> Agent | None:
    """dct:creator → foaf:Agent simple (:Agent_Shape uniquement)."""

    return _read_base_agent(sps, prefix="creator")


def read_hdab(sps: SpReader) -> Agent | None:
    """healthdcatap:hdab → :HealthAgent_Shape (email ou page web exigé)."""

    return _read_base_agent(sps, prefix="hdab")


def read_contact_point(sps: SpReader) -> ContactPoint | None:
    """dcat:contactPoint — point de contact opérationnel, distinct du publisher.
    None si aucune valeur utilisable."""

    name = sps.text("contactPointName")
    email = sps.email("contactPointEmail")
    url = sps.iri("contactPointUrl")
    if not (name or email or url):
        return None
    return ContactPoint(name=name, email=email, url=url)
