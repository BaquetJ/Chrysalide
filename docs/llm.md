# Brancher un LLM sur `deps` avec PowerShell

## En avez-vous besoin ?

Non. Un LLM est un modèle qui reçoit du texte et propose une réponse. `deps` cherche le paquet à installer pour chaque module. Un module est du code Python qu'une instruction `import` permet de charger. Le paquet est ce qu'on installe pour utiliser ce module.
Sans LLM, `deps` consulte sa liste de correspondances connues, puis suppose que le paquet porte le même nom que le module. Le LLM aide quand les noms diffèrent et que la liste ne contient pas le module, par exemple `cv2` → `opencv-python`.

Une API est un point d'accès qui permet à `deps` d'interroger un service à distance.

| Choix | Matériel | Coût | Données envoyées |
| --- | --- | --- | --- |
| Sans LLM | Rien de plus pour `deps` | Pas de coût de LLM | Aucun nom envoyé |
| LLM local | De la place sur le disque et assez de mémoire | Pas de crédits d'API | Les noms restent sur le PC avec un modèle téléchargé |
| LLM via une API | Pas besoin de faire tourner le modèle sur le PC | Des crédits pour les appels | Les noms sont envoyés au service |

## Ce qui est envoyé

`deps` envoie une consigne et les noms des modules absents de sa liste, jamais le code. Avec une API, ces noms quittent votre machine. Même le nom d'un module propre à votre projet peut être sensible.

Ollama est un logiciel qui peut faire tourner un modèle sur votre PC. Après connexion à un compte, son adresse locale peut aussi donner accès à des modèles qui tournent à distance. Choisissez un modèle téléchargé sur votre PC pour que les noms restent chez vous.

## Option A : LLM local avec Ollama

