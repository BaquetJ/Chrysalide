# Détail des commandes

## inspect

`inspect` lit un notebook Jupyter (format 4) et produit un bilan statique :
types de cellules, imports classés (bibliothèque standard, modules du projet,
imports à vérifier), fichiers lus et écrits détectés dans le code, chemins
dynamiques à confirmer, et une checklist de reprise. Le code du notebook n'est
jamais exécuté et le fichier n'est jamais modifié.

Les adresses distantes, comme `https://` et `s3://`, ne sont pas vérifiées :
la checklist invite à confirmer leur accès plutôt qu'à fournir un fichier.
Si un fichier lu est absent mais qu'une cellule précédente l'écrit,
`inspect` indique la première cellule qui le produit au lieu de le réclamer.

Exemple sur le notebook fourni dans [`examples/`](../examples/rapport_ventes.ipynb) :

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

## ui

`python -m chrysalide ui` affiche l'adresse dans le terminal et ouvre une page
locale. Saisissez le chemin du notebook, puis cliquez sur
« Analyser » ou appuyez sur Entrée. Ctrl+C dans le terminal arrête le serveur.

```powershell
python -m chrysalide ui mon-projet\notebooks\analyse.ipynb --project-dir mon-projet
```

Si un notebook est fourni, la page l'analyse dès l'ouverture. Sans dossier de
projet, elle utilise celui du notebook. Le notebook n'est ni exécuté ni modifié.

« Analyser » met à jour les onglets « Bilan », « Dépendances » et « Fichiers à retrouver ».

Sous le titre du « Bilan », « N points à régler » précède le résumé des fichiers
introuvables et des imports à vérifier. S'il n'y a aucun point, le bilan
indique « Rien à régler : tout ce que Chrysalide sait vérifier est en ordre. »
Sinon, il invite à commencer par le premier point de la liste et à cliquer
dessus pour savoir quoi faire.

Les sections sont « Fichiers que le notebook lit », « Fichiers que le notebook
écrit », « À vérifier dans le code » et « Imports à vérifier ».
Les points à régler sont les fichiers introuvables, les chemins non
vérifiés, les accès à confirmer, les emplacements impossibles à vérifier, les
adresses distantes, les fichiers à écrire qui existent déjà et les imports à
vérifier. Une consigne courte est visible sous le nom de chaque point, sans
cliquer. Les autres lignes indiquent « Rien à faire ».

Cliquez sur un point ou appuyez sur Entrée quand il a le focus : la fiche
« Détail », sous l'aide, indique « Pourquoi » et « Que faire ». En bas de la
fiche, « C'est réglé » et « Pas un problème » font passer la ligne en vert
avec la marque « Réglé » ou « Pas un problème ». Cliquez de nouveau sur le
bouton actif pour retirer la marque. Sous la dernière section, le compteur
« Réglés : X sur N » et sa barre de progression tiennent compte des deux
marques. « Vos marques restent tant que la page est ouverte. » Elles sont gardées en
mémoire, jamais envoyées au serveur, et une nouvelle analyse les efface.

Dans « Dépendances », « Paquets à installer » présente une carte pour chaque
module qui ne vient ni de Python ni du projet. La carte indique le paquet et
sa provenance : correspondance connue, hypothèse (même nom que le module),
proposition du LLM à vérifier ou aucun paquet proposé. Rien n'est choisi par
défaut. Utilisez « Ajouter », « Indiquer un autre paquet » pour saisir le
« Nom du paquet », ou « Ne pas ajouter ».

L'analyse utilise la table connue et des hypothèses, sans appeler le LLM.
Si un LLM est [configuré](llm.md), son modèle et son hôte s'affichent. Pour
les hypothèses, « Demander au LLM pour N modules » lance la recherche
uniquement sur clic. La page liste les noms envoyés : jamais le code du
notebook. Les choix déjà faits pour les correspondances connues restent
sélectionnés. S'il y a des avertissements, une phrase sous les cartes signale
que le LLM n'a pas répondu pour tous les modules. Les messages bruts sont
accessibles dans « Détails de la réponse du LLM », replié par défaut.

