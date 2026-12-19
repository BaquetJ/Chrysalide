"""Affiche les diagnostics, demande confirmation et écrit les fichiers de sortie.

Sans proposition acceptée, rien n'est écrit ; un écrasement exige un accord
distinct. Les commandes `deps` et `paths` refusent une sortie qui désigne le
notebook d'origine. Aucune commande n'exécute ses cellules ni n'installe de paquet.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urlsplit

from chrysalide.deps import Proposal, resolve_packages
from chrysalide.llm import LlmConfig, LlmError, OpenAiCompatibleClient, llm_environ
from chrysalide.notebook import (
    REMOTE_FILE_AVAILABILITY,
    NotebookFileReference,
    NotebookFormatError,
    NotebookSummary,
    inspect_notebook,
)
from chrysalide.packages import is_valid_package_name
from chrysalide.paths import PathProposal, propose_project_paths, replace_paths
from chrysalide.ui import run_ui


def _missing_inputs(summary: NotebookSummary) -> list[NotebookFileReference]:
    return [
        reference
        for reference in summary.file_references
        if reference.operation == "lecture"
        and reference.availability == "absent à l'emplacement vérifié"
    ]


def _format_summary(summary: NotebookSummary) -> str:
    """Présente les entrées et sorties probables et les points à vérifier.

    Un accès non classé ou un chemin dynamique reste à confirmer.
    """
    lines = [
        f"Notebook : {summary.path}",
        f"Dossier de référence : {summary.project_dir}",
        f"Cellules : {summary.total_cells}",
        (
            f"  Code : {summary.code_cells} | "
            f"Markdown : {summary.markdown_cells} | Brut : {summary.raw_cells}"
        ),
        f"Cellules de code avec des sorties enregistrées : {summary.code_cells_with_outputs}",
        f"Modules importés : {', '.join(summary.imported_modules) or 'aucun détecté'}",
        "Bilan des prérequis (déduit du code, à confirmer) :",
        f"  Bibliothèque standard : {', '.join(summary.standard_modules) or 'aucune détectée'}",
        f"  Modules du projet repérés : {', '.join(summary.project_modules) or 'aucun détecté'}",
        f"  Autres imports à vérifier : {', '.join(summary.other_modules) or 'aucun détecté'}",
    ]

    inputs = [
        reference
        for reference in summary.file_references
        if reference.operation == "lecture"
        and reference.availability != "chemin dynamique, non vérifié"
    ]
    outputs = [
        reference
        for reference in summary.file_references
        if reference.operation == "écriture"
        and reference.availability != "chemin dynamique, non vérifié"
    ]
    to_confirm = [
        reference
        for reference in summary.file_references
        if reference not in inputs and reference not in outputs
    ]

    for title, references in (
        ("Fichiers lus (entrées probables)", inputs),
        ("Fichiers écrits (sorties probables)", outputs),
        ("Chemins ou accès à confirmer", to_confirm),
    ):
        lines.append(f"{title} :")
        if references:
            lines.extend(
                f"  - {reference.expression} "
                f"(cellule {reference.cell_number}, {reference.availability})"
                for reference in references
            )
        else:
            lines.append("  Aucun détecté.")

    checklist: list[str] = []
    missing_inputs = _missing_inputs(summary)
    if missing_inputs:
        checklist.append(
            "fournir ou corriger les fichiers lus absents : "
            + ", ".join(reference.expression for reference in missing_inputs)
        )

    remote_addresses = [
        reference.expression
        for reference in summary.file_references
        if reference.availability == REMOTE_FILE_AVAILABILITY
    ]
    if remote_addresses:
        checklist.append("vérifier l'accès aux adresses distantes : " + ", ".join(remote_addresses))

    dynamic_references = [
        reference
        for reference in summary.file_references
        if reference.availability == "chemin dynamique, non vérifié"
    ]
    if dynamic_references:
        checklist.append(
            "confirmer les chemins calculés par le code : "
            + ", ".join(reference.expression for reference in dynamic_references)
        )

    if summary.other_modules:
        checklist.append(
            "vérifier que les imports suivants sont disponibles dans l'environnement : "
            + ", ".join(summary.other_modules)
        )

    uncertain_references = [
        reference
        for reference in to_confirm
        if reference.availability not in {"chemin dynamique, non vérifié", REMOTE_FILE_AVAILABILITY}
    ]
    if uncertain_references:
        checklist.append(
            "confirmer le rôle des chemins vérifiés ou des accès non classés : "
            + ", ".join(reference.expression for reference in uncertain_references)
        )

    if summary.unanalyzed_code_cells:
        lines.append(
            "Cellules de code non analysées "
            f"(syntaxe non Python standard) : {summary.unanalyzed_code_cells}"
        )
        checklist.append(
            "relire les cellules non analysées : leur contenu n'a pas été pris en compte"
        )
    if summary.ignored_ipython_lines:
        lines.append(
            "Lignes IPython ignorées (%, !, ?), contenu non analysé : "
            f"{summary.ignored_ipython_lines}"
        )

    lines.append("À vérifier avant de reprendre le notebook :")
    if checklist:
        lines.extend(f"  - {item}" for item in checklist)
    else:
        lines.append(
            "  Aucun prérequis bloquant détecté automatiquement ; "
            "confirmer le contexte d'exécution et les étapes métier."
        )

    lines.append(
        "Le classement est déduit des appels repérés : vérifie-le selon l'usage réel du code."
    )
    lines.append(
        "La présence des chemins relatifs est vérifiée depuis ce dossier de référence ; "
        "le dossier d'exécution peut être différent."
    )
    lines.append(
        "Les imports sont déduits du code ; aucun paquet n'est installé ni généré automatiquement."
    )
    lines.append("Le notebook a été lu sans exécuter ni modifier ses cellules.")
    return "\n".join(lines)


def _is_interactive() -> bool:
    return sys.stdin is not None and sys.stdin.isatty()


def _ask_package(prompt: str) -> str | None:
    while True:
        package = input(prompt).strip()
        if not package:
            return None
        if is_valid_package_name(package):
            return package
        print("Nom de paquet non conforme au format PyPI.")


def _confirm_package(proposal: Proposal) -> str | None:
    """Soumet la proposition et sa provenance à validation ou à correction.

    Si aucun paquet n'est proposé, laisse la personne saisir un nom ou passer.
    """
    if proposal.origin == "aucun paquet":
        print(f"\nModule importé : {proposal.module}\n{proposal.justification}")
        return _ask_package("Nom du paquet (Entrée pour ignorer) : ")
    origin = {
        "table": "table de correspondances",
        "llm": "LLM, à vérifier",
        "nom identique": "hypothèse (même nom que le module), à vérifier",
    }[proposal.origin]
    print(
        f"\nModule importé : {proposal.module}\n"
        f"Paquet à installer : {proposal.package}\n"
        f"Proposé par : {origin}\n"
        f"Raison : {proposal.justification}"
    )
    while True:
        choice = input("Accepter ? [o = oui, n = non, m = modifier] ").strip().lower()
        if choice == "o":
            return proposal.package
        if choice in {"n", ""}:
            return None
        if choice == "m":
            return _ask_package("Autre nom de paquet : ")


def _write_file(output: Path, content: str) -> bool:
    """Crée le fichier sans écraser l'existant, sauf accord explicite.

    Renvoie False si l'écrasement est refusé.
    """
    try:
        with output.open("x", encoding="utf-8") as stream:
            stream.write(content)
    except FileExistsError:
        if input(f"Écraser {output} ? [o/N] ").strip().lower() != "o":
            print("Écrasement refusé, fichier inchangé.")
            return False
        output.write_text(content, encoding="utf-8")
    return True


def _write_requirements(output: Path, packages: Sequence[str]) -> None:
    if not _write_file(output, "".join(f"{package}\n" for package in packages)):
        return
    count = len(packages)
    label = "paquet" if count == 1 else "paquets"
    print(
        f"{output} écrit ({count} {label}). Rien n'a été installé : "
        f"pip install -r {output}"
    )


def _run_deps(summary: NotebookSummary, output: Path, config: LlmConfig | None) -> int:
    """Soumet les paquets à validation en mode interactif, sans les installer.

    Seuls les noms acceptés sont écrits, après dédoublonnage par nom normalisé.
    """
    if config is None:
        print("LLM : non configuré (table et hypothèses)")
    else:
        print(f"LLM : {config.model} sur {urlsplit(config.url).hostname}")

    if not summary.other_modules:
        print("Aucun import à vérifier, aucun fichier écrit.")
        return 0
    if not _is_interactive():
        print("Entrée non interactive, aucun fichier écrit.", file=sys.stderr)
        return 1

    client = OpenAiCompatibleClient(config) if config is not None else None
    proposals, warnings = resolve_packages(summary.other_modules, client)
    for warning in warnings:
        print(f"Avertissement : {warning}", file=sys.stderr)

    packages: dict[str, str] = {}
    try:
        for proposal in proposals:
            package = _confirm_package(proposal)
            if package is not None:
                packages.setdefault(re.sub(r"[-_.]+", "-", package).lower(), package)
        if packages:
            _write_requirements(output, tuple(packages.values()))
        else:
            print("Aucun paquet accepté, aucun fichier écrit.")
    except EOFError:
        print("Fin de saisie, aucun fichier écrit.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrompu, aucun fichier écrit.", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Impossible d'écrire le fichier de dépendances : {error}", file=sys.stderr)
        return 1
    return 0


def _confirm_path(cell_number: int, text: str, proposal: PathProposal) -> bool:
    """Demande l'accord sur un aperçu avant/après, en signalant les chemins déduits."""
    replaced = replace_paths(text, [proposal])
    line_start = text.rfind("\n", 0, proposal.start) + 1
    line_end = text.find("\n", proposal.end)
    line_end = len(text) if line_end == -1 else line_end
    shift = len(replaced) - len(text)
    print(f"\nCellule {cell_number}")
    for line in text[line_start:line_end].splitlines():
        print(f"- {line}")
    for line in replaced[line_start:line_end + shift].splitlines():
        print(f"+ {line}")
    if proposal.deduced:
        print("Déduit de la fin du chemin, trouvée dans le projet : à vérifier.")
    while True:
        choice = input("Accepter ? [o = oui, n = non] ").strip().lower()
        if choice == "o":
            return True
        if choice in {"n", ""}:
            return False


