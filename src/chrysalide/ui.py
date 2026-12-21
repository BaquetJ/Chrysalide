"""Sert le bilan d'inspection dans un navigateur, sur la boucle locale.

Le serveur ne lance pas le notebook et n'écrit qu'une copie ou requirements.txt sur demande.
La résolution par LLM est facultative et ne reçoit que les noms des modules.
Le contrôle de l'hôte et le jeton protègent l'analyse et l'écriture depuis le navigateur.
"""

from __future__ import annotations

import json
import secrets
import stat
import sys
import webbrowser
from dataclasses import asdict, replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from tempfile import NamedTemporaryFile
from unicodedata import category
from urllib.parse import urlencode, urlsplit

from chrysalide.cells import parse_cell
from chrysalide.deps import resolve_packages, unique_packages
from chrysalide.llm import LlmConfig, LlmError, OpenAiCompatibleClient, llm_environ
from chrysalide.notebook import (
    REMOTE_FILE_AVAILABILITY,
    NotebookFormatError,
    NotebookSummary,
    inspect_notebook,
    missing_inputs,
)
from chrysalide.packages import is_valid_package_name
from chrysalide.paths import (
    PathProposal,
    apply_proposals,
    cell_text,
    copy_content,
    copy_path,
    notebook_proposals,
    proposal_context,
    proposal_lines,
)

_HOST = "127.0.0.1"
_MAX_BODY = 64 * 1024
_MAX_DISCARD = 1024 * 1024
_ASSETS = {
    "/": ("ui.html", "text/html; charset=utf-8"),
    "/ui.js": ("ui.js", "text/javascript; charset=utf-8"),
}
_POST_ROUTES = {
    "/api/inspect", "/api/paths/propose", "/api/paths/write", "/api/paths/check",
    "/api/deps/propose", "/api/deps/write",
}
_CHANGED = "Le notebook a changé depuis l'analyse. Relancez l'analyse."
_REQUIREMENTS = "requirements.txt"


class _UiConflict(Exception):
    """Signale un conflit d'écriture ou une analyse périmée."""

    def __init__(self, message: str, *, exists: bool = False) -> None:
        super().__init__(message)
        self.exists = exists


def _clean_path(path: str) -> str:
    path = path.strip()
    if len(path) >= 2 and path[0] == path[-1] and path[0] in "\"'":
        return path[1:-1].strip()
    return path


def _json_body(body: bytes) -> dict:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError) as error:
        raise NotebookFormatError("Le corps de la requête n'est pas un JSON valide.") from error
    if not isinstance(payload, dict):
        raise NotebookFormatError("La requête doit contenir un objet JSON.")
    return payload


def _input_paths(payload: dict) -> tuple[str, str | None]:
    notebook = payload.get("notebook")
    project_dir = payload.get("project_dir", "")
    if not isinstance(notebook, str) or not isinstance(project_dir, str):
        raise NotebookFormatError("Les chemins du notebook et du dossier doivent être du texte.")
    notebook = _clean_path(notebook)
    if not notebook:
        raise NotebookFormatError("Indiquez le chemin du notebook.")
    return notebook, _clean_path(project_dir) or None


def _proposal_json(identifier: int, index: int, cell: dict, proposal: PathProposal) -> dict:
    before, after = proposal_lines(cell_text(cell), proposal)
    return {
        "id": identifier, "cell_number": index + 1, "original": proposal.original,
        "relative": proposal.relative, "deduced": proposal.deduced, "before": before, "after": after,
    }


def _proposal_id(identifier: object, count: int, seen: set[int]) -> int:
    if type(identifier) is not int or not 0 <= identifier < count:
        raise NotebookFormatError("Une proposition sélectionnée est inconnue.")
    if identifier in seen:
        raise NotebookFormatError("Une proposition ne peut pas être sélectionnée deux fois.")
    seen.add(identifier)
    return identifier


def _edited_path(path: object) -> str:
    if not isinstance(path, str) or not 1 <= len(path) <= 500:
        raise NotebookFormatError("Le chemin saisi doit contenir entre 1 et 500 caractères.")
    if any(category(character) in {"Cc", "Cs"} for character in path):
        raise NotebookFormatError("Le chemin saisi contient un caractère de contrôle ou invalide.")
    return path


def _check_path(path: object, notebook: Path, project_dir: str | None) -> dict[str, bool | str | None]:
    """Vérifie sans ouvrir de fichier et traite les emplacements refusés comme introuvables."""
    candidate = Path(_edited_path(path))
    if not candidate.is_absolute():
        directory = Path(project_dir) if project_dir is not None else notebook.parent
        candidate = directory / candidate
    kind = None
    try:
        mode = candidate.stat().st_mode
    except OSError:
        return {"exists": False, "kind": None}
    if stat.S_ISREG(mode):
        kind = "file"
    elif stat.S_ISDIR(mode):
        kind = "dir"
    return {"exists": kind is not None, "kind": kind}