1. Installez [Ollama](https://ollama.com/download). Il faut Windows 10 22H2 ou plus récent, sans besoin de droits administrateur. Pour une autre machine, consultez la [documentation Ollama](https://docs.ollama.com).
2. Téléchargez le modèle dans PowerShell, où vous pouvez saisir des commandes :

   ```powershell
   ollama pull qwen3.5:9b
   ```

   Comptez environ 7 Go à télécharger. Sur la machine de test, `ollama ps` a indiqué 6,3 Go de mémoire utilisée. Sur un PC plus modeste, utilisez `ollama pull qwen3.5:4b` (3,3 Go à télécharger, 3,1 Go de mémoire relevés). Le `4b` a proposé plus de paquets faux dans cet essai.
3. Lancez `ollama list` pour vérifier qu'Ollama répond et que le modèle téléchargé apparaît.
4. Depuis le dossier de Chrysalide, copiez [`.env.example`](../.env.example) avec `Copy-Item .env.example .env`. Si `.env` existe déjà, modifiez-le sans le recopier.
5. Ouvrez `.env`, le fichier de réglages lu dans le dossier d'où vous lancez la commande. Le projet exclut ce fichier du suivi par Git. Les réglages déjà définis dans PowerShell sont prioritaires. Les lignes qui commencent par `#` sont ignorées.

   | Ligne du fichier | À quoi elle sert |
   | --- | --- |
   | `CHRYSALIDE_LLM_URL=http://127.0.0.1:11434/v1` | Adresse à laquelle `deps` parle à Ollama. `127.0.0.1` désigne votre propre ordinateur. |
   | `CHRYSALIDE_LLM_MODEL=qwen3.5:9b` | Nom du modèle à utiliser. Mettez `qwen3.5:4b` si vous avez choisi le plus petit. |
   | `# CHRYSALIDE_LLM_API_KEY=` | La clé d'API est un mot de passe d'accès au service. Laissez cette ligne inactive pour Ollama en local. |
   | `CHRYSALIDE_LLM_TIMEOUT=120` | Nombre de secondes que `deps` attend au plus pour un appel. |
   | `# CHRYSALIDE_LLM_TEMPERATURE=aucune` | La température règle la variation des réponses. Laissez cette ligne inactive : `deps` envoie alors `0` par défaut. |
   | `CHRYSALIDE_LLM_REASONING_EFFORT=none` | Ce réglage demande au modèle de ne pas consacrer de temps à un raisonnement avant de répondre. |

Sur la machine de test, 32 imports ont pris 32 s avec `qwen3.5:4b` et `127.0.0.1`, contre 126 s avec `localhost`, un autre nom pour le même ordinateur.

## Option B : API Claude

1. Créez un compte sur [la plateforme Claude](https://platform.claude.com).
2. Ajoutez des crédits pour payer les appels à l'API. Ils sont séparés d'un abonnement à l'application Claude.
3. Créez une clé d'API sur la plateforme. Ne la mettez jamais dans le code, dans une capture d'écran ni sur GitHub. Si elle a fuité, supprimez-la sur la plateforme et créez-en une autre.
4. Dans le dossier de Chrysalide, mettez ces lignes dans `.env`. Remplacez `VOTRE_CLE` par votre clé. Si vous aviez choisi Ollama, retirez ses autres réglages de ce fichier.

   ```dotenv
   CHRYSALIDE_LLM_URL=https://api.anthropic.com/v1
   CHRYSALIDE_LLM_MODEL=claude-haiku-5-5
   CHRYSALIDE_LLM_API_KEY=VOTRE_CLE
   CHRYSALIDE_LLM_TEMPERATURE=aucune
   ```

`aucune` dit à `deps` de ne pas envoyer de température : les modèles Claude récents refusent `0`. L'[adresse compatible OpenAI de Claude](https://platform.claude.com/docs/en/cli-sdks-libraries/libraries/openai-sdk) accepte le même format de demande qu'OpenAI. Elle sert surtout à tester et comparer des modèles.

## Vérifier que ça marche

1. Depuis le dossier de Chrysalide, [une fois le projet installé](../README.md#essayer-en-2-minutes), lancez :

   ```powershell
   python -m chrysalide deps examples\imports_pieges.ipynb --output test_requirements.txt
   ```

2. Lisez la première ligne : si le LLM est configuré, elle indique le modèle et l'hôte. L'hôte est le nom ou l'adresse de la machine qui reçoit la demande.
3. Repérez `cv2`. « Proposé par : LLM, à vérifier » indique que le LLM a proposé un paquet, pas que ce paquet est le bon. « hypothèse (même nom que le module), à vérifier » indique que le LLM n'a pas été utilisé ou n'a pas donné de réponse valide. S'il dit qu'il ne connaît pas de paquet, `deps` n'en propose aucun.
4. Tapez `n` pour refuser une proposition. `deps` n'installe aucun paquet.

## En cas de problème

Dans les avertissements, `<module>`, `<n>` et `<détail>` sont remplacés par le nom du module, le nombre de secondes ou le texte fourni par Windows ou le serveur. Un code HTTP est un numéro qui indique le résultat d'une demande au serveur.

| Message | Cause probable | Solution |
| --- | --- | --- |
| `LLM : non configuré (table et hypothèses)` ou `Avertissement : <module> : LLM non configuré ; nom identique proposé par hypothèse.` | Adresse ou modèle manquant. | Vérifiez `CHRYSALIDE_LLM_URL` et `CHRYSALIDE_LLM_MODEL` dans le `.env` du dossier courant. |
| `Avertissement : LLM indisponible : Appel au serveur LLM impossible : <détail>` (connexion refusée) | Ollama est arrêté. | Ouvrez Ollama, puis vérifiez avec `ollama list`. |
| `Avertissement : LLM indisponible : Appel au serveur LLM impossible : <détail>` (modèle introuvable, par exemple `Not Found`) | Le modèle n'est pas téléchargé ou son nom diffère. | Vérifiez son nom avec `ollama list`. S'il manque, téléchargez-le avec `ollama pull`. |
| `Avertissement : LLM indisponible : Délai d'attente de <n> s dépassé.` | Le premier appel charge le modèle en mémoire. | Relancez la commande ou augmentez `CHRYSALIDE_LLM_TIMEOUT`. |
| `Avertissement : LLM indisponible : Réponse vide du LLM : modèle qui raisonne ? Essayer CHRYSALIDE_LLM_REASONING_EFFORT=none.` | Le modèle n'a pas renvoyé de texte. | Pour Ollama, essayez `CHRYSALIDE_LLM_REASONING_EFFORT=none`. |
| `Avertissement : LLM indisponible : Appel au serveur LLM impossible : HTTP 400. Essayer CHRYSALIDE_LLM_TEMPERATURE=aucune.` | Le serveur refuse un réglage ou la demande. | Pour Claude, mettez `CHRYSALIDE_LLM_TEMPERATURE=aucune`. Si c'est déjà le cas, vérifiez le nom du modèle et les crédits. |
| `Avertissement : LLM indisponible : Appel au serveur LLM impossible : Unauthorized` (HTTP 401, libellé fourni par le serveur) | La clé est absente ou refusée. | Vérifiez `CHRYSALIDE_LLM_API_KEY`. |

## Annexe : trois modèles sur les mêmes 32 imports

Chaque outil a reçu les mêmes 32 noms de modules. « Juste » veut dire : le bon paquet, ou aucun paquet pour un module inventé.

| Sur 32 modules | Juste | Faux paquet proposé | Ne sait pas, alors qu'un paquet existe |
| --- | --- | --- | --- |
| API : `claude-haiku-5-5` | 30 à 31 | 0 | 1 à 2 |
| Local : `qwen3.5:4b` | 29 | 3 | 0 |
| Local : `qwen3.5:9b` | 28 | 1 | 3 |
| Sans LLM : même nom que le module | 7 | 25 | 0 |

**À retenir :** un LLM aide beaucoup sur ces cas. Un faux paquet est plus gênant qu'une absence de réponse, car on risque de l'installer : vérifiez toujours une proposition avant de l'accepter.

Haiku a été lancé 3 fois (30, 31 et 30 justes), car ses réponses peuvent varier ; les modèles locaux 2 fois, avec des réponses identiques.
La ligne « Sans LLM » ne compte pas la table de correspondances de `deps`.

Seuls figurent les modules où un modèle s'est trompé ou n'a pas donné le paquet attendu. « — » signifie qu'aucun paquet n'a été proposé.

| Module | `claude-haiku-5-5` | `qwen3.5:4b` | `qwen3.5:9b` |
| --- | --- | --- | --- |
| `fitz` | `PyMuPDF` | `Pillow` (faux) | `PyMuPDF` |
| `Crypto` | `pycryptodome` | `pycryptodome` | — |
| `magic` | — sauf au 2e passage : `python-magic` | `pyproj` (faux) | — |
| `zmq` | `pyzmq` | `zmq` (faux) | `pyzmq` |
| `umap` | `umap-learn` | `umap-learn` | `python-umap` (faux) |
| `faiss` | — | `faiss-cpu` | `faiss-cpu` |
| `imblearn` | `imbalanced-learn` | `imbalanced-learn` | — |

Résultats détaillés : [Haiku](../evaluation/resultats_2026-12-19_claude-haiku-5-5.md), [4b](../evaluation/resultats_2026-12-19_qwen3.5-4b.md), [9b](../evaluation/resultats_2026-12-18.md).

Ces 32 cas choisis à la main ne donnent pas un taux général. Les écarts globaux ne permettent pas de classer les modèles.
