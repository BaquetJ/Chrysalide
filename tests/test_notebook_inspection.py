import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

from chrysalide.cli import main
from chrysalide.notebook import NotebookFormatError, inspect_notebook


class InspectNotebookTests(unittest.TestCase):
    def write_notebook(self, directory: str, notebook: object) -> Path:
        path = Path(directory) / "example.ipynb"
        path.write_text(json.dumps(notebook), encoding="utf-8")
        return path

    def test_counts_cell_types_and_saved_outputs(self) -> None:
        notebook = {
            "nbformat": 4,
            "cells": [
                {"cell_type": "markdown", "source": ["# Analysis"]},
                {
                    "cell_type": "code",
                    "source": ["print('hello')"],
                    "outputs": [{"output_type": "stream"}],
                },
                {"cell_type": "code", "source": "", "outputs": []},
                {"cell_type": "raw", "source": "notes"},
            ],
        }

        with tempfile.TemporaryDirectory() as directory:
            summary = inspect_notebook(self.write_notebook(directory, notebook))

        self.assertEqual(summary.total_cells, 4)
        self.assertEqual(summary.code_cells, 2)
        self.assertEqual(summary.markdown_cells, 1)
        self.assertEqual(summary.raw_cells, 1)
        self.assertEqual(summary.code_cells_with_outputs, 1)

    def test_detects_imports_and_file_references_without_execution(self) -> None:
        notebook = {
            "nbformat": 4,
            "cells": [
                {
                    "cell_type": "code",
                    "source": [
                        "import pandas as pd\n",
                        "from pathlib import Path\n",
                        "DATA_DIR = Path('data')\n",
                        "df = pd.read_csv(DATA_DIR / 'train.csv')\n",
                        "df.to_csv('result.csv')\n",
                        "with open('settings.json', mode='r') as stream:\n",
                        "    config = stream.read()\n",
                    ],
                    "outputs": [],
                }
            ],
        }

        with tempfile.TemporaryDirectory() as directory:
            summary = inspect_notebook(self.write_notebook(directory, notebook))

        self.assertEqual(summary.imported_modules, ("pandas", "pathlib"))
        self.assertCountEqual(
            [
                (reference.operation, reference.expression, reference.cell_number)
                for reference in summary.file_references
            ],
            [
                ("lecture", "DATA_DIR / 'train.csv'", 1),
                ("écriture", "'result.csv'", 1),
                ("lecture", "'settings.json'", 1),
            ],
        )

    def test_reports_cells_with_non_python_syntax(self) -> None:
        notebook = {
            "nbformat": 4,
            "cells": [
                {"cell_type": "code", "source": ["%%bash\n", "ls\n"], "outputs": []},
                {"cell_type": "code", "source": ["import json"], "outputs": []},
            ],
        }

        with tempfile.TemporaryDirectory() as directory:
            summary = inspect_notebook(self.write_notebook(directory, notebook))

        self.assertEqual(summary.unanalyzed_code_cells, 1)
        self.assertEqual(summary.imported_modules, ("json",))

    def test_finds_imports_after_ipython_lines_and_reports_them(self) -> None:
        notebook = {
            "nbformat": 4,
            "cells": [
                {
                    "cell_type": "code",
                    "source": ["%matplotlib inline\n", "!pip install pandas\n", "import pandas\n"],
                    "outputs": [],
                },
            ],
        }

        with tempfile.TemporaryDirectory() as directory:
            path = self.write_notebook(directory, notebook)
            summary = inspect_notebook(path)
            output = io.StringIO()
            with redirect_stdout(output):
                main(["inspect", str(path)])

        self.assertEqual(summary.unanalyzed_code_cells, 0)
        self.assertEqual(summary.ignored_ipython_lines, 2)
        self.assertEqual(summary.imported_modules, ("pandas",))
        self.assertIn("Lignes IPython ignorées (%, !, ?), contenu non analysé : 2", output.getvalue())

    def test_classifies_imports_and_checks_literal_paths_next_to_notebook(self) -> None:
        notebook = {
            "nbformat": 4,
            "cells": [
                {
                    "cell_type": "code",
                    "source": [
                        "import json\n",
                        "import pandas as pd\n",
                        "from local_package.tools import run\n",
                        "from pathlib import Path\n",
                        "DATA_DIR = Path('data')\n",
                        "df = pd.read_csv(DATA_DIR / 'train.csv')\n",
                        "df.to_csv('result.csv')\n",
                        "pd.read_csv(get_data_path())\n",
                    ],
                    "outputs": [],
                }
            ],
        }

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "local_package").mkdir()
            (root / "data").mkdir()
            (root / "data" / "train.csv").write_text("text\n", encoding="utf-8")
            summary = inspect_notebook(self.write_notebook(directory, notebook))

        self.assertEqual(summary.standard_modules, ("json", "pathlib"))
        self.assertEqual(summary.project_modules, ("local_package.tools",))
        self.assertEqual(summary.other_modules, ("pandas",))
        references = {
            reference.expression: reference.availability
            for reference in summary.file_references
        }
        self.assertEqual(
            references["DATA_DIR / 'train.csv'"],
            "présent à l'emplacement vérifié",
        )
        self.assertEqual(
            references["'result.csv'"],
            "absent à l'emplacement vérifié",
        )
        self.assertEqual(
            references["get_data_path()"],
            "chemin dynamique, non vérifié",
        )

    def test_does_not_reuse_a_path_alias_after_dynamic_reassignment(self) -> None:
        notebook = {
            "nbformat": 4,
            "cells": [
                {
                    "cell_type": "code",
                    "source": [
                        "from pathlib import Path\n",
                        "DATA_DIR = Path('data')\n",
                        "DATA_DIR = find_data_dir()\n",
                        "import pandas as pd\n",
                        "pd.read_csv(DATA_DIR / 'train.csv')\n",
                    ],
                    "outputs": [],
                }
            ],
        }

        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "data").mkdir()
            summary = inspect_notebook(self.write_notebook(directory, notebook))

        self.assertEqual(
            summary.file_references[0].availability,
            "chemin dynamique, non vérifié",
        )

    def test_project_directory_overrides_notebook_context_without_execution(self) -> None:
        notebook = {
            "nbformat": 4,
            "cells": [{
                "cell_type": "code",
                "source": (
                    "import local_module\n"
                    "from local_package.tools import run\n"
                    "import pandas as pd\n"
                    "pd.read_csv('data.csv')\n"
                    "raise RuntimeError('must not execute')\n"
                ),
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            notebooks = root / "notebooks"
            notebooks.mkdir()
            path = self.write_notebook(str(notebooks), notebook)
            original = path.read_bytes()
            (root / "data.csv").write_text("text\n", encoding="utf-8")
            (root / "local_module.py").write_text(
                "raise RuntimeError('must not import')", encoding="utf-8"
            )
            (root / "local_package").mkdir()
            cwd = Path.cwd()

            default = inspect_notebook(path)
            summary = inspect_notebook(path, project_dir=root)

            self.assertEqual(default.project_dir, notebooks.resolve())
            self.assertEqual(default.project_modules, ())
            self.assertEqual(
                default.file_references[0].availability, "absent à l'emplacement vérifié"
            )
            self.assertEqual(summary.project_dir, root.resolve())
            self.assertEqual(
                summary.project_modules, ("local_module", "local_package.tools")
            )
            self.assertEqual(summary.other_modules, ("pandas",))
            self.assertEqual(
                summary.file_references[0].availability, "présent à l'emplacement vérifié"
            )
            self.assertEqual(Path.cwd(), cwd)
            self.assertEqual(path.read_bytes(), original)

    def test_project_context_does_not_change_absolute_file_paths(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data_path = root / "data.csv"
            data_path.write_text("text\n", encoding="utf-8")
            project = root / "project"
            project.mkdir()
            path = self.write_notebook(directory, {
                "nbformat": 4,
                "cells": [{"cell_type": "code", "source": f"open({str(data_path)!r})"}],
            })
            summary = inspect_notebook(path, project_dir=project)

        self.assertEqual(
            summary.file_references[0].availability, "présent à l'emplacement vérifié"
        )

    def test_relative_project_directory_is_resolved_from_current_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            notebooks = root / "notebooks"
            notebooks.mkdir()
            path = self.write_notebook(str(notebooks), {"nbformat": 4, "cells": []})
            relative_directory = os.path.relpath(root, Path.cwd())
            summary = inspect_notebook(path, project_dir=relative_directory)

        self.assertEqual(summary.project_dir, root.resolve())

    def test_rejects_missing_or_non_directory_project_context(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = self.write_notebook(directory, {"nbformat": 4, "cells": []})
            with self.assertRaises(FileNotFoundError):
                inspect_notebook(path, project_dir=root / "missing")
            with self.assertRaises(NotADirectoryError):
                inspect_notebook(path, project_dir=path)
            self.assertFalse((root / "missing").exists())

    def test_cli_passes_project_directory_and_displays_effective_context(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            notebooks = root / "notebooks"
            notebooks.mkdir()
            path = self.write_notebook(str(notebooks), {"nbformat": 4, "cells": []})
            output = io.StringIO()
            with redirect_stdout(output):
                exit_code = main(["inspect", str(path), "--project-dir", str(root)])
            self.assertEqual(exit_code, 0)
            self.assertIn(f"Dossier de référence : {root.resolve()}", output.getvalue())

    def test_cli_groups_input_output_and_unconfirmed_paths(self) -> None:
        notebook = {
            "nbformat": 4,
            "cells": [{
                "cell_type": "code",
                "source": (
                    "import pandas as pd\n"
                    "from pathlib import Path\n"
                    "DATA_DIR = Path('data')\n"
                    "pd.read_csv(DATA_DIR / 'train.csv')\n"
                    "pd.read_csv(get_latest_file())\n"
                    "pd.DataFrame().to_csv('reports/result.csv')\n"
                    "Path('config.json').is_file()\n"
                ),
            }],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "data").mkdir()
            path = self.write_notebook(directory, notebook)
            output = io.StringIO()
            with redirect_stdout(output):
                main(["inspect", str(path), "--project-dir", str(root)])

        report = output.getvalue()
        self.assertIn("Fichiers lus (entrées probables) :", report)
        self.assertIn("DATA_DIR / 'train.csv'", report)
        self.assertIn("Fichiers écrits (sorties probables) :", report)
        self.assertIn("'reports/result.csv'", report)
        self.assertIn("Chemins ou accès à confirmer :", report)
        self.assertIn("get_latest_file()", report)
        self.assertIn("'config.json'", report)

    def test_cli_explains_when_no_file_references_are_found(self) -> None:
        notebook = {
            "nbformat": 4,
            "cells": [{"cell_type": "code", "source": "print('hello')"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_notebook(directory, notebook)
            output = io.StringIO()
            with redirect_stdout(output):
                main(["inspect", str(path)])

        report = output.getvalue()
        self.assertIn("Fichiers lus (entrées probables) :\n  Aucun détecté.", report)
        self.assertIn("Fichiers écrits (sorties probables) :\n  Aucun détecté.", report)
        self.assertIn("Chemins ou accès à confirmer :\n  Aucun détecté.", report)

    def test_cli_builds_checklist_from_missing_inputs_and_uncertain_requirements(self) -> None:
        notebook = {
            "nbformat": 4,
            "cells": [
                {
                    "cell_type": "code",
                    "source": (
                        "import pandas as pd\n"
                        "import project_only_module\n"
                        "pd.read_csv('data/input.csv')\n"
                        "pd.read_csv(get_input_path())\n"
                        "Path('model.pkl').is_file()\n"
                    ),
                },
                {
                    "cell_type": "code",
                    "source": "%%bash\nls\n",
                },
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_notebook(directory, notebook)
            output = io.StringIO()
            with redirect_stdout(output):
                main(["inspect", str(path)])

        report = output.getvalue()
        self.assertIn("À vérifier avant de reprendre le notebook :", report)
        self.assertIn("fournir ou corriger les fichiers lus absents", report)
        self.assertIn("'data/input.csv'", report)
        self.assertIn("confirmer les chemins calculés par le code", report)
        self.assertIn("get_input_path()", report)
        self.assertIn("vérifier que les imports suivants sont disponibles", report)
        self.assertIn("pandas", report)
        self.assertIn("relire les cellules non analysées", report)

    def test_cli_has_a_reassuring_checklist_when_no_action_is_detected(self) -> None:
        notebook = {
            "nbformat": 4,
            "cells": [{"cell_type": "code", "source": "import json\nprint('ok')"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_notebook(directory, notebook)
            output = io.StringIO()
            with redirect_stdout(output):
                main(["inspect", str(path)])

        self.assertIn(
            "Aucun prérequis bloquant détecté automatiquement", output.getvalue()
        )

    def test_cli_reports_missing_project_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_notebook(directory, {"nbformat": 4, "cells": []})
            error_output = io.StringIO()
            with redirect_stderr(error_output), self.assertRaises(SystemExit) as error:
                main(["inspect", str(path), "--project-dir", str(Path(directory) / "missing")])
            self.assertEqual(error.exception.code, 2)
            self.assertIn("Impossible d'accéder", error_output.getvalue())

    def test_rejects_invalid_json_with_a_clear_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.ipynb"
            path.write_text("{invalid", encoding="utf-8")

            with self.assertRaisesRegex(NotebookFormatError, "JSON valide"):
                inspect_notebook(path)

    def test_rejects_unsupported_notebook_format(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_notebook(directory, {"nbformat": 3, "cells": []})

            with self.assertRaisesRegex(NotebookFormatError, "format 4"):
                inspect_notebook(path)

    def test_rejects_invalid_cell_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_notebook(
                directory,
                {"nbformat": 4, "cells": [{"cell_type": "code", "source": 12}]},
            )

            with self.assertRaisesRegex(NotebookFormatError, "source"):
                inspect_notebook(path)

    def test_rejects_non_text_cell_type(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_notebook(
                directory,
                {"nbformat": 4, "cells": [{"cell_type": [], "source": ""}]},
            )

            with self.assertRaisesRegex(NotebookFormatError, "Type de cellule"):
                inspect_notebook(path)


def _notebook(tmp_path: Path, *sources: str, markdown: bool = False) -> Path:
    cells = [{"cell_type": "markdown", "source": "# Analyse"}] if markdown else []
    cells.extend({"cell_type": "code", "source": source} for source in sources)
    path = tmp_path / "analyse.ipynb"
    path.write_text(json.dumps({"nbformat": 4, "cells": cells}), encoding="utf-8")
    return path


@pytest.mark.parametrize(("imports", "appel", "expression", "operation"), [
    ("from astropy.io import fits", "fits.open('a.fits')", "'a.fits'", "lecture"),
    ("import gzip", "gzip.open('a.gz', 'rb')", "'a.gz'", "lecture"),
    ("import gzip", "gzip.open('b.gz', 'wb')", "'b.gz'", "écriture"),
    ("import gzip as g", "g.open(filename='b.gz', mode='w')", "'b.gz'", "écriture"),
    ("import uproot", "uproot.open('a.root')", "'a.root'", "lecture"),
    ("import astropy.io.fits", "astropy.io.fits.open('d.fits')", "'d.fits'", "lecture"),
    ("import tarfile", "tarfile.open('c.tgz', 'w:gz')", "'c.tgz'", "écriture"),
    ("from astropy.io import fits", "fits.open('e.fits', mode='readonly')", "'e.fits'", "lecture"),
])
def test_open_importe_prend_le_chemin_en_argument(
    tmp_path: Path, imports: str, appel: str, expression: str, operation: str
) -> None:
    path = _notebook(tmp_path, appel, imports)

    (reference,) = inspect_notebook(path).file_references
    assert (reference.expression, reference.operation) == (expression, operation)


@pytest.mark.parametrize(("appel", "expression", "operation"), [
    ("Path('a').open()", "Path('a')", "lecture"),
    ("Path('b').open('w')", "Path('b')", "écriture"),
    ("Path('c').open(mode='a')", "Path('c')", "écriture"),
    ("p.open('wb')", "p", "écriture"),
    ("CHEMIN.open('w')", "CHEMIN", "écriture"),
    ("CHEMIN.open()", "CHEMIN", "lecture"),
])
def test_open_sur_un_objet_prend_le_chemin_sur_cet_objet(
    tmp_path: Path, appel: str, expression: str, operation: str
) -> None:
    path = _notebook(tmp_path, "from pathlib import Path\nfrom config import CHEMIN", appel)

    (reference,) = inspect_notebook(path).file_references
    assert (reference.expression, reference.operation) == (expression, operation)


@pytest.mark.parametrize(("appel", "operation"), [
    ("open('config.json')", "lecture"),
    ("open('config.json', encoding='utf-8')", "lecture"),
    ("open('config.json', mode=mode_variable)", "accès"),
    ("open('config.json', 'bw')", "écriture"),
    ("open('config.json', 'r+')", "lecture"),
    ("open('config.json', 'rwa')", "lecture"),
])
def test_open_classe_le_mode_de_la_fonction(
    tmp_path: Path, appel: str, operation: str
) -> None:
    path = _notebook(tmp_path, appel)

    (reference,) = inspect_notebook(path).file_references
    assert (reference.expression, reference.operation) == ("'config.json'", operation)


def test_open_sans_mode_signale_un_fichier_lu_absent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _notebook(tmp_path, "open('config.json')")

    assert main(["inspect", str(path)]) == 0
    assert "fournir ou corriger les fichiers lus absents : 'config.json'" in capsys.readouterr().out


@pytest.mark.parametrize(("expression", "fichier"), [
    ("DOSSIER + 'ventes.csv'", "data/ventes.csv"),
    ("DOSSIER + 'ventes' + '.csv'", "data/ventes.csv"),
    ("f'{DOSSIER}ventes.csv'", "data/ventes.csv"),
    ("Path(DOSSIER + 'ventes.csv')", "data/ventes.csv"),
    ("os.path.join('data', f'{NOM}.csv')", "data/ventes.csv"),
    ("f'{{x}}.csv'", "{x}.csv"),
])
def test_chemin_construit_a_partir_de_chaines_connues_est_verifie(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], expression: str, fichier: str
) -> None:
    cible = tmp_path / fichier
    cible.parent.mkdir(exist_ok=True)
    cible.touch()
    path = _notebook(tmp_path, f"DOSSIER = 'data/'\nNOM = 'ventes'\npd.read_csv({expression})")

    assert main(["inspect", str(path)]) == 0
    report = capsys.readouterr().out
    assert f"{expression} (cellule 1, présent à l'emplacement vérifié)" in report


@pytest.mark.parametrize(("expression", "affectations"), [
    ("f'{DOSSIER!r}ventes.csv'", "DOSSIER = 'data/'"),
    ("f'{DOSSIER!s}ventes.csv'", "DOSSIER = 'data/'"),
    ("f'{DOSSIER:>9}ventes.csv'", "DOSSIER = 'data/'"),
    ("f'{DOSSIER:}ventes.csv'", "DOSSIER = 'data/'"),
    ("f'{DOSSIER}{nom}.csv'", "DOSSIER = 'data/'"),
    ("DOSSIER + str(1)", "DOSSIER = 'data/'"),
    ("f'{DOSSIER.upper()}x'", "DOSSIER = 'data/'"),
    ("f'data_{annee}.csv'", "annee = 2024"),
    ("f'{DOSSIER}ventes.csv'", "DOSSIER = 'data/'\nif condition:\n    DOSSIER = 'autre/'"),
])
def test_chemin_construit_avec_une_partie_non_resolue_reste_dynamique(
    tmp_path: Path, expression: str, affectations: str
) -> None:
    path = _notebook(tmp_path, affectations, f"pd.read_csv({expression})")

    (reference,) = inspect_notebook(path).file_references
    assert reference.availability == "chemin dynamique, non vérifié"


@pytest.mark.parametrize("constructeur", ["Path", "pathlib.Path"])
@pytest.mark.parametrize(("separateur", "fichier"), [
    ("", "dataventes.csv"),
    ("/", "data/ventes.csv"),
])
def test_path_dans_une_f_string_retire_le_separateur_final(
    tmp_path: Path, constructeur: str, separateur: str, fichier: str
) -> None:
    cible = tmp_path / fichier
    cible.parent.mkdir(exist_ok=True)
    cible.touch()
    path = _notebook(tmp_path, f"""pd.read_csv(f"{{{constructeur}('data/')}}{separateur}ventes.csv")""")

    (reference,) = inspect_notebook(path).file_references
    assert reference.availability == "présent à l'emplacement vérifié"


def test_adresse_distante_construite_par_concatenation(tmp_path: Path) -> None:
    path = _notebook(tmp_path, "BASE = 'https://exemple.org/'\npd.read_csv(BASE + 'a.csv')")

    (reference,) = inspect_notebook(path).file_references
    assert reference.availability == "adresse distante, non vérifiée"


def test_fichier_ecrit_par_concatenation_puis_lu_par_f_string(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _notebook(
        tmp_path,
        "DOSSIER = 'data/'\ndf.to_csv(DOSSIER + 'ventes.csv')",
        "pd.read_csv(f'{DOSSIER}ventes.csv')",
    )

    assert main(["inspect", str(path)]) == 0
    assert "f'{DOSSIER}ventes.csv' (cellule 2, produit par la cellule 1)" in capsys.readouterr().out


def test_adresses_distantes_dans_une_checklist_dediee_sans_acces_disque(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    expressions = (
        "'https://example.org/data.csv'",
        "'s3://bucket/data.csv'",
        "os.path.join('https://example.org', 'data.csv')",
    )
    path = _notebook(
        tmp_path,
        *(f"pd.read_csv({expression})" for expression in expressions),
        "Path('https://example.org/config').is_file()",
    )
    root = tmp_path.resolve()
    stat = Path.stat

    def stat_du_projet(candidate: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        assert candidate in {root, tmp_path}
        return stat(candidate, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", stat_du_projet)
    assert main(["inspect", str(path)]) == 0
    report = capsys.readouterr().out
    for expression in (*expressions, "Path('https://example.org/config')"):
        assert any(
            f"- {expression} (cellule " in line and "adresse distante, non vérifiée" in line
            for line in report.splitlines()
        )
        assert any(
            "vérifier l'accès aux adresses distantes : " in line and expression in line
            for line in report.splitlines()
        )
    assert "fournir ou corriger les fichiers lus absents" not in report
    assert "confirmer le rôle des chemins" not in report


def test_lettre_de_lecteur_windows_n_est_pas_une_adresse_distante(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    chemin = f"C:/{tmp_path.name}/chrysalide-absent.csv"
    path = _notebook(tmp_path, f"pd.read_csv({chemin!r})")

    assert main(["inspect", str(path)]) == 0
    report = capsys.readouterr().out
    assert f"{chemin!r} (cellule 1, absent à l'emplacement vérifié)" in report
    assert f"fournir ou corriger les fichiers lus absents : {chemin!r}" in report
    assert "vérifier l'accès aux adresses distantes" not in report


def test_schema_file_n_est_pas_une_adresse_distante(tmp_path: Path) -> None:
    path = _notebook(tmp_path, "pd.read_csv('file:///dossier/inter.csv')")

    (reference,) = inspect_notebook(path).file_references
    assert reference.availability in {
        "absent à l'emplacement vérifié",
        "impossible à vérifier",
    }


def test_premiere_cellule_productrice_indiquee_pour_une_lecture(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _notebook(
        tmp_path,
        "df.to_csv('./inter.csv')",
        "df.to_csv('inter.csv')",
        "fichier = 'inter.csv'\npd.read_csv(fichier)\npd.read_csv('sous/../inter.csv')",
        "Path('inter.csv').is_file()",
        markdown=True,
    )

    assert main(["inspect", str(path)]) == 0
    report = capsys.readouterr().out
    assert "fichier (cellule 4, produit par la cellule 2)" in report
    assert "'sous/../inter.csv' (cellule 4, produit par la cellule 2)" in report
    assert "Path('inter.csv') (cellule 5, absent à l'emplacement vérifié)" in report
    assert "fournir ou corriger les fichiers lus absents" not in report


@pytest.mark.parametrize("sources", [
    ("df.to_csv('inter.csv')\npd.read_csv('inter.csv')",),
    ("pd.read_csv('inter.csv')", "df.to_csv('inter.csv')"),
    ("Path('inter.csv').is_file()", "pd.read_csv('inter.csv')"),
])
def test_lecture_absente_sans_ecriture_dans_une_cellule_precedente(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], sources: tuple[str, ...]
) -> None:
    path = _notebook(tmp_path, *sources)

    assert main(["inspect", str(path)]) == 0
    report = capsys.readouterr().out
    assert "fournir ou corriger les fichiers lus absents : 'inter.csv'" in report
    assert "produit par la cellule" not in report


def test_fichier_produit_sur_le_disque_reste_present(tmp_path: Path) -> None:
    (tmp_path / "inter.csv").touch()
    path = _notebook(tmp_path, "df.to_csv('inter.csv')", "pd.read_csv('inter.csv')")

    lecture = next(ref for ref in inspect_notebook(path).file_references if ref.operation == "lecture")
    assert lecture.availability == "présent à l'emplacement vérifié"


@pytest.mark.parametrize("sources", [
    ("for f in fichiers:\n    pd.read_csv(f)",),
    ("if condition:\n    f = 'b.csv'", "pd.read_csv(f)"),
    ("with ressource() as f:\n    pass", "pd.read_csv(f)"),
    ("def changer():\n    f = 'b.csv'", "pd.read_csv(f)"),
    ("f += suffixe", "pd.read_csv(f)"),
    ("pd.read_csv(f)", "del f"),
    ("(f := 'b.csv')", "pd.read_csv(f)"),
    ("[x for f in fichiers]", "pd.read_csv(f)"),
    ("f, g = fichiers", "pd.read_csv(f)"),
    ("def lire(f):\n    pd.read_csv(f)",),
    ("lambda f: pd.read_csv(f)",),
])
def test_affectation_douteuse_rend_le_chemin_dynamique(
    tmp_path: Path, sources: tuple[str, ...]
) -> None:
    path = _notebook(tmp_path, "f = 'a.csv'", *sources)

    (reference,) = inspect_notebook(path).file_references
    assert reference.availability == "chemin dynamique, non vérifié"


def test_affectations_simples_restent_resolues_dans_l_ordre(tmp_path: Path) -> None:
    (tmp_path / "a.csv").touch()
    path = _notebook(
        tmp_path,
        "a = b = 'a.csv'\na: str = 'b.csv'",
        "for ligne in lignes:\n    pd.read_csv(a)\n    pd.read_csv(b)",
        "a = 'a.csv'\npd.read_csv(a)",
    )

    references = inspect_notebook(path).file_references
    assert [(ref.cell_number, ref.expression, ref.availability) for ref in references] == [
        (2, "a", "absent à l'emplacement vérifié"),
        (2, "b", "présent à l'emplacement vérifié"),
        (3, "a", "présent à l'emplacement vérifié"),
    ]


def test_chemin_calcule_depuis_une_variable_douteuse_est_dynamique(tmp_path: Path) -> None:
    path = _notebook(
        tmp_path,
        "dossier = Path('data')\nfichier = dossier / 'a.csv'\npd.read_csv(fichier)",
        "if condition:\n    dossier = Path('autre')",
    )

    (reference,) = inspect_notebook(path).file_references
    assert reference.availability == "chemin dynamique, non vérifié"


def test_ecriture_par_une_variable_douteuse_ne_compte_pas_comme_production(
    tmp_path: Path,
) -> None:
    path = _notebook(
        tmp_path,
        "f = 'a.csv'\nfor f in fichiers:\n    df.to_csv(f)",
        "pd.read_csv('a.csv')",
    )

    ecriture, lecture = inspect_notebook(path).file_references
    assert ecriture.availability == "chemin dynamique, non vérifié"
    assert lecture.availability == "absent à l'emplacement vérifié"


if __name__ == "__main__":
    unittest.main()
