# Évaluation du LLM de deps

Modèle : claude-haiku-5-5 ; date : 2026-12-19

Via l'adresse compatible OpenAI de l'API Claude, sans température
(`CHRYSALIDE_LLM_TEMPERATURE=aucune`), car les modèles Claude récents refusent
0. Même jeu et mêmes règles de classement que pour `qwen3.5:9b`.

Les réponses peuvent donc varier d'un passage à l'autre. Trois passages ont
donné 30/32, 31/32 et 30/32, sans réponse fausse ni erreur technique. Le
tableau montre le premier ; le troisième est identique. Au deuxième, la seule
différence est `magic`, avec la réponse juste `python-magic`.

| Module            | Réponse                  | Attendu                  | Classement   |
| ----------------- | ------------------------ | ------------------------ | ------------ |
| cv2               | opencv-python            | opencv-python (+3)       | juste        |
| serial            | pyserial                 | pyserial                 | juste        |
| jwt               | PyJWT                    | PyJWT                    | juste        |
| fitz              | PyMuPDF                  | PyMuPDF                  | juste        |
| docx              | python-docx              | python-docx              | juste        |
| pptx              | python-pptx              | python-pptx              | juste        |
| Crypto            | pycryptodome             | pycryptodome             | juste        |
| git               | GitPython                | GitPython                | juste        |
| psycopg2          | psycopg2                 | psycopg2-binary (+1)     | juste        |
| MySQLdb           | mysqlclient              | mysqlclient              | juste        |
| attr              | attrs                    | attrs                    | juste        |
| magic             | —                        | python-magic             | sans réponse |
| zmq               | pyzmq                    | pyzmq                    | juste        |
| win32com          | pywin32                  | pywin32                  | juste        |
| OpenSSL           | pyOpenSSL                | pyOpenSSL                | juste        |
| googleapiclient   | google-api-python-client | google-api-python-client | juste        |
| umap              | umap-learn               | umap-learn               | juste        |
| faiss             | —                        | faiss-cpu                | sans réponse |
| imblearn          | imbalanced-learn         | imbalanced-learn         | juste        |
| bson              | pymongo                  | pymongo                  | juste        |
| Bio               | biopython                | biopython                | juste        |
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
| nom différent     | 20/22 | 1/22               | 0                  |
| nom identique     | 6/6   | 6/6                | 0                  |
| module inexistant | 4/4   | 0/4                | 0                  |
| global            | 30/32 | 7/32               | 0                  |

## Limites

- 32 cas choisis à la main ne suffisent pas à estimer un taux général. Un
  écart d'un ou deux cas avec un autre modèle n'est pas significatif.
- Trois passages ne mesurent pas toute la variation possible des réponses.
