"""Tests de la validation des dépendances en ligne de commande."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from chrysalide import cli
from chrysalide.llm import LlmConfig


@pytest.fixture(autouse=True)
def sans_configuration_llm(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Un .env réel dans le dépôt ne doit pas configurer le LLM des tests.
    monkeypatch.chdir(tmp_path)
    for suffix in ("URL", "MODEL", "API_KEY", "TIMEOUT", "REASONING_EFFORT"):
        monkeypatch.delenv(f"CHRYSALIDE_LLM_{suffix}", raising=False)


@pytest.fixture
def notebook(tmp_path: Path) -> Callable[[str], Path]:
    def creer(source: str) -> Path:
        path = tmp_path / "exemple.ipynb"
        path.write_text(
            json.dumps({"nbformat": 4, "cells": [{"cell_type": "code", "source": source}]}),
            encoding="utf-8",
        )
        return path

    return creer


@pytest.fixture
def saisies(monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[str]]:
    monkeypatch.setattr(cli, "_is_interactive", lambda: True)

    def simuler(*answers: str) -> list[str]:
        responses = iter(answers)
        prompts = []

        def lire(prompt: str) -> str:
            prompts.append(prompt.strip())
            try:
                return next(responses)
            except StopIteration:
                raise EOFError from None

        monkeypatch.setattr("builtins.input", lire)
        return prompts

    return simuler


def test_tout_accepte_ecrit_les_paquets_dans_l_ordre_des_modules(
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    prompts = saisies("o", "o", "o")
    path = notebook("import yaml\nimport sklearn.ensemble\nimport PIL.Image\n")
    assert cli.main(["deps", str(path)]) == 0
    assert Path("requirements.txt").read_text(encoding="utf-8") == "pillow\nscikit-learn\npyyaml\n"
    assert prompts == ["Accepter ? [o = oui, n = non, m = modifier]"] * 3
    report = capsys.readouterr().out
    assert "LLM : non configuré (table et hypothèses)" in report
    assert (
        "\n\nModule importé : PIL\n"
        "Paquet à installer : pillow\n"
        "Proposé par : table de correspondances\n"
        "Raison : Correspondance connue.\n"
    ) in report
    assert (
        "requirements.txt écrit (3 paquets). Rien n'a été installé : pip install -r requirements.txt"
        in report
    )


def test_tout_refuse_n_ecrit_aucun_fichier(
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output = tmp_path / "requirements.txt"
    saisies("?", "n", "")
    assert cli.main(["deps", str(notebook("import PIL\nimport yaml")), "--output", str(output)]) == 0
    assert not output.exists()
    assert "Aucun paquet accepté, aucun fichier écrit." in capsys.readouterr().out


def test_affiche_le_nom_identique_comme_une_hypothese_a_verifier(
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    saisies("n")
    assert cli.main(["deps", str(notebook("import pandas"))]) == 0
    assert "Proposé par : hypothèse (même nom que le module), à vérifier" in capsys.readouterr().out


def test_modifier_redemande_un_nom_valide_et_ne_duplique_pas_le_paquet(
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output = tmp_path / "dependances.txt"
    saisies("o", "m", "pillow==10", "Pillow")
    path = notebook("import yaml\nimport PIL")
    assert cli.main(["deps", str(path), "--output", str(output)]) == 0
    assert output.read_text(encoding="utf-8") == "pillow\n"
    assert "Nom de paquet non conforme" in capsys.readouterr().out


def test_modifier_puis_entree_vide_refuse_le_paquet(
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output = tmp_path / "requirements.txt"
    prompts = saisies("m", "")
    assert cli.main(["deps", str(notebook("import yaml")), "--output", str(output)]) == 0
    assert not output.exists()
    assert prompts == ["Accepter ? [o = oui, n = non, m = modifier]", "Autre nom de paquet :"]
    assert "Aucun paquet accepté, aucun fichier écrit." in capsys.readouterr().out


def test_ctrl_c_pendant_les_questions_n_ecrit_rien(
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output = tmp_path / "requirements.txt"
    saisies()
    answers = iter(["o"])

    def lire(prompt: str) -> str:
        try:
            return next(answers)
        except StopIteration:
            raise KeyboardInterrupt from None

    monkeypatch.setattr("builtins.input", lire)
    path = notebook("import PIL\nimport yaml")
    assert cli.main(["deps", str(path), "--output", str(output)]) == 1
    assert not output.exists()
    assert "Interrompu, aucun fichier écrit." in capsys.readouterr().err


@pytest.mark.parametrize("confirmation", ["n", "", "o", None])
def test_ecrasement_requiert_un_oui_explicite(
    confirmation: str | None,
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    tmp_path: Path,
) -> None:
    output = tmp_path / "requirements.txt"
    output.write_text("deja-present\n", encoding="utf-8")
    prompts = saisies("o") if confirmation is None else saisies("o", confirmation)
    path = notebook("import yaml")
    assert cli.main(["deps", str(path), "--output", str(output)]) == int(confirmation is None)
    assert prompts[-1] == f"Écraser {output} ? [o/N]"
    expected = "pyyaml\n" if confirmation == "o" else "deja-present\n"
    assert output.read_text(encoding="utf-8") == expected


@pytest.mark.parametrize("chemin_indirect", [False, True])
def test_refuse_une_sortie_qui_designe_le_notebook_d_origine(
    chemin_indirect: bool,
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = notebook("import fitz")
    original = path.read_bytes()
    output = path
    if chemin_indirect:
        (path.parent / "sous").mkdir()
        output = path.parent / "sous" / ".." / path.name
    prompts = saisies()
    monkeypatch.setattr(cli, "llm_environ", lambda: pytest.fail("Configuration LLM lue"))
    monkeypatch.setattr(cli, "OpenAiCompatibleClient", lambda config: pytest.fail("LLM appelé"))

    with pytest.raises(SystemExit) as error:
        cli.main(["deps", str(path), "--output", str(output)])

    assert error.value.code == 2
    assert (
        "chrysalide deps: error: --output désigne le notebook d'origine, qui n'est jamais modifié."
        in capsys.readouterr().err
    )
    assert not prompts
    assert path.read_bytes() == original


@pytest.mark.parametrize("interactive", [False, True])
def test_entree_interrompue_n_ecrit_pas_les_acceptations_partielles(
    interactive: bool,
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output = tmp_path / "requirements.txt"
    prompts = saisies("o")
    monkeypatch.setattr(cli, "_is_interactive", lambda: interactive)
    path = notebook("import PIL\nimport yaml")
    assert cli.main(["deps", str(path), "--output", str(output)]) == 1
    assert not output.exists()
    assert len(prompts) == (2 if interactive else 0)
    reason = "Fin de saisie" if interactive else "Entrée non interactive"
    assert f"{reason}, aucun fichier écrit." in capsys.readouterr().err


def test_aucun_import_a_verifier_dans_le_contexte_du_projet(
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = tmp_path / "projet"
    project.mkdir()
    (project / "local.py").touch()
    output = tmp_path / "requirements.txt"
    prompts = saisies()
    path = notebook("import json\nimport local")
    assert cli.main(["deps", str(path), "--project-dir", str(project), "--output", str(output)]) == 0
    assert not prompts
    assert not output.exists()
    assert "Aucun import à vérifier, aucun fichier écrit." in capsys.readouterr().out


@pytest.mark.parametrize("via_fichier", [False, True])
def test_configuration_llm_invalide_sans_question(
    via_fichier: bool,
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if via_fichier:
        (tmp_path / ".env").write_text(
            "CHRYSALIDE_LLM_URL=file:///x\nCHRYSALIDE_LLM_MODEL=modele\n", encoding="utf-8"
        )
    else:
        monkeypatch.setenv("CHRYSALIDE_LLM_URL", "file:///x")
        monkeypatch.setenv("CHRYSALIDE_LLM_MODEL", "modele")
    output = tmp_path / "requirements.txt"
    prompts = saisies()
    with pytest.raises(SystemExit) as error:
        cli.main(["deps", str(notebook("import pandas")), "--output", str(output)])
    assert error.value.code == 2
    assert not prompts
    assert not output.exists()
    assert "CHRYSALIDE_LLM_URL doit utiliser http ou https." in capsys.readouterr().err


def test_affiche_la_proposition_llm_et_l_hote_sans_la_cle(
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class FauxClient:
        def __init__(self, config: LlmConfig) -> None:
            assert config.api_key == "cle-factice"

        def complete(self, prompt: str) -> str:
            return '[{"module":"fitz","package":"pymupdf","justification":"Paquet proposé."}]'

    monkeypatch.setattr(cli, "OpenAiCompatibleClient", FauxClient)
    monkeypatch.setenv("CHRYSALIDE_LLM_URL", "https://llm.example/v1")
    monkeypatch.setenv("CHRYSALIDE_LLM_MODEL", "modele")
    monkeypatch.setenv("CHRYSALIDE_LLM_API_KEY", "cle-factice")
    saisies("o")
    output = tmp_path / "requirements.txt"
    assert cli.main(["deps", str(notebook("import fitz")), "--output", str(output)]) == 0
    result = capsys.readouterr()
    assert "LLM : modele sur llm.example" in result.out
    assert (
        "\n\nModule importé : fitz\n"
        "Paquet à installer : pymupdf\n"
        "Proposé par : LLM, à vérifier\n"
        "Raison : Paquet proposé.\n"
    ) in result.out
    assert f"{output} écrit (1 paquet)." in result.out
    assert "cle-factice" not in result.out + result.err
    assert output.read_text(encoding="utf-8") == "pymupdf\n"


@pytest.mark.parametrize(
    ("answers", "expected"),
    [(("pycryptodome==3", "pycryptodome"), "pycryptodome\npymupdf\n"), (("",), "pymupdf\n")],
)
def test_module_abstenu_demande_un_nom_a_cote_d_un_module_accepte(
    answers: tuple[str, ...],
    expected: str,
    notebook: Callable[[str], Path],
    saisies: Callable[..., list[str]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class FauxClient:
        def __init__(self, config: LlmConfig) -> None:
            pass

        def complete(self, prompt: str) -> str:
            return json.dumps([
                {"module": "fitz", "package": "pymupdf", "justification": "Paquet proposé."},
                {"module": "Crypto", "package": None},
            ])

    monkeypatch.setattr(cli, "OpenAiCompatibleClient", FauxClient)
    monkeypatch.setenv("CHRYSALIDE_LLM_URL", "https://llm.example/v1")
    monkeypatch.setenv("CHRYSALIDE_LLM_MODEL", "modele")
    prompts = saisies(*answers, "o")
    output = tmp_path / "requirements.txt"
    assert cli.main(["deps", str(notebook("import fitz\nimport Crypto")), "--output", str(output)]) == 0
    assert output.read_text(encoding="utf-8") == expected
    assert prompts[:-1] == ["Nom du paquet (Entrée pour ignorer) :"] * len(answers)
    report = capsys.readouterr().out
    assert (
        "\n\nModule importé : Crypto\n"
        "Le LLM n'a pas trouvé de paquet : le module est peut-être un fichier local.\n"
    ) in report
    assert "Paquet à installer : Crypto" not in report


@pytest.mark.parametrize("invalid_json", [False, True])
def test_deps_signale_les_memes_erreurs_de_notebook_qu_inspect(
    invalid_json: bool, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "notebook.ipynb"
    if invalid_json:
        path.write_text("{", encoding="utf-8")
    errors = []
    for command in ("inspect", "deps"):
        with pytest.raises(SystemExit) as error:
            cli.main([command, str(path)])
        assert error.value.code == 2
        errors.append(capsys.readouterr().err)
    assert errors[0] == errors[1]
