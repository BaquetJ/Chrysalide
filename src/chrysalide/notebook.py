"""Dresse un bilan statique des cellules, des imports et des accès aux fichiers.

Le notebook n'est ni exécuté ni modifié. Un premier passage prépare les arbres
syntaxiques et repère les noms dont la valeur n'est pas fiable ; le second
examine les accès aux fichiers. Un chemin non résolu est signalé comme
dynamique plutôt que déclaré absent sans vérification.
"""

from __future__ import annotations

import ast
import json
import os
import re
import stat
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chrysalide.cells import parse_cell

REMOTE_FILE_AVAILABILITY = "adresse distante, non vérifiée"

_READ_FUNCTIONS = {
    "read_csv",
    "read_excel",
    "read_feather",
    "read_hdf",
    "read_json",
    "read_parquet",
    "read_pickle",
    "read_table",
    "read_text",
    "read_bytes",
    "loadtxt",
    "genfromtxt",
}
_WRITE_FUNCTIONS = {
    "to_csv",
    "to_excel",
    "to_feather",
    "to_hdf",
    "to_json",
    "to_parquet",
    "to_pickle",
    "write_text",
    "write_bytes",
}
_CHECK_FUNCTIONS = {"is_file", "is_dir"}
_PATH_ARGUMENT_NAMES = {
    "file",
    "filename",
    "filepath",
    "filepath_or_buffer",
    "path",
    "path_or_buf",
}


class NotebookFormatError(ValueError):
    """Signale un fichier qui ne respecte pas le format Jupyter pris en charge."""


@dataclass(frozen=True)
class NotebookFileReference:
    """Accès à un fichier repéré sans exécuter la cellule de code."""

    expression: str
    operation: str
    cell_number: int
    availability: str


@dataclass(frozen=True)
class NotebookSummary:
    """Bilan structurel du notebook, établi sans l'exécuter."""

    path: Path
    project_dir: Path
    total_cells: int
    code_cells: int
    markdown_cells: int
    raw_cells: int
    code_cells_with_outputs: int
    imported_modules: tuple[str, ...]
    standard_modules: tuple[str, ...]
    project_modules: tuple[str, ...]
    other_modules: tuple[str, ...]
    file_references: tuple[NotebookFileReference, ...]
    unanalyzed_code_cells: int
    ignored_ipython_lines: int


def missing_inputs(summary: NotebookSummary) -> list[NotebookFileReference]:
    """Renvoie les lectures dont le fichier est absent à l'emplacement vérifié."""
    return [
        reference
        for reference in summary.file_references
        if reference.operation == "lecture"
        and reference.availability == "absent à l'emplacement vérifié"
    ]


def _uncertain_path_names(trees: Iterable[ast.Module]) -> set[str]:
    """Renvoie les noms des paramètres et ceux modifiés hors des affectations directes.

    Même une affectation simple dans une autre cellule ne rend pas ces noms fiables.
    """
    names: set[str] = set()
    for tree in trees:
        direct_targets: set[ast.expr] = set()
        for statement in tree.body:
            if isinstance(statement, ast.Assign):
                direct_targets.update(statement.targets)
            elif isinstance(statement, ast.AnnAssign):
                direct_targets.add(statement.target)

        for node in ast.walk(tree):
            if isinstance(node, ast.arg):
                names.add(node.arg)
            elif (
                isinstance(node, ast.Name)
                and isinstance(node.ctx, (ast.Store, ast.Del))
                and node not in direct_targets
            ):
                names.add(node.id)
    return names


