"""Tests de la détection des chemins propres à une machine."""

import ast
from dataclasses import replace
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

import pytest

from chrysalide.paths import (
    apply_proposals,
    notebook_proposals,
    propose_paths,
    propose_project_paths,
    replace_paths,
)


def test_applique_les_propositions_sans_convertir_la_liste_de_lignes(tmp_path: Path) -> None:
    (tmp_path / "données.csv").touch()
    source = ['note = "à vérifier"\n', 'open("/home/ancien/données.csv")\n', "print(note)"]
    cells = [
        {"cell_type": "markdown", "source": source.copy()},
        {"cell_type": "code", "source": source.copy()},
    ]

    accepted = notebook_proposals(cells, tmp_path)
    assert apply_proposals(cells, accepted) == 1
    assert cells[0]["source"] == source
    assert cells[1]["source"] == [source[0], 'open("données.csv")\n', source[2]]


@pytest.mark.parametrize("value", ["a\\b", "a'b", 'a"b', "a\nb", "a\rb"])
def test_abandonne_le_prefixe_brut_sans_changer_la_valeur(value: str) -> None:
    source = 'r"/home/alex/projet/fichier.csv"'
    (proposal,) = propose_paths(source, PurePosixPath("/home/alex/projet"))

    literal = replace_paths(source, [replace(proposal, relative=value)])

    assert literal.startswith('"')
    assert ast.literal_eval(literal) == value


def test_positions_exactes_d_un_chemin_apres_une_magique_avec_accents() -> None:
    source = '%matplotlib inline\nétiquette = "é"; données = "C:/projet/données.csv"\n'
    (proposal,) = propose_paths(source, PureWindowsPath("C:/projet"))
    assert source[proposal.start:proposal.end] == '"C:/projet/données.csv"'
    assert replace_paths(source, (proposal,)).startswith("%matplotlib inline\n")


@pytest.mark.parametrize("root", ["/home/alex/projet", "/Users/alex/projet", "/content/drive/projet"])
def test_chemin_posix_dans_le_projet(root: str) -> None:
    path = f"{root}/data/ventes.csv"
    (proposal,) = propose_paths(f'fichier = "{path}"', PurePosixPath(root))
    assert proposal.original == path
    assert proposal.relative == "data/ventes.csv"


@pytest.mark.parametrize(
    ("path", "project_dir"),
    [
        ("/home/alex/projet-b/data.csv", PurePosixPath("/home/alex/projet")),
        ("/home/alex/projet/../data.csv", PurePosixPath("/home/alex/projet")),
        ("D:/projet/data.csv", PureWindowsPath("C:/projet")),
        ("C:/projet/data.csv", PurePosixPath("/home/alex/projet")),
    ],
)
def test_chemin_hors_projet_sans_proposition_relative(path: str, project_dir: PurePath) -> None:
    (proposal,) = propose_paths(f'fichier = "{path}"', project_dir)
    assert proposal.original == path
    assert proposal.relative is None


@pytest.mark.parametrize("literal", [r"""r'C:\Projet\Data\ventes.csv'""", "'C:/Projet/Data/ventes.csv'"])
def test_chemin_windows_relativise_sans_tenir_compte_de_la_casse(literal: str) -> None:
    source = f"fichier = {literal}"
    (proposal,) = propose_paths(source, PureWindowsPath("c:/projet"))
    assert proposal.relative == "Data/ventes.csv"
    assert source[proposal.start:proposal.end] == literal


@pytest.mark.parametrize(
    ("path", "project_dir", "expected"),
    [
        ("C:/projet/data/", PureWindowsPath("C:/projet"), "data/"),
        ("C:/projet/data", PureWindowsPath("C:/projet"), "data"),
        ("C:/projet/", PureWindowsPath("C:/projet"), "./"),
        ("C:/projet", PureWindowsPath("C:/projet"), "."),
        ("C:\\projet\\data\\", PureWindowsPath("C:/projet"), "data/"),
        ("/home/alex/projet/data/", PurePosixPath("/home/alex/projet"), "data/"),
        ("/home/alex/projet/data\\", PurePosixPath("/home/alex/projet"), "data\\"),
    ],
)
def test_le_chemin_relatif_conserve_le_separateur_final(
    path: str, project_dir: PurePath, expected: str
) -> None:
    (proposal,) = propose_paths(f"fichier = {path!r}", project_dir)
    assert proposal.relative == expected


def test_positions_en_caracteres_avec_accents_et_retours_windows() -> None:
    literal = '"/home/alex/projet/été.csv"'
    source = f'titre = "aperçu"\r\nétiquette = "résumé"; fichier = {literal}'
    (proposal,) = propose_paths(source, PurePosixPath("/home/alex/projet"))
    assert source[proposal.start:proposal.end] == literal


