# Chrysalide

[![CI](https://github.com/BaquetJ/Chrysalide/actions/workflows/ci.yml/badge.svg)](https://github.com/BaquetJ/Chrysalide/actions/workflows/ci.yml)

Chrysalide aide à reprendre un notebook Jupyter écrit par quelqu'un d'autre : il liste ce qui manque pour l'exécuter et propose des corrections minimales, sans jamais lancer le notebook ni modifier l'original.

Il s'adresse aux équipes qui n'ont pas de plateforme d'industrialisation.

## Exemple

Alice m'envoie son notebook. Ses chemins n'existent que sur sa machine :

```powershell
python -m chrysalide paths C:\dev\demo_reprise\analyse.ipynb
```

```text

Cellule 1
- DOSSIER = "C:/Users/alice/ventes/data/"
+ DOSSIER = "data/"
Déduit de la fin du chemin, trouvée dans le projet : à vérifier.
Accepter ? [o = oui, n = non] o

Cellule 1 : D:/partage/clients.csv : hors du dossier du projet, à remplacer à la main.
C:\dev\demo_reprise\analyse.chrysalide.ipynb écrit (1 remplacement). L'original n'a pas été modifié.
Les chemins relatifs supposent une exécution depuis C:\dev\demo_reprise.
Vérification de la copie (analyse statique, sans l'exécuter) :
  Fichiers lus absents : 2 avant, 1 après
  - 'D:/partage/clients.csv' (cellule 1)
```

## Le problème

Un notebook qui tourne chez son auteur échoue souvent chez la personne qui le reprend. Sur 863 878 notebooks publics ré-exécutés, environ un quart seulement a tourné sans erreur ; près de 30 % des exécutions échouaient sur un import introuvable et environ 13 % sur un fichier absent ([Pimentel et al., MSR 2019](https://leomurta.github.io/papers/pimentel2019a.pdf)).

## Essayer en 2 minutes

Python 3.10 ou plus récent est requis.

```powershell
git clone https://github.com/BaquetJ/Chrysalide.git
cd Chrysalide
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m chrysalide inspect examples\rapport_ventes.ipynb
```

## Les commandes

| Commande | Ce qu'elle fait | Ce qu'elle écrit |
| --- | --- | --- |
| `inspect` | Liste les imports, les fichiers lus et écrits, et ce qu'il faut vérifier | Rien |
| `deps` | Propose le paquet à installer pour les imports externes au projet | Un `requirements.txt` |
| `paths` | Remplace les chemins propres à une machine par des chemins relatifs, puis vérifie le résultat | Une copie du notebook |
| `ui` | Affiche le bilan d'inspection dans un navigateur local | Rien |

`deps` et `paths` demandent un accord pour chaque proposition. `python -m chrysalide ui` ouvre le bilan dans le navigateur, sans rien envoyer sur Internet. Options, exemples et cas particuliers : [détail des commandes](docs/commandes.md).

## Ce que j'ai mesuré

**Sur 8 notebooks publics.** Je les ai choisis par une règle fixée d'avance, et les réponses attendues ont été figées avant de lancer l'outil. Chrysalide a trouvé 37 imports à installer sur 37, 11 fichiers lus sur 21 et 9 fichiers écrits sur 12. La première cause d'erreur était un bug que mes tests ne voyaient pas, corrigé depuis. [Méthode et résultats](evaluation/notebooks_publics.md).

**Sur 32 noms de modules, avec trois modèles.** Le nom d'un import n'est pas toujours celui du paquet : `cv2` s'installe avec `opencv-python`.

| Sur 32 modules | Juste | Faux paquet proposé |
| --- | --- | --- |
| API : `claude-haiku-5-5` (3 passages) | 30 à 31 | 0 |
| Local : `qwen3.5:4b` | 29 | 3 |
| Local : `qwen3.5:9b` | 28 | 1 |
| Sans LLM : même nom que le module | 7 | 25 |

[Détail et limites](docs/llm.md#annexe--trois-modèles-sur-les-mêmes-32-imports). Ces petits échantillons ne donnent pas un taux général et ne permettent pas de classer les modèles.

## Mes choix de conception

- **Analyser sans exécuter.** Lancer un notebook inconnu peut effacer ou envoyer des données. Chrysalide lit la structure du code.
- **Ne rien affirmer sans preuve.** Si une partie d'un chemin est inconnue, il est signalé « non vérifié », pas « absent ».
- **Laisser décider la personne.** Chaque proposition est acceptée ou refusée, et l'original n'est jamais modifié.
- **Garder le LLM facultatif et contrôlé.** Il ne reçoit que des noms de modules, jamais le code. Le format de ses réponses est contrôlé et, s'il dit ne pas savoir, aucun paquet n'est proposé. Il peut se tromper : c'est la personne qui valide. Il peut être local ou distant : [guide LLM](docs/llm.md).
- **Aucune dépendance à l'exécution.** Seule la bibliothèque standard de Python est utilisée.

## Limites

- Seuls les accès aux fichiers par des fonctions connues sont repérés ; les fonctions spécialisées, comme `h5py.File`, ne le sont pas.
- L'ordre réel d'exécution des cellules n'est pas vérifié.
- Les versions des paquets ne sont pas déduites, et rien n'est installé.

[Liste complète des limites](docs/commandes.md#limites-actuelles).

## Développement

```powershell
python -m pip install -e ".[dev]"
python -m ruff check .
python -m pytest
```

## Licence

[MIT](LICENSE)