Le pied indique combien de paquets seront écrits. « Créer requirements.txt »
écrit les noms choisis, sans doublons, dans le dossier du projet. Si le
fichier existe déjà, son remplacement demande confirmation. Rien n'est
installé : après l'écriture, la page indique `pip install -r requirements.txt`.

Dans « Fichiers à retrouver », chaque carte compare l'emplacement
« Chez l'auteur » et « Chez vous ».
Utilisez l'emplacement trouvé s'il désigne le bon fichier, indiquez un autre
emplacement dans votre projet ou choisissez « Laisser tel quel ». Si le fichier
est introuvable, demandez-le à l'auteur et ajoutez-le à votre projet avant
d'indiquer où il se trouve. Chrysalide vérifie l'emplacement saisi sans ouvrir
le fichier. « Voir la ligne de code concernée » affiche l'aperçu avant et après.

Le pied de l'onglet indique combien de fichiers seront corrigés.
« Créer la copie corrigée » utilise les emplacements choisis dans
`<nom>.chrysalide.ipynb`, à côté de l'original, qui n'est jamais modifié.
Si la copie existe déjà, son écrasement demande confirmation. Le compte rendu
compare les fichiers introuvables avant et après. La commande `paths` ne permet
pas d'indiquer un autre emplacement.

HTTP suffit ici : le serveur écoute uniquement sur `127.0.0.1` et les échanges
ne quittent pas l'ordinateur. L'adresse contient un jeton aléatoire et les
chemins préremplis après le `#`, une partie que le navigateur n'envoie pas
au serveur. La page transmet le jeton dans un en-tête pour autoriser les requêtes.
Ne partagez pas l'adresse complète.

## deps

`deps` reprend l'analyse d'`inspect` et propose un paquet PyPI pour chaque
import à vérifier, puis écrit un `requirements.txt` avec les seules lignes
validées. Rien n'est installé.

Exemple réel avec Ollama en local et le modèle `qwen3.5:9b` (la formulation du LLM peut varier) :

```powershell
python -m chrysalide deps examples\imports_pieges.ipynb --output test_requirements.txt
```

```text
LLM : qwen3.5:9b sur localhost

Module importé : cv2
Paquet à installer : opencv-python
Proposé par : LLM, à vérifier
Raison : Le module cv2 correspond aux bindings Python de la bibliothèque OpenCV, distribuée sous le nom opencv-python sur PyPI.
Accepter ? [o = oui, n = non, m = modifier] o

Module importé : serial
Paquet à installer : pyserial
Proposé par : LLM, à vérifier
Raison : Le module serial est fourni par la bibliothèque pyserial, dont le nom du paquet sur PyPI est pyserial.
Accepter ? [o = oui, n = non, m = modifier] o

Module importé : sklearn
Paquet à installer : scikit-learn
Proposé par : table de correspondances
Raison : Correspondance connue.
Accepter ? [o = oui, n = non, m = modifier] o
test_requirements.txt écrit (3 paquets). Rien n'a été installé : pip install -r test_requirements.txt
```

Les propositions viennent, dans cet ordre :

1. **Table de correspondances** : les cas connus où le nom du module diffère
   de celui du paquet (`bs4` → `beautifulsoup4`, `dateutil` →
   `python-dateutil`, `dotenv` → `python-dotenv`, `PIL` → `pillow`,
   `skimage` → `scikit-image`, `sklearn` → `scikit-learn`, `yaml` →
   `pyyaml`). Les sous-modules sont ramenés à leur module racine
   (`sklearn.ensemble` → `sklearn`).
2. **LLM optionnel** : pour les modules absents de la table seulement, un
   appel à une API compatible OpenAI (`/chat/completions`), qu'il s'agisse
   d'un modèle local comme Ollama ou d'un service distant. Le LLM ne reçoit
   que les noms des modules, jamais le code du notebook. Sa réponse doit être
   du JSON ; une proposition est rejetée et signalée si le module n'a pas été
   demandé ou si le nom de paquet n'est pas conforme au format PyPI. Une seule
   relance au plus.
3. **Nom identique, par hypothèse** : sans LLM configuré, ou si le LLM échoue
   ou ne donne pas de réponse valide, le paquet proposé porte le nom du module,
   avec un avertissement qui en donne la raison. Si le LLM répond
   explicitement qu'il ne connaît pas de paquet, aucun nom n'est proposé : le
   nom du module peut désigner un tout autre paquet sur PyPI (`Crypto`).

