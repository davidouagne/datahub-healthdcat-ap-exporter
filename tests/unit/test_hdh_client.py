"""emit/hdh_client.py : client HTTP `/ingest/datasets` — statuts de succès,
mapping d'erreurs (401/403/404/autre), enveloppe des échecs de transport
(story 13) et réponses illisibles (#269). `httpx.get/post/put/delete` sont
monkeypatchés directement (pas de dépendance de test HTTP supplémentaire) —
jusqu'ici jamais exercé par la suite (issue #79)."""

from __future__ import annotations

import httpx
import pytest

from dh_healthdcat.emit.hdh_client import (
    HdhClient,
    HdhNotFoundError,
    HdhTransportError,
)
from dh_healthdcat.hdh_catalog import HdhAuthError, HdhCatalogError

CLIENT = HdhClient(base_url="https://hdh.test", api_key="mdc_secret")


def test_whoami_returns_the_json_payload(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda url, **kw: httpx.Response(200, json={"role": "x"}))

    assert CLIENT.whoami() == {"role": "x"}


def test_create_dataset_posts_turtle_body_and_returns_id(monkeypatch):
    captured = {}

    def fake_post(url, **kw):
        captured["url"] = url
        captured["headers"] = kw["headers"]
        captured["content"] = kw["content"]
        return httpx.Response(200, json={"id": "u1"})

    monkeypatch.setattr(httpx, "post", fake_post)

    assert CLIENT.create_dataset("@prefix : <urn:x> .") == "u1"
    assert captured["url"] == "https://hdh.test/ingest/datasets"
    assert captured["headers"]["X-API-Key"] == "mdc_secret"
    assert captured["headers"]["Content-Type"] == "text/turtle"
    assert captured["content"] == b"@prefix : <urn:x> ."


def test_update_dataset_puts_to_origin_endpoint_with_original_id(monkeypatch):
    captured = {}

    def fake_put(url, **kw):
        captured["url"] = url
        captured["params"] = kw["params"]
        return httpx.Response(200, json={"id": "orig-1"})

    monkeypatch.setattr(httpx, "put", fake_put)

    assert CLIENT.update_dataset("orig-1", "ttl body") == "orig-1"
    assert captured["url"] == "https://hdh.test/ingest/datasets/origin"
    assert captured["params"] == {"originalId": "orig-1"}


def test_delete_dataset_succeeds_without_a_body(monkeypatch):
    monkeypatch.setattr(httpx, "delete", lambda url, **kw: httpx.Response(200))

    CLIENT.delete_dataset("id-1")  # ne lève pas


def test_transport_failure_is_wrapped_before_reaching_the_caller(monkeypatch):
    def raise_connect_error(url, **kw):
        raise httpx.ConnectError("connexion refusée")

    monkeypatch.setattr(httpx, "get", raise_connect_error)

    with pytest.raises(HdhTransportError) as exc_info:
        CLIENT.whoami()
    assert exc_info.value.status_code == 0
    assert str(exc_info.value) == "échec de la communication avec le HDH : connexion refusée"


@pytest.mark.parametrize("status", [401, 403])
def test_401_and_403_raise_hdh_auth_error(monkeypatch, status):
    monkeypatch.setattr(
        httpx, "post", lambda url, **kw: httpx.Response(status, json={"detail": "rôle manquant"})
    )

    with pytest.raises(HdhAuthError) as exc_info:
        CLIENT.create_dataset("ttl")
    assert exc_info.value.status_code == status
    assert exc_info.value.detail == "rôle manquant"


def test_404_raises_hdh_not_found_error(monkeypatch):
    monkeypatch.setattr(
        httpx, "put", lambda url, **kw: httpx.Response(404, json={"detail": "jeu inconnu"})
    )

    with pytest.raises(HdhNotFoundError) as exc_info:
        CLIENT.update_dataset("missing-id", "ttl")
    assert exc_info.value.status_code == 404


def test_other_status_raises_generic_hdh_catalog_error_with_response_text(monkeypatch):
    monkeypatch.setattr(httpx, "delete", lambda url, **kw: httpx.Response(500, text="boom"))

    with pytest.raises(HdhCatalogError) as exc_info:
        CLIENT.delete_dataset("id-1")
    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "boom"


def test_error_body_without_a_detail_key_falls_back_to_the_whole_body(monkeypatch):
    monkeypatch.setattr(
        httpx, "post", lambda url, **kw: httpx.Response(400, json={"error": "oops"})
    )

    with pytest.raises(HdhCatalogError) as exc_info:
        CLIENT.create_dataset("ttl")
    assert exc_info.value.detail == str({"error": "oops"})


# --- Réponse de succès illisible (#269) ----------------------------------------

UNREADABLE = [
    pytest.param(b"<html>Portail</html>", id="page HTML"),
    pytest.param(b"", id="corps vide"),
    pytest.param(b'{"id": "\xff"}', id="pas de l'UTF-8"),
    pytest.param(b'["u1"]', id="pas un objet"),
]
WITHOUT_ID = [
    pytest.param(b'{"status": "ok"}', id="id absent"),
    pytest.param(b'{"id": null}', id="id nul"),
    pytest.param(b'{"id": " "}', id="id vide"),
    pytest.param(b'{"id": ["u1"]}', id="id qui n'est pas un texte"),
]


def _answer(monkeypatch, body: bytes) -> None:
    for verb in ("get", "post", "put"):
        monkeypatch.setattr(httpx, verb, lambda url, **kw: httpx.Response(200, content=body))


