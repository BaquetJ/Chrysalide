"""Point d'entrée de `python -m chrysalide`.

L'analyse des arguments et les commandes restent dans `cli` ; ce module
transmet seulement au processus le code de sortie de la commande.
"""

from chrysalide.cli import main

raise SystemExit(main())
