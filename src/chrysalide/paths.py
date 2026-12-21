"""Détecte les chemins propres à une machine, propose et applique des remplacements.

`propose_paths` relativise les chemins sous le projet sans accès disque ;
`propose_project_paths` cherche aussi sur disque les fins de chemins non résolus.
Les remplacements portent sur le texte des cellules, sans écrire de fichier.
"""

import ast
import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

from chrysalide.cells import parse_cell


@dataclass(frozen=True)
class PathProposal:
    """Chemin d'origine, bornes de découpage du littéral et chemin relatif éventuel."""

    original: str
    start: int
    end: int
    relative: str | None
    deduced: bool = False


def _string_literals(tree: ast.AST) -> Iterator[tuple[ast.Constant, str]]:
    """Relève les chaînes littérales hors des f-strings, qui ne sont pas réécrites."""
    pending = [tree]
    while pending:
        node = pending.pop()
        if isinstance(node, ast.JoinedStr):
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node, node.value
        pending.extend(ast.iter_child_nodes(node))


def _machine_path(value: str) -> PurePath | None:
    """Reconnaît les lecteurs Windows et certains préfixes Unix liés à une machine.

    Interprète chaque chemin dans son propre format, quel que soit le système hôte.
    """
    if re.match(r"[A-Za-z]:[\\/]", value):
        return PureWindowsPath(value)
    if value.startswith(("/home/", "/Users/", "/content/drive/")):
        return PurePosixPath(value)
    return None


def _relative_path(path: PurePath, project_dir: PurePath, original: str) -> str | None:
    """Relativise seulement un chemin de même format situé sous le projet, sans `..`.

    Conserve un séparateur final s'il était présent dans le chemin d'origine.
    """
    windows = isinstance(path, PureWindowsPath)
    if windows != isinstance(project_dir, PureWindowsPath):
        return None
    if not path.is_relative_to(project_dir):
        return None
    relative = path.relative_to(project_dir)
    if ".." in relative.parts:
        return None
    separators = ("/", "\\") if windows else ("/",)
    return relative.as_posix() + ("/" if original.endswith(separators) else "")


def _offset(source: str, line_starts: list[int], line: int, byte_column: int) -> int:
    """Convertit une position de l'arbre syntaxique en indice dans le texte de la cellule."""
    start = line_starts[line - 1]
    # L'AST compte les colonnes en octets UTF-8, alors que le découpage se fait en caractères.
    line_bytes = source[start:line_starts[line]].encode("utf-8")
    return start + len(line_bytes[:byte_column].decode("utf-8"))


def _literal(old_literal: str, value: str) -> str:
    """Reforme le littéral en gardant ses guillemets et, si possible, son préfixe brut."""
    match = re.match(r"([A-Za-z]*)('''|\"\"\"|'|\")", old_literal)
    assert match is not None
    prefix, quote = match.groups()
    if "r" in prefix.lower() and not any(character in value for character in "\\'\"\n\r"):
        return f"{prefix}{quote}{value}{quote}"
    # Un préfixe r ne peut pas représenter tous les caractères : on échappe sans lui.
    escaped = value.replace("\\", "\\\\").replace(quote[0], "\\" + quote[0])
    escaped = escaped.replace("\n", "\\n").replace("\r", "\\r")
    return f"{prefix.replace('r', '').replace('R', '')}{quote}{escaped}{quote}"


def replace_paths(source: str, proposals: Iterable[PathProposal]) -> str:
    """Remplace les littéraux par leur chemin relatif ; les propositions sans chemin sont ignorées."""
    # Partir de la fin évite de décaler les bornes des remplacements encore à faire.
    for proposal in sorted(proposals, key=lambda proposal: proposal.start, reverse=True):
        if proposal.relative is None:
            continue
        literal = _literal(source[proposal.start:proposal.end], proposal.relative)
        source = source[:proposal.start] + literal + source[proposal.end:]
    return source


