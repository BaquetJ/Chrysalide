"""Propose des noms de paquets PyPI à partir des imports, sans installer de paquet.

La table prime sur le LLM ; sans réponse exploitable, le nom du module sert
d'hypothèse, sauf si le LLM s'est explicitement abstenu. Les réponses sont
contrôlées sur la structure JSON, les modules demandés et le format des noms,
pas sur l'existence des paquets ni sur leur correspondance réelle.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from chrysalide.llm import LlmError
from chrysalide.packages import MODULE_TO_PACKAGE, is_valid_package_name

# Les modèles locaux entourent souvent leur JSON de balises Markdown.
_CODE_FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


class _LlmClient(Protocol):
    def complete(self, prompt: str) -> str: ...


@dataclass(frozen=True)
class Proposal:
    """Proposition de paquet à faire valider par l'utilisateur."""

    module: str
    package: str
    origin: str
    justification: str


def root_modules(modules: Iterable[str]) -> tuple[str, ...]:
    """Renvoie les noms des modules racines, dédoublonnés et triés."""
    return tuple(sorted({module.split(".", 1)[0] for module in modules}))


def unique_packages(names: Iterable[str]) -> tuple[str, ...]:
    """Dédoublonne les noms normalisés en gardant la première graphie et l'ordre."""
    packages: dict[str, str] = {}
    for name in names:
        packages.setdefault(re.sub(r"[-_.]+", "-", name).lower(), name)
    return tuple(packages.values())


def _prompt(modules: set[str]) -> str:
    return (
        "Associe chaque module Python au nom de son paquet PyPI. "
        'Réponds uniquement par un tableau JSON : '
        '[{"module": "...", "package": "...", "justification": "..."}]. '
        "En cas de doute, mets package à null. "
        f"Modules : {json.dumps(sorted(modules))}"
    )


def _parse_response(
    text: str,
    pending: set[str],
    proposals: dict[str, Proposal],
    warnings: list[str],
    abstained: set[str],
) -> None:
    """Trie les réponses en propositions valides, abstentions explicites et rejets.

    Un champ `package` absent est un rejet ; seul `null` indique une abstention.
    """
    fenced = _CODE_FENCE.search(text)
    if fenced:
        text = fenced.group(1)
    try:
        entries = json.loads(text)
    except json.JSONDecodeError:
        warnings.append("Réponse du LLM rejetée : JSON invalide.")
        return
    if not isinstance(entries, list):
        warnings.append("Réponse du LLM rejetée : tableau JSON attendu.")
        return

    for entry in entries:
        if not isinstance(entry, dict):
            warnings.append("Proposition du LLM rejetée : objet JSON attendu.")
            continue
        module = entry.get("module")
        package = entry.get("package")
        justification = entry.get("justification")
        if not isinstance(module, str) or module not in pending:
            warnings.append("Proposition du LLM ignorée : module non demandé.")
        elif module in proposals:
            warnings.append(f"{module} : proposition du LLM en double, ignorée.")
        elif package is None and "package" in entry:
            if module not in abstained:
                warnings.append(f"{module} : le LLM n'a pas proposé de paquet.")
            abstained.add(module)
        elif not isinstance(package, str) or not is_valid_package_name(package):
            warnings.append(f"{module} : nom de paquet du LLM non conforme.")
        else:
            if not isinstance(justification, str) or not justification.strip():
                justification = "Proposé par le LLM, sans justification."
            proposals[module] = Proposal(module, package, "llm", justification)


def resolve_packages(
    modules: Iterable[str], llm: _LlmClient | None = None
) -> tuple[tuple[Proposal, ...], tuple[str, ...]]:
    """Propose un paquet par module et signale les rejets et les replis."""
    roots = root_modules(modules)
    proposals = {
        module: Proposal(module, MODULE_TO_PACKAGE[module], "table", "Correspondance connue.")
        for module in roots
        if module in MODULE_TO_PACKAGE
    }
    warnings = []
    pending = set(roots).difference(proposals)
    abstained: set[str] = set()
    reason = "LLM non configuré"
    if llm is not None:
        reason = "aucune réponse valide du LLM"
        # Une réponse partielle ou invalide peut laisser des modules sans proposition.
        for _ in range(2):
            if not pending:
                break
            try:
                response = llm.complete(_prompt(pending))
            except LlmError as error:
                warnings.append(f"LLM indisponible : {error}")
                reason = "LLM indisponible"
                break
            _parse_response(response, pending, proposals, warnings, abstained)
            pending.difference_update(proposals)

    for module in sorted(pending):
        if module in abstained:
            # Le nom du module peut désigner un tout autre paquet sur PyPI (Crypto).
            proposals[module] = Proposal(
                module,
                "",
                "aucun paquet",
                "Le LLM n'a pas trouvé de paquet : le module est peut-être un fichier local.",
            )
            continue
        warnings.append(f"{module} : {reason} ; nom identique proposé par hypothèse.")
        proposals[module] = Proposal(
            module, module, "nom identique", "Le paquet pourrait porter le nom du module."
        )
    return tuple(proposals[module] for module in roots), tuple(warnings)