def _static_path_value(node: ast.AST, aliases: dict[str, str]) -> str | None:
    """Reconstitue un chemin à partir de chaînes et d'alias connus, sans évaluer le code.

    Renvoie None dès qu'une partie ne relève pas des formes prises en charge.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return aliases.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Div)):
        left = _static_path_value(node.left, aliases)
        right = _static_path_value(node.right, aliases)
        if left is not None and right is not None:
            return left + right if isinstance(node.op, ast.Add) else str(Path(left) / right)
    if isinstance(node, ast.JoinedStr):
        fragments: list[str] = []
        for part in node.values:
            if isinstance(part, ast.FormattedValue):
                if part.conversion != -1 or part.format_spec is not None:
                    return None
                part = part.value
            fragment = _static_path_value(part, aliases)
            if fragment is None:
                return None
            fragments.append(fragment)
        return "".join(fragments)
    if isinstance(node, ast.Call):
        function = ast.unparse(node.func)
        if function in {"Path", "pathlib.Path"} and len(node.args) == 1:
            value = _static_path_value(node.args[0], aliases)
            return str(Path(value)) if value is not None else None
        if function in {"os.path.join", "ntpath.join", "posixpath.join"}:
            parts = [_static_path_value(argument, aliases) for argument in node.args]
            if parts and all(part is not None for part in parts):
                return str(Path(parts[0]).joinpath(*parts[1:]))
    return None


def _file_availability(path_expression: str | None, notebook_directory: Path) -> str:
    """Vérifie les chemins locaux résolus depuis le dossier de référence.

    Distingue une absence constatée d'une erreur d'accès ou d'un chemin non vérifié.
    """
    if path_expression is None:
        return "chemin dynamique, non vérifié"

    scheme = re.match(r"([a-zA-Z][a-zA-Z0-9+.-]+):[/\\]", path_expression)
    if scheme is not None and scheme[1].lower() != "file":
        return REMOTE_FILE_AVAILABILITY

    candidate = Path(path_expression)
    if not candidate.is_absolute():
        candidate = notebook_directory / candidate

    try:
        candidate.stat()
    except FileNotFoundError:
        return "absent à l'emplacement vérifié"
    except OSError:
        return "impossible à vérifier"
    return "présent à l'emplacement vérifié"


def _track_file_production(
    path_expression: str,
    notebook_directory: Path,
    operation: str,
    cell_number: int,
    availability: str,
    produced_files: dict[Path, int],
) -> str:
    """Mémorise la première cellule qui écrit chaque chemin local.

    Une lecture d'un fichier absent n'est expliquée que par une cellule précédente.
    """
    missing_read = operation == "lecture" and availability == "absent à l'emplacement vérifié"
    if operation != "écriture" and not (missing_read and produced_files):
        return availability

    normalized = Path(os.path.normpath(notebook_directory / path_expression))
    if operation == "écriture":
        produced_files.setdefault(normalized, cell_number)
    else:
        producer = produced_files.get(normalized)
        # Dans la même cellule, l'analyse ne garantit pas que l'écriture précède la lecture.
        if producer is not None and producer < cell_number:
            return f"produit par la cellule {producer}"
    return availability


def _import_groups(
    imported_modules: set[str], notebook_directory: Path
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Classe les imports entre bibliothèque standard, projet et autres, sans les charger.

    Un import relatif est classé dans le projet ; pour un import absolu, seul
    le nom racine sert à repérer un fichier ou un dossier local.
    """
    standard_modules = set(sys.stdlib_module_names)
    standard: set[str] = set()
    project: set[str] = set()
    other: set[str] = set()

    for module in imported_modules:
        root_module = module.lstrip(".").split(".", maxsplit=1)[0]
        if module.startswith("."):
            project.add(module)
        elif root_module in standard_modules:
            standard.add(module)
        elif (
            (notebook_directory / root_module).is_dir()
            or (notebook_directory / f"{root_module}.py").is_file()
        ):
            project.add(module)
        else:
            other.add(module)

    return tuple(sorted(standard)), tuple(sorted(project)), tuple(sorted(other))


def _called_function_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _imported_names(trees: Iterable[ast.Module]) -> set[str]:
    """Recense les noms liés par les imports dans toutes les cellules analysées."""
    return {
        alias.asname or alias.name.split(".", maxsplit=1)[0]
        for tree in trees
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
        if alias.name != "*"
    }


