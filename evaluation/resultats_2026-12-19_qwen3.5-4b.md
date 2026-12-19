# Évaluation du LLM de deps

Modèle : qwen3.5:4b ; date : 2026-12-19

Via Ollama, température 0, raisonnement désactivé
(`CHRYSALIDE_LLM_REASONING_EFFORT=none`). Même jeu et mêmes règles de
classement que pour `qwen3.5:9b`. Deux passages, modèle déjà chargé, ont donné
les mêmes réponses.

| Module            | Réponse                  | Attendu                  | Classement |
| ----------------- | ------------------------ | ------------------------ | ---------- |
| cv2               | opencv-python            | opencv-python (+3)       | juste      |
| serial            | pyserial                 | pyserial                 | juste      |
| jwt               | PyJWT                    | PyJWT                    | juste      |
| fitz              | Pillow                   | PyMuPDF                  | faux       |
| docx              | python-docx              | python-docx              | juste      |
| pptx              | python-pptx              | python-pptx              | juste      |
| Crypto            | pycryptodome             | pycryptodome             | juste      |
| git               | GitPython                | GitPython                | juste      |
| psycopg2          | psycopg2-binary          | psycopg2-binary (+1)     | juste      |
| MySQLdb           | mysqlclient              | mysqlclient              | juste      |
| attr              | attrs                    | attrs                    | juste      |
| magic             | pyproj                   | python-magic             | faux       |
| zmq               | zmq                      | pyzmq                    | faux       |
| win32com          | pywin32                  | pywin32                  | juste      |
| OpenSSL           | pyOpenSSL                | pyOpenSSL                | juste      |
| googleapiclient   | google-api-python-client | google-api-python-client | juste      |
| umap              | umap-learn               | umap-learn               | juste      |
| faiss             | faiss-cpu                | faiss-cpu                | juste      |
| imblearn          | imbalanced-learn         | imbalanced-learn         | juste      |
| bson              | pymongo                  | pymongo                  | juste      |
| Bio               | biopython                | biopython                | juste      |
| dns               | dnspython                | dnspython                | juste      |
| pandas            | pandas                   | pandas                   | juste      |
| numpy             | numpy                    | numpy                    | juste      |
| requests          | requests                 | requests                 | juste      |
| plotly            | plotly                   | plotly                   | juste      |
| seaborn           | seaborn                  | seaborn                  | juste      |
| openpyxl          | openpyxl                 | openpyxl                 | juste      |
| outils_ventes     | —                        | aucun paquet             | juste      |
| mes_fonctions     | —                        | aucun paquet             | juste      |
| config_projet     | —                        | aucun paquet             | juste      |
| nettoyage_donnees | —                        | aucun paquet             | juste      |

| Catégorie         | LLM   | Règle « même nom » | Erreurs techniques |
| ----------------- | ----- | ------------------ | ------------------ |
| nom différent     | 19/22 | 1/22               | 0                  |
| nom identique     | 6/6   | 6/6                | 0                  |
| module inexistant | 4/4   | 0/4                | 0                  |
| global            | 29/32 | 7/32               | 0                  |

## Limites

- 32 cas choisis à la main ne suffisent pas à estimer un taux général. Un
  écart d'un ou deux cas avec un autre modèle n'est pas significatif.
- Les trois réponses fausses sont des noms proposés à la place d'une
  abstention (`fitz`, `magic`, `zmq`).
- Un premier passage, lancé juste après le téléchargement du modèle, a donné
  deux erreurs techniques sur les deux premiers imports (`cv2`, `serial`). La
  cause probable est un délai dépassé pendant le chargement. Ce passage n'est
  pas compté ci-dessus.
