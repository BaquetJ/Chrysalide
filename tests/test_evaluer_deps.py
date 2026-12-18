"""Tests du classement des réponses du LLM dans l'évaluation de deps."""

import importlib.util
import json
from pathlib import Path

import pytest

from chrysalide.deps import Proposal, resolve_packages

_SCRIPT = Path(__file__).parents[1] / "evaluation" / "evaluer_deps.py"
_spec = importlib.util.spec_from_file_location("evaluer_deps", _SCRIPT)
assert _spec is not None and _spec.loader is not None
evaluer_deps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(evaluer_deps)


def _llm(module: str, package: str) -> tuple[Proposal, ...]:
    return (Proposal(module, package, "llm", "Justification."),)


def _hypothesis(module: str) -> tuple[Proposal, ...]:
    return (Proposal(module, module, "nom identique", "Hypothèse."),)


def test_proposition_acceptee_sans_tenir_compte_de_la_casse_ni_des_separateurs() -> None:
    assert evaluer_deps.classify(_llm("jwt", "pyjwt"), (), ["PyJWT"]) == "juste"
    assert evaluer_deps.classify(_llm("cv2", "OpenCV_Python"), (), ["opencv-python"]) == "juste"


def test_proposition_non_acceptee_est_fausse() -> None:
    assert evaluer_deps.classify(_llm("serial", "serial"), (), ["pyserial"]) == "faux"


def test_un_separateur_manquant_donne_un_autre_paquet_comme_dans_deps() -> None:
    assert evaluer_deps.classify(_llm("cv2", "opencvpython"), (), ["opencv-python"]) == "faux"


def test_paquet_propose_pour_un_module_inexistant_est_faux() -> None:
    assert evaluer_deps.classify(_llm("mes_fonctions", "mes-fonctions"), (), []) == "faux"


@pytest.mark.parametrize(("accepted", "expected"), [(["pyserial"], "sans réponse"), ([], "sans réponse")])
def test_hypothese_du_nom_identique_n_est_pas_une_reponse_du_llm(
    accepted: list[str], expected: str
) -> None:
    warnings = ("serial : aucune réponse valide du LLM ; nom identique proposé par hypothèse.",)
    assert evaluer_deps.classify(_hypothesis("serial"), warnings, accepted) == expected


def test_abstention_explicite_pour_un_module_inexistant_est_juste() -> None:
    warnings = (
        "outils_ventes : le LLM n'a pas proposé de paquet.",
        "outils_ventes : aucune réponse valide du LLM ; nom identique proposé par hypothèse.",
    )
    assert evaluer_deps.classify(_hypothesis("outils_ventes"), warnings, []) == "juste"


def test_json_invalide_pour_un_module_inexistant_est_sans_reponse() -> None:
    warnings = (
        "Réponse du LLM rejetée : JSON invalide.",
        "outils_ventes : aucune réponse valide du LLM ; nom identique proposé par hypothèse.",
    )
    assert evaluer_deps.classify(_hypothesis("outils_ventes"), warnings, []) == "sans réponse"


def test_llm_indisponible_est_une_erreur_technique_meme_pour_un_module_inexistant() -> None:
    warnings = (
        "LLM indisponible : délai dépassé",
        "outils_ventes : LLM indisponible ; nom identique proposé par hypothèse.",
    )
    assert evaluer_deps.classify(_hypothesis("outils_ventes"), warnings, []) == "erreur technique"


def test_abstention_produite_par_resolve_packages_reste_classee_pareil() -> None:
    class Abstention:
        def complete(self, prompt: str) -> str:
            module = json.loads(prompt.split("Modules : ")[1])[0]
            return json.dumps([{"module": module, "package": None}])

    for module, accepted, expected in [("outils_ventes", [], "juste"), ("Crypto", ["pycryptodome"], "sans réponse")]:
        proposals, warnings = resolve_packages([module], Abstention())
        assert evaluer_deps.classify(proposals, warnings, accepted) == expected


def test_toutes_les_lignes_d_un_tableau_ont_la_meme_longueur() -> None:
    lines = evaluer_deps.table(
        ["Module", "Attendu"], [["cv2", "opencv-python (+3)"], ["googleapiclient", "—"]]
    )
    assert len({len(line) for line in lines}) == 1


def test_regle_du_meme_nom() -> None:
    assert evaluer_deps.classify_same_name("pandas", ["pandas"]) == "juste"
    assert evaluer_deps.classify_same_name("cv2", ["opencv-python"]) == "faux"
    assert evaluer_deps.classify_same_name("outils_ventes", []) == "faux"