def propose_paths(source: str, project_dir: PurePath) -> tuple[PathProposal, ...]:
    """Repère sans accès disque les chemins absolus et les relativise sous le projet."""
    parsed = parse_cell(source)
    if parsed is None:
        return ()
    tree, _ = parsed

    line_starts = [0, *(match.end() for match in re.finditer(r"\r\n?|\n", source)), len(source)]
    proposals = []
    for node, value in _string_literals(tree):
        path = _machine_path(value)
        if path is None:
            continue
        assert node.end_lineno is not None and node.end_col_offset is not None
        proposals.append(
            PathProposal(
                value,
                _offset(source, line_starts, node.lineno, node.col_offset),
                _offset(source, line_starts, node.end_lineno, node.end_col_offset),
                _relative_path(path, project_dir, value),
            )
        )
    return tuple(sorted(proposals, key=lambda proposal: proposal.start))


def _deduce_path(original: str, project_dir: Path) -> str | None:
    """Retient le plus long suffixe du chemin qui existe sous le projet.

    Un séparateur final impose de trouver un dossier, pas un fichier.
    """
    path = _machine_path(original)
    assert path is not None
    parts = path.parts[1:]
    if ".." in parts:
        return None
    separators = ("/", "\\") if isinstance(path, PureWindowsPath) else ("/",)
    needs_directory = original.endswith(separators)
    for start in range(len(parts)):
        suffix = parts[start:]
        relative = "/".join(suffix)
        local_path = Path(relative)
        # Un composant étranger ne doit pas devenir une racine ou un séparateur local.
        if local_path.parts != suffix:
            continue
        candidate = project_dir / local_path
        try:
            exists = candidate.is_dir() if needs_directory else candidate.exists()
        except OSError:
            continue
        if exists:
            return relative + ("/" if needs_directory else "")
    return None


def propose_project_paths(source: str, project_dir: Path) -> tuple[PathProposal, ...]:
    """Complète les propositions avec les fins de chemins présentes dans le projet."""
    proposals = []
    for proposal in propose_paths(source, project_dir):
        if proposal.relative is None:
            relative = _deduce_path(proposal.original, project_dir)
            if relative is not None:
                proposal = replace(proposal, relative=relative, deduced=True)
        proposals.append(proposal)
    return tuple(proposals)


def cell_text(cell: dict) -> str:
    """Réunit les lignes d'une source de cellule si nécessaire."""
    source = cell["source"]
    return source if isinstance(source, str) else "".join(source)


def notebook_proposals(cells: list[dict], project_dir: Path) -> list[tuple[int, PathProposal]]:
    """Liste les propositions dans l'ordre des cellules de code et de leur texte."""
    return [
        (index, proposal)
        for index, cell in enumerate(cells)
        if cell["cell_type"] == "code"
        for proposal in propose_project_paths(cell_text(cell), project_dir)
    ]


def proposal_context(text: str, proposal: PathProposal) -> tuple[str, str, str]:
    """Découpe les lignes touchées en contexte avant, littéral et contexte après."""
    line_start = text.rfind("\n", 0, proposal.start) + 1
    line_end = text.find("\n", proposal.end)
    line_end = len(text) if line_end == -1 else line_end
    return text[line_start:proposal.start], text[proposal.start:proposal.end], text[proposal.end:line_end]


def proposal_lines(text: str, proposal: PathProposal) -> tuple[list[str], list[str]]:
    """Extrait les lignes touchées avant et après le remplacement."""
    before, literal, after = proposal_context(text, proposal)
    replacement = literal if proposal.relative is None else _literal(literal, proposal.relative)
    return (before + literal + after).splitlines(), (before + replacement + after).splitlines()


def apply_proposals(cells: list[dict], accepted: Iterable[tuple[int, PathProposal]]) -> int:
    """Applique les remplacements retenus et préserve la forme de chaque source."""
    by_cell: dict[int, list[PathProposal]] = {}
    for index, proposal in accepted:
        if proposal.relative is not None:
            by_cell.setdefault(index, []).append(proposal)
    for index, proposals in by_cell.items():
        cell = cells[index]
        text = replace_paths(cell_text(cell), proposals)
        cell["source"] = re.findall(r"[^\n]*\n|[^\n]+", text) if isinstance(cell["source"], list) else text
    return sum(map(len, by_cell.values()))


def copy_path(notebook: Path) -> Path:
    """Renvoie le chemin par défaut de la copie, à côté de l'original."""
    return notebook.with_name(f"{notebook.stem}.chrysalide.ipynb")


def copy_content(notebook: dict) -> str:
    """Sérialise un notebook dans le format commun des copies."""
    return json.dumps(notebook, indent=1, ensure_ascii=False) + "\n"
