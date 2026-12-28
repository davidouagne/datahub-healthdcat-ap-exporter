"""Résolution des vocabulaires contrôlés : code court DataHub → URI d'autorité.

Les fichiers sous `vocab/*.yml` sont soit vendus depuis le HDH, soit (pour
`LegalBasis`) documentés par nos soins — voir `vocab/README.md` pour le détail
et les mises en garde.

`resolve()` échoue fort sur un code inconnu plutôt que de retomber sur un
`skos:prefLabel "NA"@en` silencieux comme le fait le HDH à l'ingestion : notre
rôle est justement de détecter ces écarts avant l'envoi (P0-10).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

if TYPE_CHECKING:
    from dh_healthdcat.model import IssueReport

VOCAB_DIR = Path(__file__).parent / "vocab"


class UnknownVocabularyValueError(ValueError):
    """Levée quand un code DataHub ne correspond à aucune valeur autorisée."""

    _SAMPLE_SIZE = 10

    def __init__(
        self, vocabulary: str, code: str, valid_codes: list[str], *, uri_hint: str = ""
    ) -> None:
        self.vocabulary = vocabulary
        self.code = code
        self.valid_codes = valid_codes
        sample = ", ".join(sorted(valid_codes)[: self._SAMPLE_SIZE])
        overflow = len(valid_codes) - self._SAMPLE_SIZE
        more = f" (+{overflow} autres)" if overflow > 0 else ""
        uris = f", ou une {uri_hint}" if uri_hint else ""
        super().__init__(
            f'valeur "{code}" absente du vocabulaire {vocabulary}. '
            f"Valeurs attendues : {sample}{more}{uris}."
        )


@dataclass(frozen=True, slots=True)
class Vocabulary:
    name: str
    code_to_uri: dict[str, str]
    labels_fr: dict[str, str]
    # Codes émis en texte, avec ou sans URI (terminologies nationales de CodingSystem).
    code_values: dict[str, str] = field(default_factory=dict)
    # URI officielles admises telles quelles, à la place d'un code (ReferenceSpecification).
    accepted_uris: frozenset[str] = frozenset()
    # Toute URI absolue est admise à la place d'un code (ApplicableRegulations). `resolve`
    # n'en connaît que les codes : c'est `SpReader` qui contrôle les URI saisies.
    accepts_any_uri: bool = False

    @property
    def restricts_values_to_codes(self) -> bool:
        """Faux si une URI peut être saisie à la place d'un code."""

        return not (self.accepted_uris or self.accepts_any_uri)

    @property
    def codes(self) -> list[str]:
        """Tous les codes acceptés, qu'ils aient une URI, un texte ou les deux."""

        return list(dict.fromkeys([*self.code_to_uri, *self.code_values]))

    def resolve(self, code: str) -> str:
        if code in self.accepted_uris:
            return code
        try:
            return self.code_to_uri[code]
        except KeyError:
            uri_hint = "URI du vocabulaire officiel" if self.accepted_uris else ""
            if self.accepts_any_uri:
                uri_hint = "URI absolue"
            raise UnknownVocabularyValueError(
                self.name, code, self.codes, uri_hint=uri_hint
            ) from None

    def label(self, code: str, default: str | None = None) -> str:
        return self.labels_fr.get(code, default if default is not None else code)


def load(name: str) -> Vocabulary:
    """Vocabulaire `mapping/vocab/<name>.yml` (mémoïsé)."""

    return _load(name)


@cache
def _load(name: str) -> Vocabulary:
    path = VOCAB_DIR / f"{name}.yml"
    if not path.exists():
        raise FileNotFoundError(
            f"Vocabulaire '{name}' introuvable ({path}). "
            "Vérifier mapping/vocab/README.md pour la liste vendue."
        )
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    body = data[name]
    return Vocabulary(
        name=name,
        code_to_uri=dict(body["vocabulary_list"]),
        labels_fr=dict(body.get("fr", {})),
        code_values=dict(body.get("code_values", {})),
        accepted_uris=frozenset(body.get("accepted_uris", ())),
        accepts_any_uri=body.get("accepts_any_uri", False),
    )


# --- Vocabulaires nommés dans le code ---------------------------------------
# Les autres ne le sont que dans sp_definitions.yml, que suit `SpReader`.

ACCESS_RIGHTS = _load("AccessRights")
DATASET_TYPE = _load("DatasetType")
COUNTRY = _load("PublicationsEuropAuthorityCountry")
CODING_SYSTEM = _load("CodingSystem")
DISTRIBUTION_STATUS = _load("DistributionStatus")

# URI d'un format (dct:format) → URI de son type de média (dcat:mediaType). Un format absent
# n'en a pas, ou en a plusieurs : voir l'en-tête de MediaType.yml (#345).
MEDIA_TYPE_BY_FORMAT: dict[str, str] = {
    _load("FileType").resolve(code): media_type
    for code, media_type in _load("MediaType").code_to_uri.items()
}

# dcat:theme n'a pas de dictionnaire dédié côté HDH (PublicationsEuropAuthorityTheme
# existe mais sert au thème générique EU) ; HealthDCAT-AP impose la valeur HEAL a
# minima. On l'expose en constante plutôt qu'en vocabulaire à un seul code.
DATA_THEME_HEALTH = "http://publications.europa.eu/resource/authority/data-theme/HEAL"


def resolve_or_warn(
    vocab: Vocabulary,
    code: str | None,
    report: IssueReport,
    *,
    rdf_property: str,
    datahub_field: str,
) -> str | None:
    """`vocab.resolve(code)`, mais un code inconnu devient un WARNING dans
    `report` (pas une exception) : un seul code hors vocabulaire ne doit pas
    faire échouer tout l'export d'un DataProduct par ailleurs valide (G4)."""

    if code is None:
        return None
    try:
        return vocab.resolve(code)
    except UnknownVocabularyValueError as exc:
        report.warn(rdf_property, datahub_field, str(exc))
        return None
