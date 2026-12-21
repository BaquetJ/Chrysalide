import ast
import json
import re
from collections.abc import Iterator
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest

from chrysalide import cli, paths, ui
from chrysalide.cli import main
from chrysalide.llm import LlmConfig, LlmError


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


def _post_deps(
    server: ui._UiServer, action: str, notebook: Path, **kwargs: object,
) -> tuple[int, dict]:
    payload = json.dumps({"notebook": str(notebook), **kwargs}).encode()
    status, body = _request(
        server, "POST", f"/api/deps/{action}", payload,
        {"Content-Type": "application/json", "X-Chrysalide-Token": "jeton-de-test"},
    )
    return status, json.loads(body)


def test_propose_sans_creer_de_client(
    server: ui._UiServer, notebook: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ui, "llm_environ", lambda: {
        "CHRYSALIDE_LLM_URL": "https://llm.invalid/v1",
        "CHRYSALIDE_LLM_MODEL": "faux",
    })
    monkeypatch.setattr(ui, "OpenAiCompatibleClient", lambda _: pytest.fail("Client créé"))
    status, data = _post_deps(server, "propose", notebook, use_llm=False)
    assert status == 200
    assert data["llm"] == {"configured": True, "model": "faux", "host": "llm.invalid"}
    assert "warnings" not in data
    assert data["requirements_name"] == "requirements.txt"
    assert any(p["package"] == "pandas" and p["origin"] == "nom identique" for p in data["proposals"])


def test_demande_au_llm_exige_une_configuration(
    server: ui._UiServer, notebook: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ui, "llm_environ", dict)
    assert _post_deps(server, "propose", notebook, use_llm=True) == (
        400, {"error": "Le LLM n'est pas configuré."},
    )