Pour une première configuration, suivez le [guide LLM sous Windows](llm.md).

Configuration du LLM : la méthode conseillée est de copier
[`.env.example`](../.env.example) en `.env` dans le dossier d'où la commande est
lancée, puis de l'adapter (`Copy-Item .env.example .env`). `.env` est ignoré
par git ; seul celui du dossier courant est lu, jamais celui du dossier du
notebook, et seules ses clés `CHRYSALIDE_LLM_*` sont prises en compte. Les
mêmes variables peuvent aussi être définies dans le terminal, où elles sont
prioritaires sur le fichier (voir [`llm.py`](../src/chrysalide/llm.py)). Si
`CHRYSALIDE_LLM_URL` ou `CHRYSALIDE_LLM_MODEL` manque, la commande fonctionne
sans LLM, avec la table et l'hypothèse du nom identique :

| Variable | Rôle |
| --- | --- |
| `CHRYSALIDE_LLM_URL` | URL de base de l'API, terminée par `/v1` (ex. `http://127.0.0.1:11434/v1` pour Ollama) ; `http` ou `https` uniquement. |
| `CHRYSALIDE_LLM_MODEL` | Nom du modèle. |
| `CHRYSALIDE_LLM_API_KEY` | Facultative. Jamais affichée ; refusée en `http` vers un hôte distant. |
| `CHRYSALIDE_LLM_TIMEOUT` | Facultatif. Délai d'attente en secondes (30 par défaut). |
| `CHRYSALIDE_LLM_TEMPERATURE` | Facultative. Nombre de 0 à 2 (0 si absente ou vide) ; `aucune` omet le champ `temperature` de la requête. |
| `CHRYSALIDE_LLM_REASONING_EFFORT` | Facultatif. Envoyé tel quel au serveur (ex. `none` pour un modèle qui raisonne et renvoie une réponse vide). |

Le module est le nom écrit après `import`, le paquet est le nom à donner à
`pip install`, et les deux peuvent différer (`cv2` → `opencv-python`).

Chaque proposition commence par une ligne vide, suivie de quatre lignes :

```text
Module importé : <module>
Paquet à installer : <paquet>
Proposé par : <origine>
Raison : <justification>
```

L'origine est « table de correspondances », « LLM, à vérifier » ou
« hypothèse (même nom que le module), à vérifier ». Chrysalide demande ensuite
`Accepter ? [o = oui, n = non, m = modifier]` :

- `o` accepte le paquet proposé ;
- `n` (ou entrée vide) le refuse ;
- `m` permet de saisir un autre nom, redemandé tant qu'il n'est pas conforme
  au format PyPI ; une entrée vide vaut refus.

Quand le LLM n'a pas proposé de paquet, Chrysalide affiche « Le LLM n'a pas
trouvé de paquet : le module est peut-être un fichier local. » et demande
`Nom du paquet (Entrée pour ignorer) :`, avec la même validation que `m`.

Le fichier n'est écrit qu'à la fin, un paquet par ligne, sans doublon et sans
version épinglée : la version ne se déduit pas du code. `--output` choisit le
fichier (`requirements.txt` par défaut). `deps` refuse un `--output` qui
désigne le notebook d'origine. Pour tout autre fichier existant, Chrysalide demande
`Écraser … ? [o/N]` et ne l'écrase qu'en réponse à `o`. Si aucun paquet n'est
accepté, si l'entrée n'est pas interactive, en fin de saisie ou sur Ctrl+C,
aucun fichier n'est écrit. L'option `--project-dir` fonctionne comme pour
`inspect`.

Sur un jeu de 32 imports choisis à la main, `qwen3.5:9b` a obtenu 18/22 pour
les noms différents, 6/6 pour les noms identiques et 4/4 pour les modules
inexistants, contre 1/22, 6/6 et 0/4 pour la règle « le paquet porte le nom du
module » ([résultats détaillés](../evaluation/resultats_2026-12-18.md)).
L'[annexe du guide](llm.md#annexe--trois-modèles-sur-les-mêmes-32-imports)
compare trois modèles sur ces mêmes imports.

## paths

