"""Tests du remplacement des chemins en ligne de commande."""

import json
from collections.abc import Callable
from pathlib import Path, PurePath, PurePosixPath

import pytest

from chrysalide import cli, paths

PROJET = "/home/alex/projet"


@pytest.fixture
def projet_fictif(monkeypatch: pytest.MonkeyPatch) -> None:
    # tmp_path est sous /tmp en CI, que propose_paths ne détecte pas : on fixe un projet fictif.
    propose_paths = paths.propose_paths

    def proposer(source: str, project_dir: PurePath) -> tuple[paths.PathProposal, ...]:
        return propose_paths(source, PurePosixPath(PROJET))

    monkeypatch.setattr(paths, "propose_paths", proposer)


@pytest.fixture
def notebook(tmp_path: Path) -> Callable[..., Path]:
    def creer(*sources: str | list[str]) -> Path:
        cells = [
            {
                "cell_type": "code",
                "execution_count": 1,
                "metadata": {"tags": ["étiquette"]},
                "outputs": [{"output_type": "stream", "name": "stdout", "text": ["ok\n"]}],
                "source": source,
            }
            for source in sources
        ]
        document = {"nbformat": 4, "nbformat_minor": 5, "metadata": {"auteur": "Zoé"}, "cells": cells}
        path = tmp_path / "exemple.ipynb"
        path.write_text(json.dumps(document, indent=1, ensure_ascii=False), encoding="utf-8")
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