def test_llm_ne_recoit_que_les_modules_hors_table(
    server: ui._UiServer, notebook: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, key = "https://llm.invalid/v1", "cle-factice-pour-les-tests"
    monkeypatch.setattr(ui, "llm_environ", lambda: {
        "CHRYSALIDE_LLM_URL": url, "CHRYSALIDE_LLM_MODEL": "faux", "CHRYSALIDE_LLM_API_KEY": key,
    })
    notebook.write_text(json.dumps({"nbformat": 4, "cells": [{
        "cell_type": "code", "source": "import yaml\nimport pandas\n# CODE_PRIVE\n",
    }]}), encoding="utf-8")
    prompts = []

    class FauxClient:
        def __init__(self, config: LlmConfig) -> None:
            assert config.api_key == key

        def complete(self, prompt: str) -> str:
            prompts.append(prompt)
            return json.dumps([{
                "module": "pandas", "package": "pandas", "justification": f"Justification {key} {url}",
            }])

    monkeypatch.setattr(ui, "OpenAiCompatibleClient", FauxClient)
    status, data = _post_deps(server, "propose", notebook, use_llm=True)
    assert status == 200
    (prompt,) = prompts
    assert json.loads(prompt.split("Modules : ", 1)[1]) == ["pandas"]
    assert not any(value in prompt for value in ("CODE_PRIVE", str(notebook), key, url, "yaml"))
    assert [(p["module"], p["origin"]) for p in data["proposals"]] == [
        ("pandas", "llm"), ("yaml", "table"),
    ]
    assert data["warnings"] == []
    assert key not in json.dumps(data) and url not in json.dumps(data)


def test_erreur_de_configuration_sans_afficher_la_cle(
    server: ui._UiServer, notebook: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    key = "cle-factice-mal-configuree"
    monkeypatch.setattr(ui, "llm_environ", lambda: {"CHRYSALIDE_LLM_API_KEY": key})

    def invalid_config(environ: dict[str, str]) -> LlmConfig:
        raise LlmError(f"Erreur de configuration : {environ['CHRYSALIDE_LLM_API_KEY']}")

    monkeypatch.setattr(ui.LlmConfig, "from_env", staticmethod(invalid_config))
    assert _post_deps(server, "propose", notebook, use_llm=False) == (
        400, {"error": "Erreur de configuration : [masqué]"},
    )


def test_ecrit_les_paquets_uniques_et_demande_confirmation_avant_remplacement(
    server: ui._UiServer, notebook: Path,
) -> None:
    project = notebook.parent / "projet"
    project.mkdir()
    output = project / "requirements.txt"
    assert _post_deps(
        server, "write", notebook, project_dir=str(project),
        packages=["Pandas.core", "pandas_CORE", "pyyaml"], overwrite=False,
    ) == (200, {"path": str(output), "count": 2})
    assert output.read_text(encoding="utf-8") == "Pandas.core\npyyaml\n"
    status, data = _post_deps(
        server, "write", notebook, project_dir=str(project), packages=["numpy"], overwrite=False,
    )
    assert status == 409 and data["exists"] is True
    assert output.read_text(encoding="utf-8") == "Pandas.core\npyyaml\n"
    old = project / "ancien.txt"
    old.hardlink_to(output)
    assert _post_deps(
        server, "write", notebook, project_dir=str(project), packages=["numpy"], overwrite=True,
    ) == (200, {"path": str(output), "count": 1})
    assert output.read_text(encoding="utf-8") == "numpy\n"
    assert old.read_text(encoding="utf-8") == "Pandas.core\npyyaml\n"


@pytest.mark.parametrize(("packages", "message"), [
    ([], "Choisissez entre 1 et 200 paquets."),
    (["x"] * 201, "Choisissez entre 1 et 200 paquets."),
    (["x" * 101], "Nom de paquet invalide : " + "x" * 101),
    (["pandas>=2"], "Nom de paquet invalide : pandas>=2"),
])
def test_refuse_les_listes_de_paquets_invalides(
    server: ui._UiServer, notebook: Path, packages: list[str], message: str,
) -> None:
    assert _post_deps(server, "write", notebook, packages=packages, overwrite=False) == (
        400, {"error": message},
    )
    assert not notebook.with_name("requirements.txt").exists()


def test_refuse_un_requirements_qui_designe_le_notebook(
    server: ui._UiServer, notebook: Path,
) -> None:
    original = notebook.read_bytes()
    notebook.with_name("requirements.txt").hardlink_to(notebook)
    status, data = _post_deps(server, "write", notebook, packages=["numpy"], overwrite=True)
    assert status == 400
    assert "désigne le notebook d'origine" in data["error"]
    assert notebook.read_bytes() == original


@pytest.mark.parametrize("action", ["propose", "write"])
def test_refuse_les_routes_deps_sans_jeton(server: ui._UiServer, action: str) -> None:
    assert _request(
        server, "POST", f"/api/deps/{action}", b"{}", {"Content-Type": "application/json"},
    )[0] == 403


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


@pytest.fixture
def notebook_paths(tmp_path: Path) -> Path:
    path = tmp_path / "analyse.ipynb"
    (tmp_path / "données.csv").touch()
    (tmp_path / "refus.csv").touch()
    path.write_text(json.dumps({
        "nbformat": 4,
        "cells": [
            {"cell_type": "markdown", "source": "Analyse"},
            {"cell_type": "code", "source": [
                'open("/home/projet-chrysalide-inexistant/données.csv")\n',
                'open("/home/projet-chrysalide-inexistant/refus.csv")\n',
                'open("/home/projet-chrysalide-inexistant/introuvable.csv")\n',
                "open(variable)",
            ]},
        ],
    }), encoding="utf-8")
    return path


def _post_paths(
    server: ui._UiServer, action: str, notebook: Path, **kwargs: object
) -> tuple[int, dict]:
    payload = {"notebook": str(notebook), "project_dir": str(notebook.parent), **kwargs}
    status, response = _request(
        server, "POST", f"/api/paths/{action}", json.dumps(payload).encode(),
        {"Content-Type": "application/json", "X-Chrysalide-Token": "jeton-de-test"},
    )
    return status, json.loads(response)


def test_ecrit_la_meme_copie_que_paths_sans_modifier_l_original(
    server: ui._UiServer, notebook_paths: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = notebook_paths.read_bytes()
    output = notebook_paths.with_name("analyse.chrysalide.ipynb")
    status, data = _post_paths(server, "propose", notebook_paths)
    assert status == 200
    assert data["sha256"] == sha256(original).hexdigest()
    assert data["copy_name"] == output.name
    assert data["proposals"][0] == {
        "id": 0, "cell_number": 2, "original": "/home/projet-chrysalide-inexistant/données.csv",
        "relative": "données.csv", "deduced": True,
        "before": ['open("/home/projet-chrysalide-inexistant/données.csv")'],
        "after": ['open("données.csv")'],
    }
    assert [(p["id"], p["relative"]) for p in data["proposals"]] == [
        (0, "données.csv"), (1, "refus.csv"), (2, None),
    ]
    assert not output.exists()
    alternative = output.with_name("autre.ipynb")
    status, report = _post_paths(
        server, "write", notebook_paths, sha256=data["sha256"], accepted=[0],
        overwrite=False, output=str(alternative), replacement="injecté",
    )
    assert status == 200
    assert report == {
        "path": str(output), "replacements": 1, "project_dir": str(notebook_paths.parent),
        "accepted": 1, "edited": 0,
        "missing_before": 3, "missing_after": 2, "dynamic": 1,
        "remaining": [
            {"expression": "'/home/projet-chrysalide-inexistant/introuvable.csv'", "cell_number": 2},
            {"expression": "'/home/projet-chrysalide-inexistant/refus.csv'", "cell_number": 2},
        ],
    }
    assert not alternative.exists()
    monkeypatch.setattr(cli, "_is_interactive", lambda: True)
    choices = iter(["o", "n"])
    monkeypatch.setattr("builtins.input", lambda _: next(choices))
    assert main(["paths", str(notebook_paths), "--output", str(alternative)]) == 0
    assert output.read_bytes() == alternative.read_bytes()
    assert notebook_paths.read_bytes() == original


@pytest.mark.parametrize("accepted", [[], [3], [0, 0], [2], [True], ["0"]])
def test_refuse_les_choix_invalides_sans_ecrire(
    server: ui._UiServer, notebook_paths: Path, accepted: list
) -> None:
    digest = sha256(notebook_paths.read_bytes()).hexdigest()
    status, data = _post_paths(server, "write", notebook_paths, sha256=digest, accepted=accepted)
    assert status == 400
    assert data["error"]
    assert not notebook_paths.with_name("analyse.chrysalide.ipynb").exists()


def test_refuse_une_analyse_perimee_sans_ecrire(server: ui._UiServer, notebook_paths: Path) -> None:
    digest = sha256(notebook_paths.read_bytes()).hexdigest()
    with notebook_paths.open("ab") as stream:
        stream.write(b"\n")
    status, data = _post_paths(server, "write", notebook_paths, sha256=digest, accepted=[0])
    assert status == 409
    assert data == {"error": "Le notebook a changé depuis l'analyse. Relancez l'analyse."}
    assert not notebook_paths.with_name("analyse.chrysalide.ipynb").exists()


def test_confirme_l_ecrasement_de_la_copie(server: ui._UiServer, notebook_paths: Path) -> None:
    original = notebook_paths.read_bytes()
    output = notebook_paths.with_name("analyse.chrysalide.ipynb")
    output.write_bytes(b"ancienne copie")
    payload = {"sha256": sha256(original).hexdigest(), "accepted": [0]}
    status, data = _post_paths(server, "write", notebook_paths, **payload, overwrite=False)
    assert status == 409
    assert data == {"error": "La copie existe déjà.", "exists": True}
    assert output.read_bytes() == b"ancienne copie"
    assert _post_paths(server, "write", notebook_paths, **payload, overwrite=True)[0] == 200
    assert 'open("données.csv")\n' in json.loads(output.read_bytes())["cells"][1]["source"]
    assert notebook_paths.read_bytes() == original


@pytest.mark.parametrize("overwrite", [False, True])
def test_refuse_une_copie_qui_designe_l_original(
    server: ui._UiServer, notebook_paths: Path, overwrite: bool
) -> None:
    original = notebook_paths.read_bytes()
    output = notebook_paths.with_name("analyse.chrysalide.ipynb")
    output.hardlink_to(notebook_paths)
    status, data = _post_paths(
        server, "write", notebook_paths, sha256=sha256(original).hexdigest(), accepted=[0],
        overwrite=overwrite,
    )
    assert status == 400
    assert "désigne le notebook d'origine" in data["error"]
    assert output.samefile(notebook_paths)
    assert notebook_paths.read_bytes() == original


@pytest.mark.parametrize("action", ["propose", "write", "check"])
@pytest.mark.parametrize("override", [
    {"X-Chrysalide-Token": "incorrect"}, {"Host": "localhost"},
])
def test_protege_les_routes_paths(
    server: ui._UiServer, action: str, override: dict[str, str]
) -> None:
    headers = {"Content-Type": "application/json", "X-Chrysalide-Token": "jeton-de-test", **override}
    status, _ = _request(server, "POST", f"/api/paths/{action}", b"{}", headers)
    assert status == 403


def test_verifie_les_emplacements_sans_ecrire(server: ui._UiServer, notebook: Path) -> None:
    project = notebook.parent / "Mon projet"
    data = project / "donnees"
    data.mkdir(parents=True)
    (data / "ventes.csv").touch()
    original = notebook.read_bytes()
    entries = set(notebook.parent.rglob("*"))

    for project_dir, path, kind in [
        (str(project), "donnees/ventes.csv", "file"),
        (str(project), "donnees", "dir"),
        ("", "Mon projet/donnees/ventes.csv", "file"),
        (str(project), "absent.csv", None),
    ]:
        assert _post_paths(server, "check", notebook, project_dir=project_dir, path=path) == (
            200, {"exists": kind is not None, "kind": kind},
        )
    assert notebook.read_bytes() == original
    assert set(notebook.parent.rglob("*")) == entries


def test_un_nom_trop_long_est_introuvable(server: ui._UiServer, notebook: Path) -> None:
    assert _post_paths(server, "check", notebook, path="a" * 300) == (
        200, {"exists": False, "kind": None},
    )


def test_refuse_la_verification_sans_jeton(server: ui._UiServer, notebook: Path) -> None:
    body = json.dumps({"notebook": str(notebook), "path": "."}).encode()
    status, _ = _request(
        server, "POST", "/api/paths/check", body, {"Content-Type": "application/json"},
    )
    assert status == 403


@pytest.mark.parametrize("path", ["", "a" * 501, "a\x85b", "\ud800"])
def test_refuse_un_emplacement_invalide_a_verifier(
    server: ui._UiServer, notebook: Path, path: str
) -> None:
    status, data = _post_paths(server, "check", notebook, path=path)
    assert status == 400
    assert "Le chemin saisi" in data["error"]


def test_borne_la_taille_de_la_verification(server: ui._UiServer, notebook: Path) -> None:
    body = json.dumps({"notebook": str(notebook), "path": "."}).encode().ljust(64 * 1024)
    headers = {"Content-Type": "application/json", "X-Chrysalide-Token": "jeton-de-test"}
    assert _request(server, "POST", "/api/paths/check", body, headers)[0] == 200
    assert _request(server, "POST", "/api/paths/check", body + b" ", headers)[0] == 413


def test_ecrit_les_chemins_modifies_meme_introuvables(
    server: ui._UiServer, notebook_paths: Path
) -> None:
    original = notebook_paths.read_bytes()
    status, report = _post_paths(
        server, "write", notebook_paths, sha256=sha256(original).hexdigest(), accepted=[1],
        edited=[{"id": 0, "path": "mon chemin.csv"}, {"id": 2, "path": "ailleurs/données.csv"}],
    )
    assert status == 200
    assert (report["accepted"], report["edited"], report["replacements"]) == (1, 2, 3)
    copy = Path(report["path"])
    assert json.loads(copy.read_bytes())["cells"][1]["source"] == [
        'open("mon chemin.csv")\n', 'open("refus.csv")\n',
        'open("ailleurs/données.csv")\n', "open(variable)",
    ]
    assert notebook_paths.read_bytes() == original


def test_le_chemin_saisi_reste_un_litteral_python(server: ui._UiServer, notebook_paths: Path) -> None:
    path = 'a"); print("ceci reste du texte"); # \'\\b'
    status, report = _post_paths(
        server, "write", notebook_paths, sha256=sha256(notebook_paths.read_bytes()).hexdigest(),
        accepted=[], edited=[{"id": 0, "path": path}],
    )
    assert status == 200
    source = json.loads(Path(report["path"]).read_bytes())["cells"][1]["source"]
    tree = ast.parse("".join(source))
    assert len(tree.body) == 4
    first = tree.body[0]
    assert isinstance(first, ast.Expr) and isinstance(first.value, ast.Call)
    assert ast.literal_eval(first.value.args[0]) == path
    assert not any(isinstance(node, ast.Name) and node.id == "print" for node in ast.walk(tree))


@pytest.mark.parametrize("path", ["", "a\nb", "a\rb", "a\0b", "a\x85b", "a" * 501])
def test_refuse_un_chemin_saisi_invalide_sans_ecrire(
    server: ui._UiServer, notebook_paths: Path, path: str
) -> None:
    status, data = _post_paths(
        server, "write", notebook_paths, sha256=sha256(notebook_paths.read_bytes()).hexdigest(),
        edited=[{"id": 2, "path": path}],
    )
    assert status == 400
    assert "Le chemin saisi" in data["error"]
    assert not notebook_paths.with_name("analyse.chrysalide.ipynb").exists()


def test_refuse_un_chemin_accepte_et_modifie_sans_ecrire(
    server: ui._UiServer, notebook_paths: Path
) -> None:
    status, data = _post_paths(
        server, "write", notebook_paths, sha256=sha256(notebook_paths.read_bytes()).hexdigest(),
        accepted=[0], edited=[{"id": 0, "path": "autre.csv"}],
    )
    assert status == 400
    assert "deux fois" in data["error"]
    assert not notebook_paths.with_name("analyse.chrysalide.ipynb").exists()


def test_refuse_une_cellule_devenue_inanalysable_sans_ecrire(
    server: ui._UiServer, notebook_paths: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(paths, "replace_paths", lambda *_: "open(")
    status, data = _post_paths(
        server, "write", notebook_paths, sha256=sha256(notebook_paths.read_bytes()).hexdigest(),
        edited=[{"id": 0, "path": "autre.csv"}],
    )
    assert status == 400
    assert data == {"error": "Le remplacement rend la cellule 2 invalide."}
    assert not notebook_paths.with_name("analyse.chrysalide.ipynb").exists()
