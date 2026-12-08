# Chrysalide

[![CI](https://github.com/BaquetJ/Chrysalide/actions/workflows/ci.yml/badge.svg)](https://github.com/BaquetJ/Chrysalide/actions/workflows/ci.yml)

Chrysalide aide à reprendre un notebook écrit par quelqu'un d'autre, en listant
ce qui manque pour l'exécuter, sans le lancer ni le modifier.

## Pourquoi ce projet

Un notebook qui tourne chez son auteur échoue souvent chez la personne qui le
reprend. Sur 863 878 notebooks publics ré-exécutés, environ un quart seulement
a tourné sans erreur ; près de 30 % des exécutions échouaient sur un import
introuvable et environ 13 % sur un fichier absent
([Pimentel et al., MSR 2019](https://leomurta.github.io/papers/pimentel2019a.pdf)).
Chrysalide s'adresse aux équipes qui n'ont pas de plateforme
d'industrialisation : il dit d'abord ce qui manque, puis proposera des
corrections minimales, chacune validée par l'utilisateur.

## Disponible aujourd'hui : la commande `inspect`

`inspect` lit un notebook Jupyter (format 4) et produit un bilan statique :
types de cellules, imports classés (bibliothèque standard, modules du projet,
imports à vérifier), fichiers lus et écrits détectés dans le code, chemins
dynamiques à confirmer, et une checklist de reprise. Le code du notebook n'est
jamais exécuté et le fichier n'est jamais modifié.

Exemple sur le notebook fourni dans [`examples/`](examples/rapport_ventes.ipynb) :

```powershell
python -m chrysalide inspect examples\rapport_ventes.ipynb
```

```text
Notebook : examples\rapport_ventes.ipynb
Dossier de référence : C:\dev\chrysalide\examples
Cellules : 4
  Code : 3 | Markdown : 1 | Brut : 0
Cellules de code avec des sorties enregistrées : 0
Modules importés : pandas, pathlib
Bilan des prérequis (déduit du code, à confirmer) :
  Bibliothèque standard : pathlib
  Modules du projet repérés : aucun détecté
  Autres imports à vérifier : pandas
Fichiers lus (entrées probables) :
  - 'data/ventes.csv' (cellule 2, absent à l'emplacement vérifié)
Fichiers écrits (sorties probables) :
  - 'resultats/synthese.csv' (cellule 4, absent à l'emplacement vérifié)
Chemins ou accès à confirmer :
  - dernier (cellule 3, chemin dynamique, non vérifié)
À vérifier avant de reprendre le notebook :
  - fournir ou corriger les fichiers lus absents : 'data/ventes.csv'
  - confirmer les chemins calculés par le code : dernier
  - vérifier que les imports suivants sont disponibles dans l'environnement : pandas
Le classement est déduit des appels repérés : vérifie-le selon l'usage réel du code.
La présence des chemins relatifs est vérifiée depuis ce dossier de référence ; le dossier d'exécution peut être différent.
Les imports sont déduits du code ; aucun paquet n'est installé ni généré automatiquement.
Le notebook a été lu sans exécuter ni modifier ses cellules.
```

Si le notebook est séparé de ses fichiers, indiquer le dossier depuis lequel
son code est habituellement exécuté :

```powershell
python -m chrysalide inspect mon-projet\notebooks\analyse.ipynb --project-dir mon-projet
```

Sans `--project-dir`, le dossier du notebook sert de référence. Le dossier
choisi doit exister ; Chrysalide ne le crée pas et ne change pas le dossier du
terminal.

## Feuille de route (non implémenté)

Ces étapes sont prévues mais n'existent pas encore dans le code :

1. **Dépendances** : Chrysalide proposera le paquet à installer pour chaque
   import à vérifier (table de correspondance connue d'abord, LLM pour les cas
   restants) ; chaque ligne sera validée par l'utilisateur avant d'écrire un
   `requirements.txt`.
2. **Chemins** : Chrysalide proposera, sous forme de diff, le remplacement des
   chemins propres à une machine par des chemins relatifs au dossier du projet.
3. **Vérification** : Chrysalide relancera l'inspection après chaque
   modification acceptée.

## Limites actuelles

- Les chemins construits dynamiquement (variables réaffectées, fonctions,
  `glob`…) ne sont pas vérifiés : ils sont listés comme « chemin dynamique,
  non vérifié ».
- Les cellules utilisant une syntaxe non Python (magics `%`, commandes `!`…)
  ne sont pas analysées ; elles sont seulement comptées et signalées.
- L'ordre d'exécution réel des cellules n'est pas vérifié : l'analyse suit
  l'ordre du fichier.
- La détection des accès fichiers repose sur une liste connue d'appels
  (`read_csv`, `to_csv`, `open`, `Path.read_text`, `joblib`/`pickle`/
  `torch.load`…) : un accès par une autre fonction passe inaperçu.
- Le nom d'un module importé ne donne pas toujours le nom du paquet à
  installer ; Chrysalide n'installe et ne génère aucune dépendance.
- La présence des fichiers est vérifiée depuis le dossier de référence
  affiché ; le dossier d'exécution réel peut être différent.
- Seuls les notebooks Jupyter au format 4 sont pris en charge.

## Installation

Python 3.10 ou supérieur est requis.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

## Lancer les tests

```powershell
python -m pytest
```

## Lancer la commande

```powershell
python -m chrysalide inspect chemin\vers\notebook.ipynb
```

## Licence

[MIT](LICENSE).