def _cellules(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["cells"]


@pytest.mark.usefixtures("projet_fictif")
def test_un_remplacement_accepte_un_refuse_dans_une_cellule_en_liste(
    notebook: Callable[..., Path],
    saisies: Callable[..., list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = notebook(
        "x = 1",
        [
            f'a = lire("{PROJET}/data/a.csv")\n',
            f"b = lire('{PROJET}/data/b.csv')",
        ],
    )
    original = path.read_bytes()
    prompts = saisies("o", "n")
    assert cli.main(["paths", str(path)]) == 0
    assert prompts == ["Accepter ? [o = oui, n = non]"] * 2
    report = capsys.readouterr().out
    assert "à vérifier" not in report
    assert (
        f'\nCellule 2\n- a = lire("{PROJET}/data/a.csv")\n+ a = lire("data/a.csv")\n' in report
    )
    output = path.with_name("exemple.chrysalide.ipynb")
    assert "exemple.chrysalide.ipynb écrit (1 remplacement)." in report
    assert path.read_bytes() == original
    before, after = _cellules(path), _cellules(output)
    assert after[0] == before[0]
    assert after[1]["source"] == ['a = lire("data/a.csv")\n', f"b = lire('{PROJET}/data/b.csv')"]
    assert {key: value for key, value in after[1].items() if key != "source"} == {
        key: value for key, value in before[1].items() if key != "source"
    }


@pytest.mark.usefixtures("projet_fictif")
def test_source_en_texte_avec_accents(
    notebook: Callable[..., Path],
    saisies: Callable[..., list[str]],
    tmp_path: Path,
) -> None:
    path = notebook(f'# Données été\nventes = lire(r"{PROJET}/données/été.csv")')
    output = tmp_path / "copie.ipynb"
    saisies("o")
    assert cli.main(["paths", str(path), "--output", str(output)]) == 0
    (cell,) = _cellules(output)
    assert cell["source"] == '# Données été\nventes = lire(r"données/été.csv")'
    assert "été" in output.read_text(encoding="utf-8")
    assert json.loads(output.read_text(encoding="utf-8"))["metadata"] == {"auteur": "Zoé"}


def test_chemin_hors_du_projet_liste_sans_question(
    notebook: Callable[..., Path],
    saisies: Callable[..., list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = notebook('lire("/home/alex/autre/data.csv")')
    prompts = saisies()
    assert cli.main(["paths", str(path)]) == 0
    assert not prompts
    report = capsys.readouterr().out
    assert (
        "Cellule 1 : /home/alex/autre/data.csv : "
        "hors du dossier du projet, à remplacer à la main." in report
    )
    assert "Aucun remplacement accepté, aucun fichier écrit." in report
    assert not path.with_name("exemple.chrysalide.ipynb").exists()


@pytest.mark.usefixtures("projet_fictif")
def test_tout_refuse_n_ecrit_aucun_fichier(
    notebook: Callable[..., Path],
    saisies: Callable[..., list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = notebook(f'lire("{PROJET}/a.csv")\nlire("{PROJET}/b.csv")')
    saisies("n", "")
    assert cli.main(["paths", str(path)]) == 0
    assert "Aucun remplacement accepté, aucun fichier écrit." in capsys.readouterr().out
    assert not path.with_name("exemple.chrysalide.ipynb").exists()


@pytest.mark.usefixtures("projet_fictif")
def test_refuse_une_sortie_qui_designe_l_original(
    notebook: Callable[..., Path],
    saisies: Callable[..., list[str]],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = notebook(f'lire("{PROJET}/a.csv")')
    original = path.read_bytes()
    (tmp_path / "sous").mkdir()
    prompts = saisies("o")
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["paths", str(path), "--output", str(tmp_path / "sous" / ".." / path.name)])
    assert exit_info.value.code == 2
    assert not prompts
    assert "désigne le notebook d'origine" in capsys.readouterr().err
    assert path.read_bytes() == original


@pytest.mark.usefixtures("projet_fictif")
def test_sortie_existante_non_ecrasee_si_refus(
    notebook: Callable[..., Path],
    saisies: Callable[..., list[str]],
) -> None:
    path = notebook(f'lire("{PROJET}/a.csv")')
    output = path.with_name("exemple.chrysalide.ipynb")
    output.write_text("deja-present", encoding="utf-8")
    prompts = saisies("o", "n")
    assert cli.main(["paths", str(path)]) == 0
    assert prompts[-1] == f"Écraser {output} ? [o/N]"
    assert output.read_text(encoding="utf-8") == "deja-present"


def test_chemin_deduit_signale_avant_confirmation_et_ecrit_dans_la_copie(
    notebook: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = notebook('lire("/home/alice/autre/data/ventes.csv")')
    original = path.read_bytes()
    data = path.parent / "data"
    data.mkdir()
    (data / "ventes.csv").touch()

    def accepter(prompt: str) -> str:
        assert prompt.strip() == "Accepter ? [o = oui, n = non]"
        assert (
            '+ lire("data/ventes.csv")\n'
            "Déduit de la fin du chemin, trouvée dans le projet : à vérifier.\n"
        ) in capsys.readouterr().out
        return "o"

    monkeypatch.setattr(cli, "_is_interactive", lambda: True)
    monkeypatch.setattr("builtins.input", accepter)
    assert cli.main(["paths", str(path)]) == 0
    (cell,) = _cellules(path.with_name("exemple.chrysalide.ipynb"))
    assert cell["source"] == 'lire("data/ventes.csv")'
    assert path.read_bytes() == original


def test_chemin_deduit_sans_entree_interactive_n_ecrit_aucun_fichier(
    notebook: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = notebook('lire("/home/alice/autre/ventes.csv")')
    original = path.read_bytes()
    (path.parent / "ventes.csv").touch()
    monkeypatch.setattr(cli, "_is_interactive", lambda: False)

    assert cli.main(["paths", str(path)]) == 1
    assert "Entrée non interactive, aucun fichier écrit." in capsys.readouterr().err
    assert not path.with_name("exemple.chrysalide.ipynb").exists()
    assert path.read_bytes() == original


def test_bilan_chemin_deduit_sans_fichier_encore_absent(
    notebook: Callable[..., Path],
    saisies: Callable[..., list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = notebook('pd.read_csv("/home/alice/autre/ventes.csv")')
    (path.parent / "ventes.csv").touch()
    saisies("o")

    assert cli.main(["paths", str(path)]) == 0
    assert capsys.readouterr().out.endswith(
        "Vérification de la copie (analyse statique, sans l'exécuter) :\n"
        "  Fichiers lus absents : 1 avant, 0 après\n"
    )


def test_bilan_liste_seulement_la_lecture_hors_projet_encore_absente(
    notebook: Callable[..., Path],
    saisies: Callable[..., list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = notebook(
        'pd.read_csv("/home/alice/autre/ventes.csv")',
        'pd.read_csv("/home/alice/partage/clients.csv")\n'
        'ventes.to_csv("synthese.csv")',
    )
    (path.parent / "ventes.csv").touch()
    saisies("o")

    assert cli.main(["paths", str(path)]) == 0
    report = capsys.readouterr().out
    assert report.count("Vérification de la copie") == 1
    assert report.endswith(
        "  Fichiers lus absents : 2 avant, 1 après\n"
        "  - '/home/alice/partage/clients.csv' (cellule 2)\n"
    )


def test_bilan_de_la_copie_deplacee_garde_le_dossier_du_projet(
    notebook: Callable[..., Path],
    saisies: Callable[..., list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = notebook('pd.read_csv("/home/alice/autre/ventes.csv")')
    project = path.parent / "projet"
    project.mkdir()
    (project / "ventes.csv").touch()
    output = path.parent / "sortie" / "copie.ipynb"
    output.parent.mkdir()
    saisies("o")

    assert cli.main(
        ["paths", str(path), "--project-dir", str(project), "--output", str(output)]
    ) == 0
    assert capsys.readouterr().out.endswith("  Fichiers lus absents : 1 avant, 0 après\n")
    assert output.is_file()


def test_bilan_compte_les_chemins_dynamiques_en_lecture_et_en_ecriture(
    notebook: Callable[..., Path],
    saisies: Callable[..., list[str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = notebook(
        'pd.read_csv("/home/alice/autre/ventes.csv")\n'
        'pd.read_csv(entree)\n'
        'ventes.to_csv(sortie)',
    )
    (path.parent / "ventes.csv").touch()
    saisies("o")

    assert cli.main(["paths", str(path)]) == 0
    assert capsys.readouterr().out.endswith(
        "  Fichiers lus absents : 1 avant, 0 après\n"
        "  Chemins dynamiques, non vérifiés : 2\n"
    )


@pytest.mark.parametrize("reponses", [("n",), ("o", "n")])
def test_pas_de_bilan_si_la_copie_existante_reste_inchangee(
    notebook: Callable[..., Path],
    saisies: Callable[..., list[str]],
    capsys: pytest.CaptureFixture[str],
    reponses: tuple[str, ...],
) -> None:
    path = notebook('pd.read_csv("/home/alice/autre/ventes.csv")')
    (path.parent / "ventes.csv").touch()
    output = path.with_name("exemple.chrysalide.ipynb")
    output.write_text("deja-present", encoding="utf-8")
    saisies(*reponses)

    assert cli.main(["paths", str(path)]) == 0
    assert "Vérification de la copie" not in capsys.readouterr().out
    assert output.read_text(encoding="utf-8") == "deja-present"
