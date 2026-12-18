"""Tests de l'analyse des cellules contenant des lignes IPython."""

import ast

import pytest

from chrysalide.cells import parse_cell


def _code(source: str) -> str:
    parsed = parse_cell(source)
    assert parsed is not None
    tree, _ = parsed
    return ast.unparse(tree)


def test_le_modulo_en_debut_de_ligne_reste_du_python() -> None:
    source = "x = (10\n% 3)\n"
    assert parse_cell(source)[1] == 0
    assert _code(source) == "x = 10 % 3"


@pytest.mark.parametrize(
    "line",
    ["%matplotlib inline", "!pip install pandas", "?pd.read_csv", "pd.read_csv?", "df??"],
)
def test_une_ligne_ipython_est_remplacee_par_pass(line: str) -> None:
    assert _code(f"import os\n{line}\nx = 1\n") == "import os\npass\nx = 1"


def test_une_magique_indentee_dans_un_if_garde_son_bloc() -> None:
    assert _code("if True:\n    %time x = 1\ny = 2\n") == "if True:\n    pass\ny = 2"


def test_une_commande_continuee_vide_les_lignes_suivantes() -> None:
    source = "!pip install \\\n    pandas \\\n    numpy\nx = 1\n"
    assert parse_cell(source)[1] == 3
    assert _code(source) == "pass\nx = 1"


@pytest.mark.parametrize("source", ["fichiers = !ls data", "backend = %matplotlib"])
def test_une_affectation_de_commande_recoit_none(source: str) -> None:
    variable = source.split(" ")[0]
    assert _code(source) == f"{variable} = None"


@pytest.mark.parametrize("magic", ["%%time", "%%timeit", "%%capture sortie"])
def test_une_magique_de_cellule_transparente_laisse_analyser_le_reste(magic: str) -> None:
    assert _code(f"{magic}\nimport pandas\n") == "pass\nimport pandas"


@pytest.mark.parametrize("source", ["%%bash\nls\n", "%%writefile a.py\nx = 1\n", "x = 1\n%%time\n"])
def test_une_autre_magique_de_cellule_laisse_la_cellule_non_analysee(source: str) -> None:
    assert parse_cell(source) is None


def test_une_syntaxe_invalide_hors_ipython_reste_non_analysee() -> None:
    assert parse_cell("%matplotlib inline\ndef f(:\n") is None
