"""Sert le bilan d'inspection dans un navigateur, sur la boucle locale.

Le serveur ne lance pas le code du notebook et n'écrit aucun fichier.
Le contrôle de l'hôte et le jeton protègent l'accès à l'analyse depuis le navigateur.
"""

from __future__ import annotations

import json
import secrets
import sys
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from urllib.parse import urlencode

from chrysalide.notebook import (
    REMOTE_FILE_AVAILABILITY,
    NotebookFormatError,
    NotebookSummary,
    inspect_notebook,
)

_HOST = "127.0.0.1"
_MAX_BODY = 64 * 1024
_MAX_DISCARD = 1024 * 1024
_ASSETS = {
    "/": ("ui.html", "text/html; charset=utf-8"),
    "/ui.js": ("ui.js", "text/javascript; charset=utf-8"),
}


def _clean_path(path: str) -> str:
    path = path.strip()
    if len(path) >= 2 and path[0] == path[-1] and path[0] in "\"'":
        return path[1:-1].strip()
    return path


def _inspect_body(body: bytes) -> NotebookSummary:
    """Valide la saisie du formulaire avant de la transmettre à l'inspecteur."""
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError) as error:
        raise NotebookFormatError("Le corps de la requête n'est pas un JSON valide.") from error
    if not isinstance(payload, dict):
        raise NotebookFormatError("La requête doit contenir un objet JSON.")
    notebook = payload.get("notebook")
    project_dir = payload.get("project_dir", "")
    if not isinstance(notebook, str) or not isinstance(project_dir, str):
        raise NotebookFormatError("Les chemins du notebook et du dossier doivent être du texte.")
    notebook = _clean_path(notebook)
    if not notebook:
        raise NotebookFormatError("Indiquez le chemin du notebook.")
    return inspect_notebook(notebook, project_dir=_clean_path(project_dir) or None)


def _summary_json(summary: NotebookSummary) -> bytes:
    data = asdict(summary)
    data["path"] = str(summary.path)
    data["project_dir"] = str(summary.project_dir)
    data["analyzed_code_cells"] = summary.code_cells - summary.unanalyzed_code_cells
    for reference in data["file_references"]:
        reference["remote"] = reference["availability"] == REMOTE_FILE_AVAILABILITY
    return json.dumps(data).encode("utf-8")


class _UiServer(ThreadingHTTPServer):
    def __init__(self, token: str) -> None:
        self.token = token.encode("ascii")
        super().__init__((_HOST, 0), _UiHandler)


class _UiHandler(BaseHTTPRequestHandler):
    server: _UiServer
    timeout = 5
    _body_read = 0

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        """N'affiche pas le journal des requêtes HTTP."""

    def send_response(self, code: int, message: str | None = None) -> None:
        """Vide le corps restant dans la limite prévue avant d'envoyer une erreur."""
        if code >= 400:
            self._discard_body()
        super().send_response(code, message)

    def _content_length(self) -> int | None:
        """Valide la longueur et borne les valeurs hors limite avant conversion."""
        headers = getattr(self, "headers", None)
        if not headers or "Transfer-Encoding" in headers:
            return None
        lengths = headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal():
            return None
        length = lengths[0].lstrip("0") or "0"
        if len(length) > len(str(_MAX_DISCARD)):
            return _MAX_DISCARD + 1
        return int(length)

    def _discard_body(self) -> None:
        length = self._content_length()
        if length is None:
            return
        remaining = min(length, _MAX_DISCARD) - self._body_read
        if remaining <= 0:
            return
        # Lire le corps refusé évite une coupure de connexion avant la réception de l'erreur.
        buffer = memoryview(bytearray(min(remaining, _MAX_BODY)))
        try:
            while remaining:
                count = self.rfile.readinto(buffer[:remaining])
                if not count:
                    break
                remaining -= count
        except OSError:
            return

    def end_headers(self) -> None:
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def parse_request(self) -> bool:
        """Contrôle l'hôte et la route avant la répartition par méthode HTTP."""
        if not super().parse_request():
            return False
        if self.headers.get_all("Host") != [f"{_HOST}:{self.server.server_port}"]:
            self._error(403, "Hôte refusé.")
            return False
        if not (
            (self.command == "GET" and self.path in _ASSETS)
            or (self.command == "POST" and self.path == "/api/inspect")
        ):
            self._error(404, "Page introuvable.")
            return False
        return True

    def _send(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _error(self, status: int, message: str) -> None:
        self._send(status, "application/json", json.dumps({"error": message}).encode("utf-8"))

    def do_GET(self) -> None:
        """Sert une des deux ressources embarquées."""
        filename, content_type = _ASSETS[self.path]
        self._send(200, content_type, files("chrysalide").joinpath(filename).read_bytes())

    def do_POST(self) -> None:
        """Authentifie et borne la requête avant de lancer l'inspection."""
        tokens = self.headers.get_all("X-Chrysalide-Token", [])
        if len(tokens) != 1 or not secrets.compare_digest(
            tokens[0].encode("utf-8"), self.server.token
        ):
            self._error(403, "Jeton d'accès absent ou invalide.")
            return
        if (
            len(self.headers.get_all("Content-Type", [])) != 1
            or self.headers.get_content_type() != "application/json"
        ):
            self._error(415, "Le type de contenu attendu est application/json.")
            return
        length = self._content_length()
        if length is None:
            self._error(400, "La taille du corps de la requête est invalide.")
            return
        if length > _MAX_BODY:
            self._error(413, "La requête dépasse 64 Ko.")
            return
        self._inspect(length)

    def _inspect(self, length: int) -> None:
        try:
            body = self.rfile.read(length)
            self._body_read = len(body)
            if self._body_read != length:
                raise NotebookFormatError("Le corps de la requête est incomplet.")
            summary = _inspect_body(body)
        except NotebookFormatError as error:
            self._error(400, str(error))
        except FileNotFoundError as error:
            self._error(
                400,
                f"Introuvable : {error.filename}. "
                "Vérifiez l'emplacement du notebook et du dossier du projet.",
            )
        except TimeoutError:
            self._error(400, "Le délai de lecture est dépassé.")
        except (OSError, ValueError, RecursionError) as error:
            self._error(400, f"Impossible de lire le notebook ou le dossier du projet : {error}")
        else:
            self._send(200, "application/json", _summary_json(summary))


def run_ui(notebook: str | None = None, project_dir: str | None = None) -> int:
    """Ouvre l'interface locale et attend Ctrl+C pour fermer le serveur."""
    token = secrets.token_urlsafe(32)
    fragment = urlencode({
        "token": token,
        "notebook": notebook or "",
        "project_dir": project_dir or "",
    })
    with _UiServer(token) as server:
        address = f"http://{_HOST}:{server.server_port}/#{fragment}"
        print(f"Chrysalide : {address}", flush=True)
        try:
            if not webbrowser.open(address):
                print(
                    "Impossible d'ouvrir le navigateur. Utilisez l'adresse affichée.",
                    file=sys.stderr,
                )
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