def _apply_choices(
    payload: dict, cells: list[dict], proposals: list[tuple[int, PathProposal]]
) -> tuple[int, int]:
    """Valide tous les choix et les cellules réécrites avant l'écriture de la copie."""
    ids = payload.get("accepted", [])
    edits = payload.get("edited", [])
    if not isinstance(ids, list) or not isinstance(edits, list):
        raise NotebookFormatError("Les propositions acceptées et modifiées doivent être des listes.")
    if not ids and not edits:
        raise NotebookFormatError("Acceptez ou modifiez au moins une proposition avant d'écrire la copie.")
    accepted = []
    seen: set[int] = set()
    for choice in ids:
        index, proposal = proposals[_proposal_id(choice, len(proposals), seen)]
        if proposal.relative is None:
            raise NotebookFormatError("Une proposition acceptée n'a pas de chemin relatif.")
        accepted.append((index, proposal))
    for edit in edits:
        if not isinstance(edit, dict):
            raise NotebookFormatError("Une proposition modifiée doit contenir un identifiant et un chemin.")
        index, proposal = proposals[_proposal_id(edit.get("id"), len(proposals), seen)]
        accepted.append((index, replace(proposal, relative=_edited_path(edit.get("path")))))
    apply_proposals(cells, accepted)
    for index in sorted({index for index, _ in accepted}):
        if parse_cell(cell_text(cells[index])) is None:
            raise NotebookFormatError(f"Le remplacement rend la cellule {index + 1} invalide.")
    return len(ids), len(edits)


def _save_output(
    original: Path, output: Path, content: str, overwrite: bool, *, label: str,
) -> None:
    """Refuse l'original et remplace la sortie sans suivre un éventuel lien."""
    temporary = None
    subject = label[0].upper() + label[1:]
    try:
        try:
            same_file = output.samefile(original)
        except FileNotFoundError:
            same_file = False
        if same_file:
            raise NotebookFormatError(f"{subject} désigne le notebook d'origine, qui n'est jamais modifié.")
        if not overwrite:
            with output.open("x", encoding="utf-8") as stream:
                stream.write(content)
            return
        # Un remplacement atomique ne tronque jamais la cible d'un lien.
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        temporary.replace(output)
    except FileExistsError as error:
        raise _UiConflict(f"{subject} existe déjà.", exists=True) from error
    except OSError as error:
        raise NotebookFormatError(f"Impossible d'écrire {label} : {error}") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _copy_report(summary: NotebookSummary, output: Path, accepted: int, edited: int) -> dict:
    copy = inspect_notebook(output, project_dir=summary.project_dir)
    missing = missing_inputs(copy)
    return {
        "path": str(output), "project_dir": str(copy.project_dir),
        "replacements": accepted + edited, "accepted": accepted, "edited": edited,
        "missing_before": len(missing_inputs(summary)), "missing_after": len(missing),
        "remaining": [
            {"expression": reference.expression, "cell_number": reference.cell_number}
            for reference in missing
        ],
        "dynamic": sum(
            reference.availability == "chemin dynamique, non vérifié"
            for reference in copy.file_references
        ),
    }


def _paths_response(payload: dict, notebook: Path, project_dir: str | None, *, write: bool) -> dict:
    """Vérifie l'état du fichier puis génère les choix ou écrit ceux qui sont retenus."""
    content = notebook.read_bytes()
    digest = sha256(content).hexdigest()
    overwrite = payload.get("overwrite", False)
    if write:
        if not isinstance(payload.get("sha256"), str) or not isinstance(overwrite, bool):
            raise NotebookFormatError("L'empreinte ou le choix d'écrasement est invalide.")
        if payload["sha256"] != digest:
            raise _UiConflict(_CHANGED)
    summary = inspect_notebook(notebook, project_dir=project_dir)
    # L'inspecteur relit le fichier : ne pas utiliser son bilan si le contenu a changé.
    if notebook.read_bytes() != content:
        raise _UiConflict(_CHANGED)
    document = json.loads(content.decode("utf-8"))
    cells = document["cells"]
    proposals = notebook_proposals(cells, summary.project_dir)
    output = copy_path(notebook)
    if not write:
        return {
            "sha256": digest, "copy_name": output.name,
            "proposals": [
                _proposal_json(identifier, index, cells[index], proposal)
                for identifier, (index, proposal) in enumerate(proposals)
            ],
            "edit_contexts": [
                proposal_context(cell_text(cells[index]), proposal) for index, proposal in proposals
            ],
        }
    accepted, edited = _apply_choices(payload, cells, proposals)
    _save_output(notebook, output, copy_content(document), overwrite, label="la copie")
    return _copy_report(summary, output, accepted, edited)


