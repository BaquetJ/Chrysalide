# Essai sur 8 notebooks publics

Date : 2026-12-19 ; Chrysalide au commit fa0ec78, sans LLM. Aucun notebook n'a
été exécuté, et aucun n'est copié dans ce dépôt.

## Résultats

| Élément | Trouvé | Trouvé, mal classé | Raté | Fausse alerte |
| --- | --- | --- | --- | --- |
| Imports à installer | 37/37 | 0 | 0 | 0 |
| Fichiers lus | 11/21 | 2 | 8 | 3 |
| Fichiers écrits | 9/12 | 0 | 3 | 1 |
| Chemins propres à une machine | 4/6 | 0 | 2 | 0 |

Aucun plantage. « Mal classé » : le fichier est listé comme « accès » au lieu
de « lecture ». Un chemin listé comme dynamique compte comme trouvé.

`paths` a proposé deux chemins relatifs, tous deux vers un fichier du même nom
présent dans le dépôt.

## Ce qui est raté, et pourquoi

| Cause | Fichiers ratés | Fausses alertes |
| --- | --- | --- |
| `module.open(chemin)` (`fits.open`, `uproot.open`, `gzip.open`) : l'outil prend le nom du module pour le chemin | 6 | 4 |
| Fonctions inconnues : `h5py.File` (lecture et écriture), `writeto`, `loadmat`, `load_dotenv` | 5 | 0 |
| `open(chemin)` sans mode : classé « accès » | 2 mal classés | 0 |

Les deux chemins de machine ratés sont `/disk-a/...` et `/content/drive` sans
séparateur final : leurs débuts ne font pas partie de ceux que `paths` repère.

## Détail par notebook

| Groupe | Notebook | Imports | Lus | Écrits | Chemins de machine | Fausses alertes |
| --- | --- | --- | --- | --- | --- | --- |
| A | [sdss/lvmdap](https://github.com/sdss/lvmdap/blob/4903be2c6a71ac61e75182f6e102e77b36789627/notebooks/flux_elines/LVM_plot.ipynb) | 4/4 | 0/4 (1 mal classée) | 0/1 | 0/1 | 1 |
| A | [wdecoster/pathSTR](https://github.com/wdecoster/pathSTR/blob/7e2bf11aa0daca72a7895943e05bf465ee2bc7d0/notebooks/hg38-vs-t2t.ipynb) | 3/3 | 1/1 | 1/1 | 1/1 | 0 |
| A | [aasifkhancse/Customer-Churn-Prediction](https://github.com/aasifkhancse/Customer-Churn-Prediction/blob/a0fb834a8cd1e95f7b7b95341051e093744d4df8/Customer_Churn.ipynb) | 8/8 | 2/2 | 1/1 | 2/3 | 0 |
| A | [nctrl-lab/nctrl-ephys](https://github.com/nctrl-lab/nctrl-ephys/blob/948eab1cb50ed0e6c2923fcc3b05df98bdb6e694/notebooks/example.ipynb) | 3/3 | 0/1 | — | 1/1 | 0 |
| B | [0xArchiveIO/examples](https://github.com/0xArchiveIO/examples/blob/3e0d2d3d6af56c6de9ab29c5bd4bd76abef85b24/funding-rate-scanner/funding_rate_scanner.ipynb) | 7/7 | 0/1 | — | — | 0 |
| B | [Newtrinos-org/Newtrinos.jl](https://github.com/Newtrinos-org/Newtrinos.jl/blob/1ac741f45d5197053db8479660869646cef02025/src/experiments/minos/minos_sterile_16e20_POT/convert_minos.ipynb) | 3/3 | 0/2 | 0/1 | — | 1 |
| B | [bailey-lab/MIPTools](https://github.com/bailey-lab/MIPTools/blob/ddddd344dc8339bd8d10aa3b0991b2b2a0978010/base_resources/jupyter_notebooks/analysis-template-with-qual.ipynb) | 6/6 | 6/8 (1 mal classée) | 7/8 | — | 2 |
| B | [Ganatra-Ruchir/delhi-aqi-analysis-2021-2024](https://github.com/Ganatra-Ruchir/delhi-aqi-analysis-2021-2024/blob/f18b173ad2b1e7c808249aeff82a8be72aa9ff11/1.%20Exploratory%20Data%20Analysis%20%28EDA%29%20project/analysis/01_Interactive_EDA.ipynb) | 3/3 | 2/2 | — | — | 0 |

Dans MIPTools, 7 cellules sur 41 ne sont pas analysées : ce sont des valeurs
laissées vides (`x = `), donc du code Python invalide.

## Méthode

- **Recherche** GitHub du 2026-12-19, triée par mise à jour récente :
  `data analysis language:"Jupyter Notebook" license:mit stars:5..30`.
- **Conditions** : format 4, Python, au moins 5 cellules de code, au moins une
  lecture ou une écriture de fichier, pas de tutoriel ni d'exercice d'après le
  nom. Tous les dépôts sont sous licence MIT.
- **Choix** : dépôts pris dans l'ordre, un seul notebook par auteur, le premier
  par ordre alphabétique. Groupe A : contient un chemin propre à une machine ;
  groupe B : n'en contient pas. 15 dépôts ont été parcourus pour obtenir 4
  notebooks par groupe.
- **Réponses attendues** : écrites à la lecture du code, puis figées avant de
  lancer l'outil. Aucun notebook n'a été remplacé ensuite.

## Limites

- 8 notebooks ne donnent pas un taux général.
- L'échantillon penche vers la recherche scientifique, pas vers l'entreprise.
- Les réponses attendues ont été écrites par un assistant IA, qui a aussi
  relu le code de l'outil. Elles n'ont pas été contrôlées par une autre
  personne.
- Hors score : 13 fichiers passés à des fonctions propres à un projet, comme
  `read_analog(fn)`. L'outil n'en signale aucun.
- Hors score aussi : les chemins `/opt/...` de MIPTools, fixés par le conteneur
  du projet, et les dossiers parcourus.
- Dans lvmdap, le chemin qui a placé le notebook dans le groupe A est dans un
  commentaire. Le code actif contient un autre chemin de machine.