def _open_uses_object(call: ast.Call, imported_names: set[str]) -> bool:
    """Distingue une méthode de fichier d'un appel importé qui reçoit un chemin."""
    if not isinstance(call.func, ast.Attribute):
        return False
    owner = call.func.value
    while isinstance(owner, ast.Attribute):
        owner = owner.value
    if not isinstance(owner, ast.Name) or owner.id not in imported_names:
        return True
    if any(keyword.arg in _PATH_ARGUMENT_NAMES for keyword in call.keywords):
        return False
    if not call.args:
        return True
    first = call.args[0]
    return (
        isinstance(first, ast.Constant)
        and isinstance(first.value, str)
        and 1 <= len(first.value) <= 3
        and all(flag in "rwaxbt+" for flag in first.value)
    )


def _file_reference(
    call: ast.Call,
    cell_number: int,
    path_aliases: dict[str, str],
    notebook_directory: Path,
    produced_files: dict[Path, int],
    imported_names: set[str],
) -> NotebookFileReference | None:
    """Caractérise un accès à partir du nom de l'appel, sans résoudre l'objet appelé.

    Le chemin peut être porté par l'objet ou passé en argument selon l'appel reconnu.
    """
    function_name = _called_function_name(call)
    open_uses_object = False
    if function_name in _READ_FUNCTIONS:
        operation = "lecture"
    elif function_name in _WRITE_FUNCTIONS:
        operation = "écriture"
    elif function_name in _CHECK_FUNCTIONS:
        operation = "vérification"
    elif function_name == "open":
        open_uses_object = _open_uses_object(call, imported_names)
        mode_index = 0 if open_uses_object else 1
        mode = next(
            (keyword.value for keyword in call.keywords if keyword.arg == "mode"),
            call.args[mode_index] if len(call.args) > mode_index else None,
        )
        if mode is None:
            operation = "lecture"
        elif isinstance(mode, ast.Constant) and isinstance(mode.value, str):
            operation = (
                "écriture" if mode.value.lstrip("bt+")[:1] in {"w", "a", "x"} else "lecture"
            )
        else:
            operation = "accès"
    elif function_name == "load" and isinstance(call.func, ast.Attribute):
        owner = ast.unparse(call.func.value).split(".", maxsplit=1)[0]
        if owner not in {"joblib", "pickle", "torch"}:
            return None
        operation = "lecture"
    else:
        return None

    if isinstance(call.func, ast.Attribute) and (
        open_uses_object
        or function_name in {"read_text", "read_bytes", "write_text", "write_bytes", "is_file", "is_dir"}
    ):
        path_node = call.func.value
    elif call.args and function_name != "open":
        path_node = call.args[0]
    else:
        path_node = next(
            (
                keyword.value
                for keyword in call.keywords
                if keyword.arg in _PATH_ARGUMENT_NAMES
            ),
            call.args[0] if call.args else None,
        )

    if path_node is None:
        return None

    path_expression = _static_path_value(path_node, path_aliases)
    availability = _file_availability(path_expression, notebook_directory)
    if path_expression is not None and availability != REMOTE_FILE_AVAILABILITY:
        availability = _track_file_production(
            path_expression,
            notebook_directory,
            operation,
            cell_number,
            availability,
            produced_files,
        )
    return NotebookFileReference(
        expression=ast.unparse(path_node),
        operation=operation,
        cell_number=cell_number,
        availability=availability,
    )