@pytest.mark.parametrize("body", [*UNREADABLE, *WITHOUT_ID])
def test_unreadable_creation_warns_that_the_dataset_may_exist(monkeypatch, body):
    _answer(monkeypatch, body)

    with pytest.raises(HdhCatalogError, match="peut-être été créé") as exc_info:
        CLIENT.create_dataset("ttl")
    assert exc_info.value.status_code == 200
    assert exc_info.value.unconfirmed


@pytest.mark.parametrize("body", [*UNREADABLE, *WITHOUT_ID])
def test_unreadable_update_is_an_error_without_the_creation_warning(monkeypatch, body):
    _answer(monkeypatch, body)

    with pytest.raises(HdhCatalogError, match="réponse illisible") as exc_info:
        CLIENT.update_dataset("orig-1", "ttl")
    assert "créé" not in exc_info.value.detail


@pytest.mark.parametrize("body", UNREADABLE)
def test_unreadable_whoami_is_an_error(monkeypatch, body):
    _answer(monkeypatch, body)

    with pytest.raises(HdhCatalogError, match="réponse illisible"):
        CLIENT.whoami()


def test_unreadable_answer_is_quoted_but_shortened(monkeypatch):
    _answer(monkeypatch, b"<html>Portail" + b"x" * 5000)

    with pytest.raises(HdhCatalogError) as exc_info:
        CLIENT.update_dataset("orig-1", "ttl")
    assert "<html>Portail" in exc_info.value.detail
    assert len(exc_info.value.detail) < 400


@pytest.mark.parametrize("body", ['["oops"]', "null", '"oops"'])
def test_error_body_that_is_not_an_object_is_quoted_as_is(monkeypatch, body):
    monkeypatch.setattr(httpx, "put", lambda url, **kw: httpx.Response(500, text=body))

    with pytest.raises(HdhCatalogError) as exc_info:
        CLIENT.update_dataset("orig-1", "ttl")
    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == body


# --- Création dont l'issue est inconnue (#274) ---------------------------------

UNCONFIRMED = [  # rien ne dit que le HDH a échoué : le jeu ne sera pas renvoyé (#364)
    pytest.param(httpx.ReadTimeout("délai dépassé"), id="délai de lecture"),
    pytest.param(httpx.ReadError("connexion coupée"), id="connexion coupée"),
    pytest.param(httpx.RemoteProtocolError("réponse tronquée"), id="réponse tronquée"),
    pytest.param(httpx.DecodingError("gzip invalide"), id="réponse indécodable"),
    pytest.param(httpx.Response(502, text="Bad Gateway"), id="502 d'un proxy"),
    pytest.param(httpx.Response(503, text="Service Unavailable"), id="503 d'un proxy"),
    pytest.param(httpx.Response(504, text="Gateway Timeout"), id="504 d'un proxy"),
]
FAILED_BY_THE_HDH = [  # le HDH répond aussi 500 à des jeux qu'il ne crée pas (#354)
    pytest.param(httpx.Response(500, text="Failed to set source provider"), id="erreur du HDH"),
    pytest.param(httpx.Response(599, text="?"), id="statut non standard"),
]
NOTHING_CREATED = [
    pytest.param(httpx.ConnectError("connexion refusée"), id="connexion refusée"),
    pytest.param(httpx.ConnectTimeout("délai dépassé"), id="délai de connexion"),
    pytest.param(httpx.Response(400, text="corps vide"), id="refus du HDH"),
]


def _answer_with(monkeypatch, outcome: httpx.Response | httpx.HTTPError) -> None:
    def request(url, **kw):
        if isinstance(outcome, httpx.HTTPError):
            raise outcome
        return outcome

    monkeypatch.setattr(httpx, "post", request)
    monkeypatch.setattr(httpx, "put", request)


@pytest.mark.parametrize("outcome", UNCONFIRMED)
def test_creation_without_a_clear_answer_is_unconfirmed(monkeypatch, outcome):
    _answer_with(monkeypatch, outcome)

    with pytest.raises(HdhCatalogError, match="peut-être été créé") as exc_info:
        CLIENT.create_dataset("ttl")
    assert exc_info.value.unconfirmed
    assert "double" not in str(exc_info.value)  # la relance ne le recrée pas


@pytest.mark.parametrize("outcome", FAILED_BY_THE_HDH)
def test_creation_that_the_hdh_failed_only_warns_of_a_duplicate(monkeypatch, outcome):
    _answer_with(monkeypatch, outcome)

    with pytest.raises(HdhCatalogError, match="peut-être été créé") as exc_info:
        CLIENT.create_dataset("ttl")
    assert not exc_info.value.unconfirmed
    assert "double" in str(exc_info.value)


@pytest.mark.parametrize("outcome", NOTHING_CREATED)
def test_creation_that_cannot_have_succeeded_gives_no_warning(monkeypatch, outcome):
    _answer_with(monkeypatch, outcome)

    with pytest.raises(HdhCatalogError) as exc_info:
        CLIENT.create_dataset("ttl")
    assert "créé" not in str(exc_info.value)
    assert not exc_info.value.unconfirmed


@pytest.mark.parametrize("outcome", [*UNCONFIRMED, *FAILED_BY_THE_HDH])
def test_update_never_warns_of_a_duplicate(monkeypatch, outcome):
    _answer_with(monkeypatch, outcome)

    with pytest.raises(HdhCatalogError) as exc_info:
        CLIENT.update_dataset("orig-1", "ttl")
    assert "créé" not in str(exc_info.value)
    assert not exc_info.value.unconfirmed
