"""Évalue le LLM utilisé par deps sur des imports dont le paquet est connu."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from chrysalide.deps import Proposal, resolve_packages
from chrysalide.llm import LlmConfig, LlmError, OpenAiCompatibleClient, llm_environ

_DATA = Path(__file__).with_name("imports.json")


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _is_accepted(package: str, accepted: Sequence[str]) -> bool:
    return _normalize(package) in {_normalize(name) for name in accepted}


def classify(
    proposals: Sequence[Proposal], warnings: Sequence[str], accepted: Sequence[str]
) -> str:
    """Classe la réponse du LLM pour un module : juste, faux, sans réponse ou erreur technique."""
    if any("LLM indisponible" in warning for warning in warnings):
        return "erreur technique"
    packages = [proposal.package for proposal in proposals if proposal.origin == "llm"]
    if not packages:
        if accepted:
            return "sans réponse"
        abstained = any("le LLM n'a pas proposé de paquet" in warning for warning in warnings)
        return "juste" if abstained else "sans réponse"
    return "juste" if _is_accepted(packages[0], accepted) else "faux"


def classify_same_name(module: str, accepted: Sequence[str]) -> str:
    """Classe la règle simple « le paquet porte le nom du module »."""
    return "juste" if _is_accepted(module, accepted) else "faux"


def _score(rows: list[dict], key: str, category: str | None = None) -> str:
    selected = [row for row in rows if category is None or row["categorie"] == category]
    correct = sum(row[key] == "juste" for row in selected)
    return f"{correct}/{len(selected)}"


def table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Met en forme un tableau Markdown aux colonnes alignées."""
    widths = [max(len(cell) for cell in column) for column in zip(header, *rows)]

    def line(cells: Sequence[str]) -> str:
        return "| " + " | ".join(cell.ljust(width) for cell, width in zip(cells, widths)) + " |"

    return [line(header), line(["-" * width for width in widths]), *map(line, rows)]


def _expected(accepted: Sequence[str]) -> str:
    if not accepted:
        return "aucun paquet"
    others = len(accepted) - 1
    return f"{accepted[0]} (+{others})" if others else accepted[0]


def _report(model: str, rows: list[dict]) -> str:
    lines = [
        "# Évaluation du LLM de deps",
        "",
        f"Modèle : {model} ; date : {date.today().isoformat()}",
        "",
    ]
    lines += table(
        ["Module", "Réponse", "Attendu", "Classement"],
        [
            [row["module"], row["reponse"] or "—", _expected(row["acceptes"]), row["llm"]]
            for row in rows
        ],
    )
    scores = []
    categories = list(dict.fromkeys(row["categorie"] for row in rows))
    for category in [*categories, None]:
        errors = sum(
            row["llm"] == "erreur technique"
            for row in rows
            if category is None or row["categorie"] == category
        )
        scores.append(
            [
                category or "global",
                _score(rows, "llm", category),
                _score(rows, "regle", category),
                str(errors),
            ]
        )
    lines.append("")
    lines += table(["Catégorie", "LLM", "Règle « même nom »", "Erreurs techniques"], scores)
    return "\n".join(lines)


def main() -> int:
    try:
        config = LlmConfig.from_env(llm_environ())
    except LlmError as error:
        print(f"Configuration du LLM invalide : {error}", file=sys.stderr)
        return 1
    if config is None:
        print(
            "LLM non configuré : définir CHRYSALIDE_LLM_URL et CHRYSALIDE_LLM_MODEL.",
            file=sys.stderr,
        )
        return 1

    client = OpenAiCompatibleClient(config)
    rows = []
    for entry in json.loads(_DATA.read_text(encoding="utf-8")):
        proposals, warnings = resolve_packages([entry["module"]], client)
        llm_packages = [proposal.package for proposal in proposals if proposal.origin == "llm"]
        rows.append(
            {
                **entry,
                "reponse": llm_packages[0] if llm_packages else None,
                "llm": classify(proposals, warnings, entry["acceptes"]),
                "regle": classify_same_name(entry["module"], entry["acceptes"]),
            }
        )
    print(_report(config.model, rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
