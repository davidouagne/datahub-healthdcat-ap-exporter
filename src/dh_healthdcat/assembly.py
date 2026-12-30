"""Donne à `cli.py` les adapters de production, DataHub et HDH. Aucune décision :
`cli.py` résout l'URL et la clé."""

from __future__ import annotations

from dh_healthdcat.hdh_catalog import HdhCatalog
from dh_healthdcat.reader.graph import ReadContext, from_env


def open_datahub() -> ReadContext:
    return from_env()


def open_hdh(url: str, api_key: str) -> HdhCatalog:
    from dh_healthdcat.emit.hdh_client import HdhClient

    return HdhClient(base_url=url, api_key=api_key)
