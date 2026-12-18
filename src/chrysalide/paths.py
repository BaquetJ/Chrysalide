"""Détection statique des chemins propres à une machine."""

import ast
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import PurePath, PurePosixPath, PureWindowsPath

from chrysalide.cells import parse_cell


@dataclass(frozen=True)
class PathProposal:
    """Chemin d'origine, bornes de découpage du littéral et chemin relatif éventuel."""

    original: str
    start: int
    end: int
    relative: str | None


def _string_literals(tree: ast.AST) -> Iterator[tuple[ast.Constant, str]]:
    pending = [tree]
    while pending:
        node = pending.pop()
        if isinstance(node, ast.JoinedStr):
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node, node.value
        pending.extend(ast.iter_child_nodes(node))


def _machine_path(value: str) -> PurePath | None:
    if re.match(r"[A-Za-z]:[\\/]", value):
        return PureWindowsPath(value)
    if value.startswith(("/home/", "/Users/", "/content/drive/")):
        return PurePosixPath(value)
    return None


def _relative_path(path: PurePath, project_dir: PurePath, original: str) -> str | None:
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
    start = line_starts[line - 1]
    line_bytes = source[start:line_starts[line]].encode("utf-8")
    return start + len(line_bytes[:byte_column].decode("utf-8"))


def _literal(old_literal: str, value: str) -> str:
    match = re.match(r"([A-Za-z]*)('''|\"\"\"|'|\")", old_literal)
    assert match is not None
    prefix, quote = match.groups()
    if "r" in prefix.lower() and "\\" not in value and quote[0] not in value:
        return f"{prefix}{quote}{value}{quote}"
    # Un préfixe r ne peut pas représenter tous les caractères : on échappe sans lui.
    escaped = value.replace("\\", "\\\\").replace(quote[0], "\\" + quote[0])
    escaped = escaped.replace("\n", "\\n").replace("\r", "\\r")
    return f"{prefix.replace('r', '').replace('R', '')}{quote}{escaped}{quote}"


def replace_paths(source: str, proposals: Iterable[PathProposal]) -> str:
    """Remplace les littéraux par leur chemin relatif ; les propositions sans chemin sont ignorées."""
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