def test_deux_chemins_rendus_dans_l_ordre_du_code() -> None:
    source = 'lire("/home/alex/projet/z.csv")\n"/home/alex/projet/a.csv"'
    proposals = propose_paths(source, PurePosixPath("/home/alex/projet"))
    assert [proposal.relative for proposal in proposals] == ["z.csv", "a.csv"]


@pytest.mark.parametrize(
    "literal",
    [
        '"https://exemple.org/home/alex/projet"',
        '"/api"',
        r'r"\\serveur\partage\data.csv"',
        '"//serveur/partage/data.csv"',
        r'r"C:data.csv"',
        'f"/home/alex/projet/{nom}.csv"',
        """f"{'/home/alex/projet/data.csv'}" """,
    ],
)
def test_ignore_les_chaines_qui_ne_sont_pas_des_chemins_litteraux_cibles(literal: str) -> None:
    assert propose_paths(f"fichier = {literal}", PurePosixPath("/home/alex/projet")) == ()


def test_syntaxe_invalide_ne_produit_aucune_proposition() -> None:
    source = 'fichier = "/home/alex/projet/data.csv"\nif'
    assert propose_paths(source, PurePosixPath("/home/alex/projet")) == ()


@pytest.mark.parametrize(
    ("literal", "expected"),
    [
        ('"C:/projet/data.csv"', '"data.csv"'),
        ("'C:/projet/data.csv'", "'data.csv'"),
        (r"r'C:\projet\data.csv'", "r'data.csv'"),
        ('"""C:/projet/data.csv"""', '"""data.csv"""'),
    ],
)
def test_le_remplacement_garde_le_type_de_guillemets(literal: str, expected: str) -> None:
    source = f"fichier = {literal}"
    proposals = propose_paths(source, PureWindowsPath("C:/projet"))
    assert replace_paths(source, proposals) == f"fichier = {expected}"


def test_remplacements_appliques_de_la_fin_vers_le_debut_avec_accents() -> None:
    source = 'é = "C:/projet/données/a.csv"; ç = "C:/projet/b.csv"'
    proposals = propose_paths(source, PureWindowsPath("C:/projet"))
    assert replace_paths(source, proposals) == 'é = "données/a.csv"; ç = "b.csv"'


@pytest.mark.parametrize("path", [
    r"C:\Users\alice\projet\data\ventes.csv",
    "/home/alice/projet/data/ventes.csv",
])
def test_la_fin_existante_la_plus_longue_est_deduite(path: str, tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "ventes.csv").touch()
    (tmp_path / "ventes.csv").touch()
    source = f"fichier = {path!r}"

    (initial,) = propose_paths(source, tmp_path)
    (proposal,) = propose_project_paths(source, tmp_path)

    assert initial.relative is None
    assert not initial.deduced
    assert proposal.relative == "data/ventes.csv"
    assert proposal.deduced


def test_la_fin_peut_etre_le_seul_nom_du_fichier(tmp_path: Path) -> None:
    (tmp_path / "ventes.csv").touch()

    (proposal,) = propose_project_paths('lire("/home/alice/projet/data/ventes.csv")', tmp_path)

    assert proposal.relative == "ventes.csv"
    assert proposal.deduced


def test_un_separateur_final_impose_un_dossier_et_est_conserve(tmp_path: Path) -> None:
    (tmp_path / "exports").mkdir()
    (tmp_path / "ancien").mkdir()
    (tmp_path / "ancien" / "exports").touch()
    path = "C:\\ancien\\exports\\"

    (proposal,) = propose_project_paths(f"dossier = {path!r}", tmp_path)

    assert proposal.relative == "exports/"
    assert proposal.deduced


@pytest.mark.parametrize("path", [
    "/home/alice/projet/absent.csv",
    "/home/alice/projet/../ventes.csv",
    "/home/alice/projet/ventes.csv/",
])
def test_aucune_fin_acceptable_n_est_deduite(path: str, tmp_path: Path) -> None:
    (tmp_path / "ventes.csv").touch()
    (tmp_path / "sous").mkdir()
    (tmp_path / "sous" / "absent.csv").touch()

    (proposal,) = propose_project_paths(f"fichier = {path!r}", tmp_path)

    assert proposal.relative is None
    assert not proposal.deduced


def test_une_fin_inaccessible_ne_bloque_pas_la_suivante(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "ventes.csv").touch()
    inaccessible = tmp_path / "data" / "ventes.csv"
    exists = Path.exists

    def accessible(path: Path) -> bool:
        if path == inaccessible:
            raise PermissionError("accès refusé")
        return exists(path)

    monkeypatch.setattr(Path, "exists", accessible)
    (proposal,) = propose_project_paths('lire("/home/alice/projet/data/ventes.csv")', tmp_path)

    assert proposal.relative == "ventes.csv"
