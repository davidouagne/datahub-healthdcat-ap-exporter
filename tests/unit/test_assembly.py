"""assembly.py : seul endroit qui choisit les adapters de production, et l'indépendance de
`pipeline` vis-à-vis du client HTTP (#361)."""

from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

import httpx

from dh_healthdcat import assembly
from dh_healthdcat.reader.graph import ServerInfo


def test_open_datahub_reads_the_server_of_the_environment(monkeypatch):
    config = {"versions": {"acryldata/datahub": {"version": "v1.9.9"}}}
    monkeypatch.setattr(
        "datahub.ingestion.graph.client.get_default_graph",
        lambda: SimpleNamespace(get_config=lambda: config),
    )

    assert assembly.open_datahub().server_info() == ServerInfo(version="v1.9.9")


def test_open_hdh_calls_the_given_url_with_the_given_key(monkeypatch):
    calls = []

    def get(url, **options):
        calls.append((url, options["headers"]["X-API-Key"]))
        return httpx.Response(200, json={"role": "data-provider"})

    monkeypatch.setattr(httpx, "get", get)

    assert assembly.open_hdh("https://hdh.test", "mdc_x").whoami() == {"role": "data-provider"}
    assert calls == [("https://hdh.test/api-keys/whoami", "mdc_x")]


def test_importing_the_pipeline_does_not_load_the_http_client():
    """Dans un autre processus : la suite de tests a déjà chargé `httpx`."""

    code = "import sys, dh_healthdcat.pipeline; print('httpx' in sys.modules)"

    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "False"