`paths` repère dans les cellules de code les chaînes qui contiennent un chemin
propre à une machine et propose, sous forme de diff, de les remplacer par un
chemin relatif au dossier du projet. Sont détectés les chemins Windows absolus
avec une lettre de lecteur (`C:\...`, `C:/...`) et les chemins commençant par
`/home/`, `/Users/` ou `/content/drive/`. Les URL, les partages réseau et les
autres chemins commençant par `/` sont ignorés.

Exemple réel :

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

Un chemin sous le dossier du projet est relativisé même si sa cible n'existe
pas. Sinon, `paths` propose la plus longue fin du chemin qui existe depuis la
racine du projet, sans recherche récursive, et la signale comme « à vérifier ».
Un chemin contenant `..` n'est pas déduit. Sans correspondance, le chemin est
listé sans question, pour être remplacé à la main. Le séparateur final et le
type de guillemets sont conservés ; pour un chemin déduit, un séparateur final
exige un dossier existant. Pour chaque proposition, `o` accepte le
remplacement, `n` (ou entrée vide) le refuse.

Les remplacements acceptés sont écrits dans une copie,
`<nom>.chrysalide.ipynb` à côté de l'original par défaut, ou dans le fichier
choisi avec `--output`. L'original n'est jamais modifié : un `--output` qui le
désigne est refusé. Seules les cellules modifiées changent ; les sorties et les
métadonnées sont conservées. Comme pour `deps`, un fichier existant n'est
écrasé qu'en réponse à `o`, et rien n'est écrit si aucun remplacement n'est
accepté, si l'entrée n'est pas interactive, en fin de saisie ou sur Ctrl+C.
`--project-dir` fixe le dossier du projet, comme pour `inspect`.

Après l'écriture, `paths` inspecte la copie sans l'exécuter, depuis le même
dossier de référence, même si `--output` place la copie ailleurs. Un seul
bilan compare le nombre de fichiers lus absents avant et après. Il liste les
lectures encore absentes avec leur expression et leur numéro de cellule,
puis indique le nombre de chemins dynamiques non vérifiés s'il est non nul.
Sans copie écrite, aucun bilan n'est affiché.

## Limites actuelles

- Les concaténations avec `+` et les f-strings sans conversion ni format
  sont vérifiées si toutes leurs parties sont résolues statiquement.
  Si une partie est inconnue (appel non reconnu, variable douteuse, entier…),
  ou si la f-string utilise une conversion ou un format, le chemin est
  listé comme « chemin dynamique, non vérifié ».
- Un chemin qui dépend d'un nom affecté autrement que par une affectation
  directe au premier niveau d'une cellule, supprimé ou utilisé comme
  paramètre est considéré comme dynamique, même avant cette modification.
- Les lignes IPython (`%`, `!`, `?`) et les magiques de cellule `%%time`,
  `%%timeit`, `%%capture` sont ignorées, et leur contenu n'est pas analysé
  (par exemple `%time df = pd.read_csv(...)`) ; `inspect` les compte. Une
  cellule commençant par une autre magique de cellule (`%%bash`, `%%sql`,
  `%%writefile`…) n'est pas analysée ; elle est seulement comptée et
  signalée.
- L'ordre d'exécution réel des cellules n'est pas vérifié : l'analyse suit
  l'ordre du fichier.
- La détection des accès fichiers repose sur une liste connue d'appels
  (`read_csv`, `to_csv`, `open`, `Path.read_text`, `joblib`/`pickle`/
  `torch.load`…) : un accès par une autre fonction passe inaperçu.
  La fonction `open` d'un module importé est reconnue, mais pas les autres
  fonctions spécialisées comme `h5py.File` ou `scipy.io.loadmat`.
- Le nom d'un module importé ne donne pas toujours le nom du paquet à
  installer : hors table, la proposition de `deps` vient d'un LLM ou d'une
  simple hypothèse, et doit être validée. Les versions ne sont pas déduites et
  rien n'est installé.
- `paths` ignore les f-strings et les cellules non analysées. Les chemins
  relatifs proposés supposent une exécution depuis le dossier du projet.
- La présence des fichiers est vérifiée depuis le dossier de référence
  affiché ; le dossier d'exécution réel peut être différent.
- Seuls les notebooks Jupyter au format 4 sont pris en charge.
