# Développement

## Lancer en local

```bash
pip install -r requirements-dev.txt
BOTDIFF_DATA_DIR=./data python main.py   # avec un .env rempli
```

Utilise un bot Discord de test, sur un serveur de test, plutôt que le bot de prod.

## Tests et lint

```bash
pytest                                # hors ligne : Riot, Discord et Data Dragon sont simulés
ruff check . && ruff format --check .
```

La CI lance les mêmes commandes sur chaque PR.

## Architecture

```
main.py, bot.py       démarrage du bot
cogs/                 commandes slash, boucle de suivi (tracking.py), sauvegardes
services.py           chargement des profils et historiques, erreurs montrées à l'utilisateur
riot_api.py           client de l'API Riot : limites de débit, cache
disk_cache.py         cache sur disque (cache.db)
lolalytics.py         moyennes par champion
predictions.py        pronos : points et classement
panel.py              panneau en direct, modifié à chaque cycle
year_history.py, year_recap.py
                      récap de l'année : parties récupérées la nuit, puis calculs
webhooks.py           alertes envoyées au nom du joueur
key_change.py         changement de clé Riot
models.py             données d'une partie
ranks.py, seasons.py, goals.py, sessions.py, leaderboard.py, daily_lp.py, lp_history.py
                      calculs, sans Discord ni réseau
database.py           base SQLite et migrations
i18n.py, messages/    textes en français et en anglais
emojis.py             petites icônes dans les textes (emojis Discord du bot)
embeds/               messages et cartes : un fichier par message
  draw.py             outils de dessin
  pictures.py         dessin des cartes
  images.py           téléchargement des images
tools/apercus.py      captures d'écran de la doc
.github/              CI, déploiement, versions
```

## Cartes illustrées

Chaque carte a une fonction de dessin (`embeds/pictures.py`) et une version texte, envoyée si le dessin échoue. `draw.illustrate()` crée l'image, `card_message()` prépare le message.

Une carte fait 1000 unités de large (2 px par unité). Pour rester lisible sur téléphone : textes de taille 30 environ, et moins de 750 de haut.

Dans les tests, `embeds_of(message)` donne la version texte des cartes, `texts_of(message)` les textes autour.

## Captures de la doc

À relancer quand l'affichage d'un message change (il faut Firefox et un accès réseau) :

```bash
python -m tools.apercus
```

Chaque capture existe en anglais (`x.png`) et en français (`x.fr.png`). Les pages citent toujours `x.png`. Les alertes animées sont en `x.webp`.

## Ajouter une commande

1. Écris-la dans `cogs/commands.py`, avec `@app_commands.default_permissions(manage_guild=True)` si elle est réservée. Pour plusieurs actions, préfère un paramètre à choix (comme `/goal`) à un groupe de sous-commandes.
2. Écris sa description et ses paramètres en anglais dans `_()`, et leur traduction dans `COMMAND_TEXTS_FR` (`i18n.py`).
3. Ajoute son nom dans `COMMAND_GROUPS` (`embeds/help.py`) et dans `tests/test_startup.py`.
4. Ajoute des tests, et une ligne dans [Commandes](commands.md), en français et en anglais.

Le bot envoie les nouvelles commandes à Discord au démarrage.

## Textes et traductions

Aucun texte destiné aux utilisateurs n'est écrit en dur : tout est dans `MESSAGES` (`i18n.py`), en `fr` et en `en`, avec les mêmes `{paramètres}`.

```python
await interaction.followup.send(t(lang, "added", player=player.display))
raise UserFacingError("clé", param=...)  # erreur montrée à l'utilisateur
```

Les logs restent en français.

### Messages à variantes

Les messages fréquents ont des dizaines de formulations, une par ligne dans `messages/<langue>/<clé>.txt`. Le bot en tire une au hasard, en évitant les plus récentes. Pour en ajouter une, ajoute une ligne : les règles sont dans [messages/README.md](https://github.com/obitw/botdiff/blob/main/messages/README.md).

## Base de données et migrations

Pour changer le schéma :

1. ajoute une fonction `_migration_N_…` à la **fin** de `MIGRATIONS` (`database.py`) ;
2. mets à jour `schema_version` dans `tests/test_database.py`.

Les migrations s'appliquent au démarrage. Si deux PR ajoutent la migration n°N, la seconde à merger prend le numéro N+1.

## Logs

En plus des logs classiques, le bot écrit des lignes JSON pour la supervision :

| Ligne | Contenu |
| --- | --- |
| `CMD` | chaque commande : auteur, options, résultat, durée |
| `EVT` | chaque message automatique : alerte, récap, classement… |
| `RIOT` | utilisation de l'API Riot, chaque minute |
| `STORAGE` | place occupée sur le disque, toutes les 10 minutes |

## Contribuer

1. Crée une branche depuis `main` : `git switch -c feat/ma-fonctionnalite`.
2. Ouvre une PR avec un titre clair et un préfixe, par exemple `feat: awards de la semaine`. Il décide du [numéro de version](installation.md#versions) et apparaît dans l'annonce.
3. Une IA relit la PR et commente les lignes en cause. Corrige ce qu'elle marque 🔴, ou réponds-lui si elle se trompe.
4. Quand le check `tests` est vert, merge-la toi-même : le bot est déployé automatiquement.

## Documentation en ligne

Le [site](https://obitw.github.io/botdiff/) est généré à partir de `docs/` et publié à chaque merge. Chaque page existe en anglais (`page.md`) et en français (`page.fr.md`). Une nouvelle page s'ajoute aussi dans `nav` et `nav_translations` (`mkdocs.yml`).

```bash
pip install -r requirements-docs.txt
mkdocs serve   # http://127.0.0.1:8000
```

Les textes de l'accueil sont dans l'en-tête de `docs/index.md` et `docs/index.fr.md`, sa mise en page dans `overrides/home.html`.