def _cell_text(cell: dict) -> str:
    source = cell["source"]
    return source if isinstance(source, str) else "".join(source)


def _ask_replacements(cells: list, project_dir: Path) -> int:
    """Applique en mémoire les seuls remplacements acceptés dans les cellules de code.

    Préserve la forme de la source : texte ou liste de lignes.
    """
    accepted = 0
    for index, cell in enumerate(cells):
        if cell["cell_type"] != "code":
            continue
        text = _cell_text(cell)
        kept = []
        for proposal in propose_project_paths(text, project_dir):
            if proposal.relative is None:
                print(
                    f"\nCellule {index + 1} : {proposal.original} : "
                    "hors du dossier du projet, à remplacer à la main."
                )
            elif _confirm_path(index + 1, text, proposal):
                kept.append(proposal)
        if kept:
            new_text = replace_paths(text, kept)
            if isinstance(cell["source"], list):
                new_text = re.findall(r"[^\n]*\n|[^\n]+", new_text)
            cell["source"] = new_text
            accepted += len(kept)
    return accepted


def _print_paths_report(original: NotebookSummary, copy: NotebookSummary) -> None:
    """Compare les lectures absentes et signale les chemins dynamiques de la copie."""
    before = len(_missing_inputs(original))
    missing = _missing_inputs(copy)
    print("Vérification de la copie (analyse statique, sans l'exécuter) :")
    print(f"  Fichiers lus absents : {before} avant, {len(missing)} après")
    for reference in missing:
        print(f"  - {reference.expression} (cellule {reference.cell_number})")
    dynamic = sum(
        reference.availability == "chemin dynamique, non vérifié"
        for reference in copy.file_references
    )
    if dynamic:
        print(f"  Chemins dynamiques, non vérifiés : {dynamic}")


