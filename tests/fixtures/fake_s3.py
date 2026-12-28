"""Serveur S3 minimal en local : lecture, écriture et suppression d'objets, sans AWS ni Docker.

Le vrai boto3 lui parle par HTTP : l'adresse, les identifiants et les erreurs suivent donc
le même chemin qu'en production."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass
class FakeS3:
    url: str = ""
    buckets: set[str] = field(default_factory=lambda: {"etats"})
    objects: dict[str, bytes] = field(default_factory=dict)  # "bucket/clé" → contenu
    refused: set[str] = field(default_factory=set)  # méthodes HTTP refusées (403)
    writes_before_refusal: int | None = None
    refused_suffix: str | None = None  # écritures refusées, d'après la fin de la clé
    absent_delete_code: str | None = None  # réponse 404 des S3 qui refusent de supprimer un absent
    authorizations: list[str] = field(default_factory=list)

    def refuses(self, method: str, name: str) -> bool:
        if method == "PUT" and self.refused_suffix and name.endswith(self.refused_suffix):
            return True
        if method == "PUT" and self.writes_before_refusal is not None:
            self.writes_before_refusal -= 1
            return self.writes_before_refusal < 0
        return method in self.refused


@contextmanager
def fake_s3() -> Iterator[FakeS3]:
    store = FakeS3()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _answer(self, status: int, body: bytes = b"") -> None:
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _error(self, status: int, code: str) -> None:
            self._answer(status, f"<Error><Code>{code}</Code><Message>x</Message></Error>".encode())

        def _handle(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length)
            store.authorizations.append(self.headers.get("Authorization", ""))
            name = self.path.partition("?")[0].lstrip("/")
            if store.refuses(self.command, name):
                self._error(403, "AccessDenied")
            elif name.partition("/")[0] not in store.buckets:
                self._error(404, "NoSuchBucket")
            elif self.command == "PUT":
                store.objects[name] = body
                self._answer(200)
            elif (
                self.command == "DELETE" and name not in store.objects and store.absent_delete_code
            ):
                self._error(404, store.absent_delete_code)
            elif self.command == "DELETE":  # comme S3 : 204, que l'objet existe ou non
                store.objects.pop(name, None)
                self._answer(204)
            elif name in store.objects:
                self._answer(200, store.objects[name])
            else:
                self._error(404, "NoSuchKey")

        do_GET = do_PUT = do_DELETE = _handle

        def log_message(self, *args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    store.url = f"http://127.0.0.1:{server.server_port}"
    try:
        yield store
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
