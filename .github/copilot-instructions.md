# Consignes pour l'agent de code (Chrysalide)

## Code
- Écris le code le plus simple qui marche. Une fonction plutôt qu'une classe ; une classe seulement s'il y a un état à garder.
- Pas d'abstraction pour un seul cas : pas d'interface, de factory, de registre ni de couche « au cas où ».
- Bibliothèque standard d'abord. Aucune nouvelle dépendance sans mon accord.
- Suis le style du code existant (nommage, structure, messages en français), pas tes habitudes.
- Gère les erreurs qui peuvent vraiment arriver (fichier absent, réseau, saisie). Pas de contrôle pour des cas impossibles, pas de `except` qui avale tout.
- Pas de code mort, de paramètre inutilisé ni d'option que personne n'a demandée.
- Une fonction qui dépasse une quarantaine de lignes fait probablement deux choses : découpe-la.
- Annotations de type sur les signatures, sans plus.

## Commentaires et docstrings
- Docstring de module : son rôle, ce qu'il ne fait pas, et les choix de conception utiles, en 3 à 8 lignes.
- Docstring d'une à trois phrases pour toute fonction publique, et pour une fonction privée dont le rôle ou les règles ne se déduisent pas du nom. Pas de sections Args/Returns/Raises.
- Docstrings et commentaires en français.
- Un commentaire explique pourquoi, jamais ce que fait la ligne suivante.
- Pas d'émoji, pas de bannière, pas de commentaire « # Étape 1 : … ».

## Tests
- pytest et des `assert` simples. Un test vérifie un comportement, et son nom le décrit.
- Pas de test qui recopie l'implémentation. Paramètre seulement des cas qui se ressemblent vraiment.
- Jamais de réseau : les dépendances externes sont remplacées par des faux.

## Modifications
- Le plus petit diff possible. Ne reformate pas et ne renomme pas ce que la tâche ne touche pas.
- N'ajoute aucune fonctionnalité non demandée ; si quelque chose manque, signale-le au lieu de le coder.
- Lance `python -m ruff check .` et `python -m pytest` avant de rendre la main (sous Windows, les .exe de .venv\Scripts sont bloqués par le contrôle d'application).
- Aucun commit ni push sans demande explicite.

## Réponses
- Courtes : ce qui a changé, pourquoi, ce qui reste. Pas de tableau récapitulatif, pas de félicitations, pas d'émoji.
- En cas de doute, pose une question au lieu de supposer.
