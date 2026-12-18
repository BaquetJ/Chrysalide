# Évaluation du LLM de deps

Modèle : qwen3.5:9b ; date : 2026-12-18

Via Ollama, température 0, raisonnement désactivé
(`CHRYSALIDE_LLM_REASONING_EFFORT=none`). Le jeu et les règles de classement
ont été fixés au commit d4536ca avant le premier passage. Deux passages ont
donné les mêmes réponses.

| Module            | Réponse                  | Attendu                  | Classement   |
| ----------------- | ------------------------ | ------------------------ | ------------ |
| cv2               | opencv-python            | opencv-python (+3)       | juste        |
| serial            | pyserial                 | pyserial                 | juste        |
| jwt               | PyJWT                    | PyJWT                    | juste        |
| fitz              | PyMuPDF                  | PyMuPDF                  | juste        |
| docx              | python-docx              | python-docx              | juste        |
| pptx              | python-pptx              | python-pptx              | juste        |
| Crypto            | —                        | pycryptodome             | sans réponse |
| git               | GitPython                | GitPython                | juste        |
| psycopg2          | psycopg2-binary          | psycopg2-binary (+1)     | juste        |
| MySQLdb           | mysqlclient              | mysqlclient              | juste        |
| attr              | attrs                    | attrs                    | juste        |
| magic             | —                        | python-magic             | sans réponse |
| zmq               | pyzmq                    | pyzmq                    | juste        |
| win32com          | pywin32                  | pywin32                  | juste        |
| OpenSSL           | pyOpenSSL                | pyOpenSSL                | juste        |
| googleapiclient   | google-api-python-client | google-api-python-client | juste        |
| umap              | python-umap              | umap-learn               | faux         |
| faiss             | faiss-cpu                | faiss-cpu                | juste        |
| imblearn          | —                        | imbalanced-learn         | sans réponse |
| bson              | pymongo                  | pymongo                  | juste        |
| Bio               | Biopython                | biopython                | juste        |
| dns               | dnspython                | dnspython                | juste        |
| pandas            | pandas                   | pandas                   | juste        |
| numpy             | numpy                    | numpy                    | juste        |
| requests          | requests                 | requests                 | juste        |
| plotly            | plotly                   | plotly                   | juste        |
| seaborn           | seaborn                  | seaborn                  | juste        |
| openpyxl          | openpyxl                 | openpyxl                 | juste        |
| outils_ventes     | —                        | aucun paquet             | juste        |
| mes_fonctions     | —                        | aucun paquet             | juste        |
| config_projet     | —                        | aucun paquet             | juste        |
| nettoyage_donnees | —                        | aucun paquet             | juste        |

| Catégorie         | LLM   | Règle « même nom » | Erreurs techniques |
| ----------------- | ----- | ------------------ | ------------------ |
| nom différent     | 18/22 | 1/22               | 0                  |
| nom identique     | 6/6   | 6/6                | 0                  |
| module inexistant | 4/4   | 0/4                | 0                  |
| global            | 28/32 | 7/32               | 0                  |

## Limites

- 32 cas choisis à la main ne suffisent pas à estimer un taux général.
- `python-umap`, la seule réponse fausse, n'existe pas sur PyPI (vérifié le
  18/12/2026).
