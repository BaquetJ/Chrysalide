"""Tests de résolution des dépendances, sans réseau."""

import json
from collections.abc import Iterator

import pytest

from chrysalide.deps import resolve_packages, root_modules, unique_packages
from chrysalide.llm import LlmError


class FauxLlm:
    def __init__(self, *responses: str | LlmError) -> None:
        self.responses: Iterator[str | LlmError] = iter(responses)
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        response = next(self.responses)
        if isinstance(response, LlmError):
            raise response
        return response


def _entry(module: str, package: str | None) -> dict[str, str | None]:
    return {"module": module, "package": package, "justification": "Paquet proposé."}


def test_root_modules_regroupe_et_trie() -> None:
    assert root_modules(["sklearn.ensemble", "PIL.Image", "sklearn.svm"]) == ("PIL", "sklearn")


def test_unique_packages_garde_le_premier_nom_et_l_ordre() -> None:
    assert unique_packages(iter(["Scikit_learn", "numpy", "scikit.-LEARN", "NumPy", "PIL"])) == (
        "Scikit_learn", "numpy", "PIL",
    )


def test_la_table_ne_declenche_aucun_appel_llm() -> None:
    llm = FauxLlm()
    proposals, warnings = resolve_packages(["yaml", "sklearn.ensemble", "sklearn.svm"], llm)
    assert [(p.module, p.package, p.origin) for p in proposals] == [
        ("sklearn", "scikit-learn", "table"),
        ("yaml", "pyyaml", "table"),
    ]
    assert not warnings
    assert not llm.prompts


def test_sans_llm_le_nom_identique_est_une_hypothese() -> None:
    (proposal,), (warning,) = resolve_packages(["pandas"])
    assert (proposal.module, proposal.package, proposal.origin) == (
        "pandas", "pandas", "nom identique",
    )
    assert "pandas : LLM non configuré" in warning


@pytest.mark.parametrize(
    "wrapper",
    [
        "{}",
        "```json\n{}\n```",
        "```json{}```",
        "```\r\n{}\r\n```",
        "Voici ma réponse.\n```json\n{}\n```",
    ],
)
def test_reponse_valide_et_prompt_limite_aux_modules_hors_table(wrapper: str) -> None:
    response = json.dumps([_entry("fitz", "pymupdf"), _entry("pandas", "pandas")])
    llm = FauxLlm(wrapper.replace("{}", response))
    proposals, warnings = resolve_packages(["yaml", "fitz", "pandas.api"], llm)
    assert [(p.module, p.package, p.origin) for p in proposals] == [
        ("fitz", "pymupdf", "llm"),
        ("pandas", "pandas", "llm"),
        ("yaml", "pyyaml", "table"),
    ]
    assert proposals[0].justification == "Paquet proposé."
    assert not warnings
    (prompt,) = llm.prompts
    assert json.loads(prompt.split("Modules : ")[1]) == ["fitz", "pandas"]


@pytest.mark.parametrize("extra", [{}, {"justification": ""}, {"justification": "   "}])
def test_justification_facultative(extra: dict[str, str]) -> None:
    llm = FauxLlm(json.dumps([{"module": "fitz", "package": "pymupdf", **extra}]))
    (proposal,), warnings = resolve_packages(["fitz"], llm)
    assert (proposal.package, proposal.origin) == ("pymupdf", "llm")
    assert proposal.justification == "Proposé par le LLM, sans justification."
    assert not warnings
    assert len(llm.prompts) == 1


@pytest.mark.parametrize("valid_on_retry", [False, True])
def test_json_invalide_declenche_une_seule_relance(valid_on_retry: bool) -> None:
    valid_response = json.dumps([_entry("fitz", "pymupdf")])
    llm = FauxLlm("pas du JSON", valid_response if valid_on_retry else "toujours invalide")
    (proposal,), warnings = resolve_packages(["fitz"], llm)
    assert len(llm.prompts) == 2
    assert any("JSON invalide" in warning for warning in warnings)
    assert proposal.package == ("pymupdf" if valid_on_retry else "fitz")


@pytest.mark.parametrize("package", [None, "pandas==2.0"])
def test_rejets_et_relance_limitee_aux_modules_sans_reponse(package: str | None) -> None:
    llm = FauxLlm(
        json.dumps([
            _entry("fitz", "pymupdf"),
            _entry("fitz", "autre-paquet"),
            _entry("pandas", package),
            _entry("requests", "requests"),
        ]),
        "[]",
    )
    proposals, warnings = resolve_packages(["pandas", "fitz"], llm)
    assert [(p.module, p.package, p.origin) for p in proposals] == [
        ("fitz", "pymupdf", "llm"),
        ("pandas", "", "aucun paquet") if package is None else ("pandas", "pandas", "nom identique"),
    ]
    _, retry_prompt = llm.prompts
    assert json.loads(retry_prompt.split("Modules : ")[1]) == ["pandas"]
    assert any("en double" in warning for warning in warnings)
    assert any("non demandé" in warning for warning in warnings)
    reason = "n'a pas proposé de paquet" if package is None else "non conforme"
    assert any(reason in warning for warning in warnings)


def test_echec_llm_signale_le_message_une_fois_puis_le_repli_sans_relance() -> None:
    llm = FauxLlm(LlmError("message test"))
    proposals, warnings = resolve_packages(["pandas", "polars"], llm)
    assert [(p.package, p.origin) for p in proposals] == [
        ("pandas", "nom identique"),
        ("polars", "nom identique"),
    ]
    assert warnings[0] == "LLM indisponible : message test"
    assert sum("message test" in warning for warning in warnings) == 1
    assert "pandas : LLM indisponible ; nom identique proposé par hypothèse." in warnings
    assert len(llm.prompts) == 1


@pytest.mark.parametrize("retry", ["pas du JSON", "[]", json.dumps([_entry("Crypto", None)])])
def test_abstention_sans_hypothese_du_nom_identique(retry: str) -> None:
    llm = FauxLlm(json.dumps([_entry("Crypto", None)]), retry)
    (proposal,), warnings = resolve_packages(["Crypto"], llm)
    assert (proposal.package, proposal.origin) == ("", "aucun paquet")
    assert warnings.count("Crypto : le LLM n'a pas proposé de paquet.") == 1
    assert not any("hypothèse" in warning for warning in warnings)


def test_abstention_puis_proposition_valide_a_la_relance() -> None:
    llm = FauxLlm(json.dumps([_entry("Crypto", None)]), json.dumps([_entry("Crypto", "pycryptodome")]))
    (proposal,), _ = resolve_packages(["Crypto"], llm)
    assert (proposal.package, proposal.origin) == ("pycryptodome", "llm")