def _run_paths(summary: NotebookSummary, output: Path) -> int:
    """Prépare une copie du notebook et ne l'écrit que si un remplacement est accepté.

    Refuse une entrée non interactive si des propositions doivent être validées.
    """
    notebook = json.loads(summary.path.read_text(encoding="utf-8"))
    if summary.unanalyzed_code_cells:
        print(
            "Cellules de code non analysées "
            f"(syntaxe non Python standard) : {summary.unanalyzed_code_cells}"
        )
    needs_question = any(
        proposal.relative is not None
        for cell in notebook["cells"]
        if cell["cell_type"] == "code"
        for proposal in propose_project_paths(_cell_text(cell), summary.project_dir)
    )
    if needs_question and not _is_interactive():
        print("Entrée non interactive, aucun fichier écrit.", file=sys.stderr)
        return 1

    try:
        accepted = _ask_replacements(notebook["cells"], summary.project_dir)
        if not accepted:
            print("Aucun remplacement accepté, aucun fichier écrit.")
            return 0
        content = json.dumps(notebook, indent=1, ensure_ascii=False) + "\n"
        if not _write_file(output, content):
            return 0
    except EOFError:
        print("Fin de saisie, aucun fichier écrit.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrompu, aucun fichier écrit.", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Impossible d'écrire la copie du notebook : {error}", file=sys.stderr)
        return 1
    label = "remplacement" if accepted == 1 else "remplacements"
    print(f"{output} écrit ({accepted} {label}). L'original n'a pas été modifié.")
    print(f"Les chemins relatifs supposent une exécution depuis {summary.project_dir}.")
    try:
        copy = inspect_notebook(output, project_dir=summary.project_dir)
    except (OSError, NotebookFormatError) as error:
        print(f"Impossible d'inspecter la copie du notebook : {error}", file=sys.stderr)
        return 1
    _print_paths_report(summary, copy)
    return 0


def _add_notebook_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("notebook", type=Path, help="Chemin vers le fichier .ipynb.")
    parser.add_argument(
        "--project-dir",
        type=Path,
        help=(
            "Dossier de référence pour les fichiers et modules locaux "
            "(défaut : dossier du notebook)."
        ),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Analyse les arguments et lance le diagnostic ou la commande de reprise demandée."""
    parser = argparse.ArgumentParser(prog="chrysalide")
    subparsers = parser.add_subparsers(dest="command", required=True)
    inspect_parser = subparsers.add_parser("inspect", help="Résumer un notebook sans l'exécuter.")
    deps_parser = subparsers.add_parser("deps", help="Proposer des paquets à partir des imports.")
    paths_parser = subparsers.add_parser(
        "paths", help="Proposer des chemins relatifs au dossier du projet."
    )
    ui_parser = subparsers.add_parser("ui", help="Ouvrir le bilan dans un navigateur local.")
    ui_parser.add_argument("notebook", nargs="?", help="Chemin vers le fichier .ipynb.")
    ui_parser.add_argument("--project-dir", help="Dossier de référence, facultatif.")
    _add_notebook_arguments(inspect_parser)
    _add_notebook_arguments(deps_parser)
    _add_notebook_arguments(paths_parser)
    deps_parser.add_argument(
        "--output", type=Path, default=Path("requirements.txt"),
        help="Fichier de dépendances à écrire (défaut : requirements.txt).",
    )
    paths_parser.add_argument(
        "--output", type=Path,
        help="Copie du notebook à écrire (défaut : <nom>.chrysalide.ipynb, à côté de l'original).",
    )
    arguments = parser.parse_args(argv)

    if arguments.command == "ui":
        return run_ui(arguments.notebook, arguments.project_dir)

    try:
        summary = inspect_notebook(arguments.notebook, project_dir=arguments.project_dir)
    except OSError as error:
        parser.error(f"Impossible d'accéder au notebook ou au dossier du projet : {error}")
    except NotebookFormatError as error:
        parser.error(str(error))

    if arguments.command == "inspect":
        print(_format_summary(summary))
        return 0
    output = arguments.output
    if arguments.command == "paths" and output is None:
        output = arguments.notebook.with_name(
            f"{arguments.notebook.stem}.chrysalide.ipynb"
        )
    if output.exists() and output.samefile(arguments.notebook):
        command_parser = paths_parser if arguments.command == "paths" else deps_parser
        command_parser.error("--output désigne le notebook d'origine, qui n'est jamais modifié.")
    if arguments.command == "paths":
        return _run_paths(summary, output)
    try:
        config = LlmConfig.from_env(llm_environ())
    except LlmError as error:
        deps_parser.error(str(error))
    return _run_deps(summary, output, config)
