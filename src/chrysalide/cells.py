"""Prépare le code des cellules pour l'analyse syntaxique Python.

Les commandes IPython ne relèvent pas de la syntaxe Python standard.
Seules les formes reconnues sont neutralisées, après un échec de l'analyse
et sans changer le nombre de lignes. Aucune commande n'est exécutée.
"""

import ast
import re

_TRANSPARENT_CELL_MAGICS = {"time", "timeit", "capture"}
_LINE_COMMAND = re.compile(r"(\s*)(?:[%!](?!%)|\?+[\w.]+\s*$|[\w.]+\?{1,2}\s*$)")
_ASSIGNED_COMMAND = re.compile(r"(\s*[\w.]+(?:\s*,\s*[\w.]+)*\s*=\s*)[%!](?!%)")
_CELL_MAGIC = re.compile(r"%%(\w+)")


def _neutralize(line: str, is_first: bool) -> str | None:
    """Remplace une commande reconnue par du Python sans exécuter la commande.

    Seules les magies de cellule dont le corps reste analysable sont admises en tête.
    """
    content = line.rstrip("\r\n")
    ending = line[len(content):]
    if is_first and (cell_magic := _CELL_MAGIC.match(content)):
        return "pass" + ending if cell_magic[1] in _TRANSPARENT_CELL_MAGICS else None
    if assigned := _ASSIGNED_COMMAND.match(content):
        return assigned[1] + "None" + ending
    if command := _LINE_COMMAND.match(content):
        return command[1] + "pass" + ending
    return None


def parse_cell(source: str) -> tuple[ast.Module, int] | None:
    """Renvoie l'arbre de la cellule et le nombre de lignes IPython neutralisées, ou None."""
    # Le nombre de lignes ne change pas, pour que les positions de l'arbre restent
    # valables sur le code d'origine.
    lines = re.findall(r"[^\r\n]*(?:\r\n?|\n)|[^\r\n]+", source)
    neutralized = 0
    while True:
        try:
            return ast.parse("".join(lines)), neutralized
        except SyntaxError as error:
            index = (error.lineno or 0) - 1
            if not 0 <= index < len(lines):
                return None
            original = lines[index]
            replacement = _neutralize(original, index == 0)
            if replacement is None:
                return None
            lines[index] = replacement
            neutralized += 1
            while original.rstrip("\r\n").endswith("\\") and index + 1 < len(lines):
                index += 1
                original = lines[index]
                lines[index] = original[len(original.rstrip("\r\n")):]
                neutralized += 1
