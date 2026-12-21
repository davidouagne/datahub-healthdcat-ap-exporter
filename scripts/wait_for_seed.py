"""Attend que les définitions des SP et les aspects de `metadata.json` soient lisibles.

    uv run python scripts/wait_for_seed.py <structured-properties.yml> <metadata.json>

`datahub ingest mcps` écrit en asynchrone, et l'index de recherche (liste des
définitions de SP) comme les aspects timeseries (`datasetProfile`) sont mis à
jour après l'écriture. Un export lancé trop tôt lit donc un seed incomplet :
constaté sur le serveur 1.10.0 (#210).

Sort en 0 dès que toutes les définitions sont dans l'index et tous les aspects
de `metadata.json` lisibles, en 1 après `TIMEOUT_S`, avec la liste de ce qui
manque. Les DataProducts du seed, chargés depuis leurs YAML, ne sont pas vérifiés.
Ne relance pas l'export et ne regarde pas son résultat.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import yaml
from datahub.ingestion.graph.client import DataHubGraph, get_default_graph
from datahub.metadata.schema_classes import ASPECT_NAME_MAP

from dh_healthdcat.reader.props import STRUCTURED_PROPERTY_PREFIX

TIMEOUT_S = 120
INTERVAL_S = 1


def _missing(
    graph: DataHubGraph, definitions: set[str], aspects: list[tuple[str, str]]
) -> set[str]:
    indexed = set(graph.get_urns_by_filter(entity_types=["structuredProperty"]))
    missing = definitions - indexed
    for urn, name in aspects:
        aspect_type = ASPECT_NAME_MAP[name]
        if aspect_type.ASPECT_TYPE == "timeseries":
            value = graph.get_latest_timeseries_value(urn, aspect_type, {})
        else:
            value = graph.get_aspect(urn, aspect_type)
        if value is None:
            missing.add(f"{urn} : {name}")
    return missing


def main(argv: list[str]) -> int:
    if len(argv) != 2:  # noqa: PLR2004 - définitions + MCP
        print(__doc__, file=sys.stderr)
        return 2
    properties_path, metadata_path = (Path(a) for a in argv)
    definitions = {
        f"{STRUCTURED_PROPERTY_PREFIX}{p.get('id') or p['qualified_name']}"
        for p in yaml.safe_load(properties_path.read_text(encoding="utf-8"))
    }
    aspects = [
        (mcp["entityUrn"], mcp["aspectName"])
        for mcp in json.loads(metadata_path.read_text(encoding="utf-8"))
    ]
    graph = get_default_graph()
    total = len(definitions) + len(aspects)

    start = time.monotonic()
    while missing := _missing(graph, definitions, aspects):
        elapsed = time.monotonic() - start
        print(f"{elapsed:.0f} s : {total - len(missing)}/{total} éléments lisibles", flush=True)
        if elapsed > TIMEOUT_S:
            print("Définitions ou aspects toujours absents :")
            for item in sorted(missing):
                print(f"- {item}")
            return 1
        time.sleep(INTERVAL_S)
    elapsed = time.monotonic() - start
    print(f"Définitions des SP et aspects lisibles ({total} éléments, {elapsed:.0f} s).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
