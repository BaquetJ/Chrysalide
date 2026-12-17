"""Tests de la table module → paquet et du format des noms PyPI."""

import pytest

from chrysalide.packages import MODULE_TO_PACKAGE, is_valid_package_name


def test_correspondances_connues():
    assert MODULE_TO_PACKAGE["sklearn"] == "scikit-learn"
    assert MODULE_TO_PACKAGE["PIL"] == "pillow"
    assert MODULE_TO_PACKAGE["bs4"] == "beautifulsoup4"


def test_les_modules_ambigus_sont_absents():
    for module in ("jwt", "Crypto", "magic", "serial", "cv2"):
        assert module not in MODULE_TO_PACKAGE


def test_toutes_les_valeurs_de_la_table_sont_des_noms_valides():
    for package in MODULE_TO_PACKAGE.values():
        assert is_valid_package_name(package)


@pytest.mark.parametrize(
    "name", ["pandas", "scikit-learn", "python-dateutil", "ruamel.yaml", "a", "Pillow"]
)
def test_noms_de_paquet_valides(name):
    assert is_valid_package_name(name)


@pytest.mark.parametrize(
    "name",
    [
        "",
        "-pandas",
        "pandas-",
        "pip install pandas",
        "pandas==2.0",
        "deux mots",
        "pandas\n",
        " pandas",
    ],
)
def test_noms_de_paquet_invalides(name):
    assert not is_valid_package_name(name)
