"""Réunit les correspondances non ambiguës entre modules et paquets PyPI.

Un même import peut être fourni par plusieurs paquets : ces cas restent hors
de la table pour ne pas présenter une hypothèse comme une certitude.
La validation porte sur la forme du nom, sans interroger PyPI.
"""

from __future__ import annotations

import re

# Uniquement des modules fournis par un seul paquet connu ; les cas ambigus
# (jwt, Crypto, magic, serial, cv2…) passent par le LLM ou par l'utilisateur.
MODULE_TO_PACKAGE: dict[str, str] = {
    "bs4": "beautifulsoup4",
    "dateutil": "python-dateutil",
    "dotenv": "python-dotenv",
    "PIL": "pillow",
    "skimage": "scikit-image",
    "sklearn": "scikit-learn",
    "yaml": "pyyaml",
}

# Format d'un nom de paquet selon PEP 508 (la casse n'est pas significative).
_PACKAGE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?$")


def is_valid_package_name(name: str) -> bool:
    """Vérifie que le nom respecte le format des paquets PyPI (PEP 508)."""
    return bool(_PACKAGE_NAME_PATTERN.fullmatch(name))