def inspect_notebook(
    path: str | Path, *, project_dir: str | Path | None = None
) -> NotebookSummary:
    """Inspecte le notebook sans l'exécuter.

    Le dossier de référence est celui du projet s'il est fourni, sinon celui du notebook.
    """
    notebook_path = Path(path)
    try:
        notebook: Any = json.loads(notebook_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise NotebookFormatError(
            f"Le fichier n'est pas un JSON valide (ligne {error.lineno}, colonne {error.colno})."
        ) from error
    except UnicodeDecodeError as error:
        raise NotebookFormatError("Le fichier doit être encodé en UTF-8.") from error

    context_directory = (
        Path(project_dir) if project_dir is not None else notebook_path.parent
    ).resolve()
    if not stat.S_ISDIR(context_directory.stat().st_mode):
        raise NotADirectoryError(
            f"Le dossier du projet n'est pas un répertoire : {context_directory}"
        )

    if not isinstance(notebook, dict):
        raise NotebookFormatError("Le contenu du fichier doit être un objet JSON.")
    if notebook.get("nbformat") != 4:
        raise NotebookFormatError("Seuls les notebooks Jupyter au format 4 sont pris en charge.")

    cells = notebook.get("cells")
    if not isinstance(cells, list):
        raise NotebookFormatError("Le notebook doit contenir une liste de cellules.")

    counts = {"code": 0, "markdown": 0, "raw": 0}
    code_cells_with_outputs = 0
    imported_modules: set[str] = set()
    file_references: set[NotebookFileReference] = set()
    unanalyzed_code_cells = 0
    ignored_ipython_lines = 0
    parsed_cells: list[tuple[int, ast.Module]] = []
    for index, cell in enumerate(cells):
        if not isinstance(cell, dict):
            raise NotebookFormatError(f"La cellule {index} doit être un objet JSON.")

        cell_type = cell.get("cell_type")
        if not isinstance(cell_type, str) or cell_type not in counts:
            raise NotebookFormatError(
                f"Type de cellule non pris en charge à l'index {index}: {cell_type!r}."
            )
        counts[cell_type] += 1

        source = cell.get("source")
        if not isinstance(source, (str, list)) or (
            isinstance(source, list) and not all(isinstance(part, str) for part in source)
        ):
            raise NotebookFormatError(f"La source de la cellule {index} doit être du texte.")

        if cell_type == "code":
            outputs = cell.get("outputs", [])
            if not isinstance(outputs, list):
                raise NotebookFormatError(
                    f"Les sorties de la cellule {index} doivent être une liste."
                )
            if outputs:
                code_cells_with_outputs += 1
            source_text = source if isinstance(source, str) else "".join(source)
            parsed = parse_cell(source_text)
            if parsed is None:
                unanalyzed_code_cells += 1
                continue
            syntax_tree, neutralized = parsed
            ignored_ipython_lines += neutralized

            parsed_cells.append((index + 1, syntax_tree))
            for node in ast.walk(syntax_tree):
                if isinstance(node, ast.Import):
                    imported_modules.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    imported_modules.add("." * node.level + (node.module or ""))

    uncertain_names = _uncertain_path_names(tree for _, tree in parsed_cells)
    imported_names = _imported_names(tree for _, tree in parsed_cells)
    path_aliases: dict[str, str] = {}
    produced_files: dict[Path, int] = {}
    # Une réaffectation incertaine, même plus loin, doit écarter l'alias dès le départ.
    for cell_number, syntax_tree in parsed_cells:
        for statement in syntax_tree.body:
            for node in ast.walk(statement):
                if isinstance(node, ast.Call):
                    reference = _file_reference(
                        node,
                        cell_number,
                        path_aliases,
                        context_directory,
                        produced_files,
                        imported_names,
                    )
                    if reference is not None:
                        file_references.add(reference)

            if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
                continue
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
            value_node = statement.value
            value = _static_path_value(value_node, path_aliases) if value_node is not None else None
            for target in targets:
                if isinstance(target, ast.Name) and target.id not in uncertain_names:
                    if value is None:
                        path_aliases.pop(target.id, None)
                    else:
                        path_aliases[target.id] = value

    standard_modules, project_modules, other_modules = _import_groups(
        imported_modules,
        context_directory,
    )

    return NotebookSummary(
        path=notebook_path,
        project_dir=context_directory,
        total_cells=len(cells),
        code_cells=counts["code"],
        markdown_cells=counts["markdown"],
        raw_cells=counts["raw"],
        code_cells_with_outputs=code_cells_with_outputs,
        imported_modules=tuple(sorted(imported_modules)),
        standard_modules=standard_modules,
        project_modules=project_modules,
        other_modules=other_modules,
        file_references=tuple(
            sorted(
                file_references,
                key=lambda item: (
                    item.cell_number,
                    item.operation,
                    item.expression,
                    item.availability,
                ),
            )
        ),
        unanalyzed_code_cells=unanalyzed_code_cells,
        ignored_ipython_lines=ignored_ipython_lines,
    )
