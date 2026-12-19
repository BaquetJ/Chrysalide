import json
import re
from collections.abc import Iterator
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest

from chrysalide import ui
from chrysalide.cli import main


@pytest.fixture
def server() -> Iterator[ui._UiServer]:
    with ui._UiServer("jeton-de-test") as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def notebook(tmp_path: Path) -> Path:
    path = tmp_path / "Mon notebook.ipynb"
    path.write_text(json.dumps({
        "nbformat": 4,
        "cells": [
            {
                "cell_type": "code",
                "source": (
                    "%matplotlib inline\n"
                    "import pandas\n"
                    "import helper\n"
                    "open('absent.csv')\n"
                    "open('present.csv')\n"
                    "open(chemin)\n"
                    "pandas.read_csv('https://example.invalid/ventes.csv')\n"
                ),
            },
            {"cell_type": "code", "source": "%%bash\nls"},
        ],
    }), encoding="utf-8")
    return path


def _request(
    server: ui._UiServer,
    method: str,
    path: str,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes]:
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=2)
    try:
        connection.request(method, path, body, headers or {})
        response = connection.getresponse()
        assert response.getheader("Content-Security-Policy") == (
            "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        )
        assert response.getheader("X-Content-Type-Options") == "nosniff"
        assert response.getheader("Referrer-Policy") == "no-referrer"
        assert response.getheader("Cache-Control") == "no-store"
        assert not any(name.lower().startswith("access-control-") for name, _ in response.headers.items())
        return response.status, response.read()
    finally:
        connection.close()


def _post(
    server: ui._UiServer, body: bytes, **overrides: str
) -> tuple[int, bytes]:
    headers = {"Content-Type": "application/json", "X-Chrysalide-Token": "jeton-de-test"}
    headers.update(overrides)
    return _request(server, "POST", "/api/inspect", body, headers)


def test_inspecte_sans_modifier_le_notebook(server: ui._UiServer, notebook: Path) -> None:
    original = notebook.read_bytes()
    project = notebook.parent / "Mon projet"
    project.mkdir()
    (project / "present.csv").touch()
    (project / "helper.py").touch()
    body = json.dumps({
        "notebook": f'  "{notebook}"  ',
        "project_dir": f' "{project}" ',
    }).encode()

    status, response = _post(server, body)

    assert status == 200
    summary = json.loads(response)
    assert summary["path"] == str(notebook)
    assert summary["project_dir"] == str(project)
    assert summary["analyzed_code_cells"] == 1
    assert summary["unanalyzed_code_cells"] == 1
    assert summary["ignored_ipython_lines"] == 1
    assert summary["other_modules"] == ["pandas"]
    assert summary["project_modules"] == ["helper"]
    assert {
        (
            item["expression"], item["operation"], item["cell_number"],
            item["availability"], item["remote"],
        )
        for item in summary["file_references"]
    } == {
        ("'absent.csv'", "lecture", 1, "absent à l'emplacement vérifié", False),
        ("'present.csv'", "lecture", 1, "présent à l'emplacement vérifié", False),
        ("chemin", "lecture", 1, "chemin dynamique, non vérifié", False),
        ("'https://example.invalid/ventes.csv'", "lecture", 1, ui.REMOTE_FILE_AVAILABILITY, True),
    }
    assert notebook.read_bytes() == original


@pytest.mark.parametrize("headers", [
    {"Content-Type": "application/json"},
    {"Content-Type": "application/json", "X-Chrysalide-Token": "autre-jeton"},
    {"Content-Type": "application/json", "X-Chrysalide-Token": "jeton-de-test", "Host": "localhost"},
])
def test_refuse_un_post_non_autorise(server: ui._UiServer, headers: dict[str, str]) -> None:
    status, _ = _request(server, "POST", "/api/inspect", b"{}", headers)
    assert status == 403


def test_refuse_un_hote_incorrect_meme_pour_la_page(server: ui._UiServer) -> None:
    status, _ = _request(server, "GET", "/", headers={"Host": "localhost"})
    assert status == 403


@pytest.mark.parametrize(("method", "path"), [("GET", "/inconnu"), ("POST", "/inconnu")])
def test_renvoie_404_pour_une_route_inconnue(server: ui._UiServer, method: str, path: str) -> None:
    status, _ = _request(server, method, path)
    assert status == 404


def test_refuse_un_corps_de_plus_de_64_ko(server: ui._UiServer, notebook: Path) -> None:
    body = json.dumps({"notebook": str(notebook)}).encode().ljust(64 * 1024)
    assert _post(server, body)[0] == 200
    assert _post(server, body + b" ")[0] == 413


def test_refuse_un_type_de_contenu_non_json(server: ui._UiServer) -> None:
    status, _ = _post(server, b"{}", **{"Content-Type": "text/plain"})
    assert status == 415


@pytest.mark.parametrize(("status_attendu", "headers"), [
    (403, {
        "Host": "localhost",
        "Content-Type": "application/json",
        "X-Chrysalide-Token": "jeton-de-test",
    }),
    (403, {"Content-Type": "application/json"}),
    (415, {"Content-Type": "text/plain", "X-Chrysalide-Token": "jeton-de-test"}),
    (413, {"Content-Type": "application/json", "X-Chrysalide-Token": "jeton-de-test"}),
], ids=["hote", "jeton", "type", "taille"])
def test_repond_apres_avoir_refuse_un_gros_corps(
    server: ui._UiServer, status_attendu: int, headers: dict[str, str]
) -> None:
    status, _ = _request(server, "POST", "/api/inspect", b"x" * (900 * 1024), headers)
    assert status == status_attendu


def test_signale_les_erreurs_de_saisie_et_continue(server: ui._UiServer, notebook: Path) -> None:
    invalid = notebook.with_name("invalide.ipynb")
    invalid.write_text("pas un notebook", encoding="utf-8")
    for body, message in (
        (b"{", "n'est pas un JSON valide"),
        (b"[]", "objet JSON"),
        (b'{"notebook": 1}', "doivent être du texte"),
        (b'{"notebook": " "}', "Indiquez le chemin"),
        (json.dumps({"notebook": str(invalid)}).encode(), "n'est pas un JSON valide"),
    ):
        status, response = _post(server, body)
        assert status == 400
        assert message in json.loads(response)["error"]
        assert b"Traceback" not in response

    missing = notebook.with_name("absent.ipynb")
    for payload in (
        {"notebook": str(missing)},
        {"notebook": str(notebook), "project_dir": str(missing)},
    ):
        status, response = _post(server, json.dumps(payload).encode())
        assert status == 400
        assert json.loads(response) == {
            "error": f"Introuvable : {missing}. "
            "Vérifiez l'emplacement du notebook et du dossier du projet."
        }

    body = json.dumps({"notebook": str(notebook), "project_dir": " "}).encode()
    status, response = _post(server, body)
    assert status == 200
    assert json.loads(response)["project_dir"] == str(notebook.parent)


def test_ne_journalise_pas_les_requetes(
    server: ui._UiServer, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _request(server, "GET", "/")[0] == 200
    assert _request(server, "GET", "/inconnu")[0] == 404
    assert capsys.readouterr().err == ""


def test_sert_une_page_sans_ressources_externes(server: ui._UiServer) -> None:
    status, html = _request(server, "GET", "/")
    assert status == 200
    assert b'<script src="/ui.js" defer>' in html
    status, script = _request(server, "GET", "/ui.js")
    assert status == 200
    assert b"innerHTML" not in script
    assert not re.search(rb"""(?:\b\w+://|["'`]//)""", html + script)


@pytest.mark.parametrize("args", [[], ["échantillon & #.ipynb", "--project-dir", "dossier + données"]])
def test_la_commande_ouvre_l_adresse_et_s_arrete_sur_ctrl_c(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], args: list[str]
) -> None:
    opened = []

    def open_browser(address: str) -> bool:
        opened.append(address)
        return True

    def interrupt(server: ui._UiServer) -> None:
        url = urlsplit(opened[0])
        assert (url.scheme, url.hostname, url.port, url.path, url.query) == (
            "http", "127.0.0.1", server.server_port, "/", "",
        )
        fragment = parse_qs(url.fragment, keep_blank_values=True)
        assert fragment["token"] == [server.token.decode("ascii")]
        assert fragment["notebook"] == [args[0] if args else ""]
        assert fragment["project_dir"] == [args[2] if args else ""]
        raise KeyboardInterrupt

    monkeypatch.setattr(ui.webbrowser, "open", open_browser)
    monkeypatch.setattr(ui._UiServer, "serve_forever", interrupt)

    assert main(["ui", *args]) == 0
    assert len(opened) == 1
    assert opened[0] in capsys.readouterr().out
