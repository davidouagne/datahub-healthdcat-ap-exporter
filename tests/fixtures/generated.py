"""Entrées générées pour les tests de propriétés (#302).

Les SP, leurs types et leurs vocabulaires viennent de `sp_definitions.yml` : une SP ajoutée
est couverte sans écrire de test. Les valeurs sont surtout plausibles, parfois fausses.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta, timezone
from typing import Any

from hypothesis import strategies as st

from dh_healthdcat import sp_definitions
from dh_healthdcat.mapping import vocabularies
from dh_healthdcat.reader.graph import ReadContext
from tests.fixtures.fake_datahub import ASSET_URN, DATAPRODUCT_URN, SAMPLE_URN, build_context

SpValue = str | float
# (URN, nom local de la SP) → valeurs saisies
Filled = dict[tuple[str, str], list[SpValue]]

_BLANK = st.sampled_from(["", "  "])
_NUMBERS = st.one_of(
    st.integers(0, 120).map(float),
    st.floats(),
    st.sampled_from(["5", " 5 ", "5.0", "-1", "1e3", "cinq"]),
)
_DATES = st.one_of(
    st.dates().map(str),
    st.builds(
        lambda moment, hours: moment.replace(tzinfo=timezone(timedelta(hours=hours))).isoformat(),
        st.datetimes(),
        st.integers(-12, 14),
    ),
    st.sampled_from(["hier", "2026-12-24?", "2026-W52", "2026-02-30"]),
)
_TEXTS = st.one_of(
    st.sampled_from(
        [
            "https://x.fr/a",
            " https://x.fr/b ",
            "www.x.fr",
            "https://x.fr/a b",
            "a@x.fr",
            "mailto:b@x.fr",
            "a@b",
            "10.1234/a",
            "doi:10.1234/b",
            "FRA",
            "FR-75",
            "Texte libre",
        ]
    ),
    st.text(max_size=8),
    st.floats(allow_nan=False),
)


def sp_values(definition: sp_definitions.Definition) -> st.SearchStrategy[list[SpValue]]:
    if definition.type == "number":
        plausible = _NUMBERS
    elif definition.type == "date":
        plausible = _DATES
    else:
        plausible = _TEXTS
        if definition.vocabulary is not None:
            codes = vocabularies.load(definition.vocabulary).codes
            plausible = st.one_of(st.sampled_from(sorted(codes)), plausible)
    return st.lists(st.one_of(plausible, _BLANK), min_size=1, max_size=3)


def declaring(definition: sp_definitions.Definition) -> list[str]:
    urns = {"dataProduct": [DATAPRODUCT_URN], "dataset": [ASSET_URN, SAMPLE_URN]}
    return [urn for entity_type in definition.entity_types for urn in urns[entity_type]]


_ASSIGNMENT = st.sampled_from(sp_definitions.definitions()).flatmap(
    lambda definition: st.tuples(
        # Surtout là où elle est déclarée ; ailleurs, elle ne doit pas se perdre non plus.
        st.one_of(
            st.sampled_from(declaring(definition)),
            st.sampled_from(declaring(definition)),
            st.sampled_from([DATAPRODUCT_URN, ASSET_URN, SAMPLE_URN]),
        ),
        st.just(definition.name),
        sp_values(definition),
    )
)


def filled_sps(max_size: int = 8) -> st.SearchStrategy[Filled]:
    return st.lists(_ASSIGNMENT, min_size=1, max_size=max_size).map(
        lambda assignments: {(urn, name): values for urn, name, values in assignments}
    )


def context(filled: Filled, *, complete: bool) -> ReadContext:
    """Catalogue de test où seules ces SP sont remplies ; `complete` : elles s'ajoutent à
    celles du jeu valide, et les remplacent."""

    ctx = build_context()
    entities = {
        DATAPRODUCT_URN: ctx.source.data_product(),
        ASSET_URN: ctx.source.asset(ASSET_URN),
        SAMPLE_URN: ctx.source.asset(SAMPLE_URN),
    }
    if not complete:
        for entity in entities.values():
            entity.clear_sps()
    for (urn, name), values in filled.items():
        entities[urn].set_sp(name, *values)
    return ctx


# Demi-codet isolé (`\ud800`) compris : JSON l'admet, RDF non.
# Exemples explicites : le tirage au hasard n'en produit presque jamais.
_ODD_TEXTS = st.sampled_from(["", "  ", "a\ud800", "a\x00b", "a\nb", '<a> "b"'])
NATIVE_TEXTS = st.one_of(st.text(max_size=8), _TEXTS.map(str), _ODD_TEXTS)
# Bornes explicites : un grand entier n'est presque jamais tiré au hasard.
_MILLIS = st.one_of(
    st.integers(0, 2 * 10**12),
    st.sampled_from([-1, -(10**18), 1_780_000_000_000_000, 10**18]),
)

PRIMARY_KEYS = st.lists(st.sampled_from(["id", "gender", "absente", " "]), max_size=3)

# Champs natifs : nom de l'altération → sa valeur. `altered_context` les applique.
NATIVE_CHANGES = st.fixed_dictionaries(
    {},
    optional={
        "title": NATIVE_TEXTS,
        "description": NATIVE_TEXTS,
        "documentation": st.tuples(NATIVE_TEXTS, st.lists(NATIVE_TEXTS, max_size=3)),
        "tags": st.lists(NATIVE_TEXTS.map("urn:li:tag:{}".format), max_size=3),
        "parent": NATIVE_TEXTS.map("urn:li:dataProduct:{}".format) | NATIVE_TEXTS,
        "output_port": st.sampled_from([ASSET_URN, SAMPLE_URN]),
        "removed": st.sampled_from([ASSET_URN, SAMPLE_URN]),
        "asset_title": NATIVE_TEXTS,
        "asset_descriptions": st.tuples(NATIVE_TEXTS, NATIVE_TEXTS),
        "columns": st.dictionaries(NATIVE_TEXTS, st.none() | NATIVE_TEXTS, max_size=3),
        "created": _MILLIS,
        "last_modified": _MILLIS,
        "size": st.integers(-10, 10**6) | st.just(10**20),
        "missing_aspects": st.lists(
            st.tuples(st.sampled_from([DATAPRODUCT_URN, ASSET_URN, SAMPLE_URN]), st.integers(0, 9)),
            max_size=3,
        ),
        "edited_columns": st.lists(
            st.tuples(st.sampled_from(["id", "gender", "autre"]), NATIVE_TEXTS), max_size=3
        ),
        "primary_key": PRIMARY_KEYS,
        "edited_primary_key": PRIMARY_KEYS,
        "extra_assets": st.lists(
            st.sampled_from([ASSET_URN, SAMPLE_URN, "urn:li:dashboard:(looker,parcours)"]),
            max_size=2,
        ),
        "duplicated_column": st.sampled_from(["id", "a\ud800"]),
    },
)


def altered_context(filled: Filled, changes: dict[str, Any], *, complete: bool) -> ReadContext:
    """`context`, avec ces champs natifs modifiés ou absents."""

    ctx = context(filled, complete=complete)
    source = ctx.source
    data_product, asset = source.data_product(), source.asset()
    apply: dict[str, Callable[[Any], object]] = {
        "title": data_product.set_title,
        "description": data_product.set_description,
        "documentation": lambda v: data_product.set_documentation(external_url=v[0], links=v[1]),
        "tags": lambda v: data_product.set_tags(*v),
        "parent": data_product.set_parent,
        "output_port": data_product.set_output_ports,
        "removed": lambda urn: source.asset(urn).set_removed(True),
        "asset_title": asset.set_title,
        "asset_descriptions": lambda v: asset.set_descriptions(ingested=v[0], edited=v[1]),
        "columns": asset.set_columns,
        "created": asset.set_created,
        "last_modified": asset.set_last_modified,
        "size": source.set_size,
        "edited_columns": asset.set_edited_columns,
        "extra_assets": lambda urns: [data_product.add_asset(urn) for urn in urns],
        "duplicated_column": asset.add_column,
        "primary_key": lambda paths: asset.set_primary_key(*paths),
        "edited_primary_key": lambda paths: asset.set_edited_primary_key(*paths),
    }
    for name, value in changes.items():
        if name != "missing_aspects":
            apply[name](value)
    for urn, position in changes.get("missing_aspects", ()):  # en dernier : les autres écrivent
        entity = source.asset(urn)
        if names := entity.aspect_names:
            entity.remove_aspect(names[position % len(names)])
    return ctx