def _redact_llm_text(text: str, key: str | None, url: str | None) -> str:
    for value in (url, key):
        if value:
            text = text.replace(value, "[masqué]")
    return text


def _deps_proposals(payload: dict, notebook: str, project_dir: str | None) -> dict:
    """Prépare les propositions et ne communique au navigateur aucune donnée secrète."""
    use_llm = payload.get("use_llm")
    if not isinstance(use_llm, bool):
        raise NotebookFormatError("Le choix d'utiliser le LLM doit être un booléen.")
    summary = inspect_notebook(notebook, project_dir=project_dir)
    environ = llm_environ()
    key = environ.get("CHRYSALIDE_LLM_API_KEY")
    url = environ.get("CHRYSALIDE_LLM_URL")
    try:
        config = LlmConfig.from_env(environ)
        host = urlsplit(config.url).hostname if config is not None else None
    except LlmError as error:
        raise NotebookFormatError(_redact_llm_text(str(error), key, url)) from None
    except ValueError:
        raise NotebookFormatError("L'adresse du LLM est invalide.") from None
    client = None
    if use_llm:
        if config is None:
            raise NotebookFormatError("Le LLM n'est pas configuré.")
        client = OpenAiCompatibleClient(config)
    proposals, warnings = resolve_packages(summary.other_modules, client)
    entries = []
    for identifier, proposal in enumerate(proposals):
        entry = {field: _redact_llm_text(text, key, url) for field, text in asdict(proposal).items()}
        if entry["package"] != proposal.package:
            entry.update(package="", origin="aucun paquet")
        entries.append({"id": identifier, **entry})
    result = {
        "llm": {
            "configured": config is not None,
            "model": _redact_llm_text(config.model, key, url) if config is not None else None,
            "host": _redact_llm_text(host, key, url) if host is not None else None,
        },
        "proposals": entries,
        "requirements_name": _REQUIREMENTS,
    }
    if use_llm:
        result["warnings"] = [_redact_llm_text(warning, key, url) for warning in warnings]
    return result


def _write_deps(payload: dict, notebook: str, project_dir: str | None) -> dict:
    packages = payload.get("packages")
    overwrite = payload.get("overwrite")
    if not isinstance(packages, list) or not 1 <= len(packages) <= 200:
        raise NotebookFormatError("Choisissez entre 1 et 200 paquets.")
    if not isinstance(overwrite, bool):
        raise NotebookFormatError("Le choix de remplacer le fichier doit être un booléen.")
    for name in packages:
        if not isinstance(name, str) or len(name) > 100 or not is_valid_package_name(name):
            raise NotebookFormatError(f"Nom de paquet invalide : {name}")
    names = unique_packages(packages)
    summary = inspect_notebook(notebook, project_dir=project_dir)
    output = summary.project_dir / _REQUIREMENTS
    _save_output(
        summary.path, output, "".join(f"{name}\n" for name in names), overwrite,
        label="le fichier requirements.txt",
    )
    return {"path": str(output), "count": len(names)}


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
            or (self.command == "POST" and self.path in _POST_ROUTES)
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

    def _error(self, status: int, message: str, *, exists: bool = False) -> None:
        data = {"error": message, "exists": True} if exists else {"error": message}
        self._send(status, "application/json", json.dumps(data).encode("utf-8"))

    def do_GET(self) -> None:
        """Sert une des deux ressources embarquées."""
        filename, content_type = _ASSETS[self.path]
        self._send(200, content_type, files("chrysalide").joinpath(filename).read_bytes())

    def do_POST(self) -> None:
        """Authentifie et borne la requête avant de traiter l'action."""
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
        self._handle_post(length)

    def _handle_post(self, length: int) -> None:
        try:
            body = self.rfile.read(length)
            self._body_read = len(body)
            if self._body_read != length:
                raise NotebookFormatError("Le corps de la requête est incomplet.")
            payload = _json_body(body)
            notebook, project_dir = _input_paths(payload)
            if self.path == "/api/inspect":
                response = _summary_json(inspect_notebook(notebook, project_dir=project_dir))
            elif self.path == "/api/paths/check":
                response = json.dumps(
                    _check_path(payload.get("path"), Path(notebook), project_dir)
                ).encode("utf-8")
            elif self.path == "/api/deps/propose":
                response = json.dumps(_deps_proposals(payload, notebook, project_dir)).encode("utf-8")
            elif self.path == "/api/deps/write":
                response = json.dumps(_write_deps(payload, notebook, project_dir)).encode("utf-8")
            else:
                data = _paths_response(
                    payload, Path(notebook), project_dir, write=self.path == "/api/paths/write",
                )
                response = json.dumps(data).encode("utf-8")
        except _UiConflict as error:
            self._error(409, str(error), exists=error.exists)
        except (NotebookFormatError, LlmError) as error:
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
            self._send(200, "application/json", response)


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
