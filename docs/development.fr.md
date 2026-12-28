# Développement

## Lancer en local

```bash
pip install -r requirements-dev.txt
BOTDIFF_DATA_DIR=./data python main.py   # avec un .env rempli (idéalement un bot Discord de test)
```

Pour essayer une branche sans toucher au bot de prod, crée un second bot sur le portail Discord, invite-le sur un serveur de test et mets son token dans ton `.env`.

## Tests et lint

```bash
pytest                                # tous les tests, hors ligne
ruff check . && ruff format --check .
```

Aucun test ne touche au réseau : l'API Riot, Discord et Data Dragon sont simulés (`tests/conftest.py`). La CI lance `ruff check .`, `ruff format --check .` et `pytest` sur chaque PR.

## Architecture

```
main.py               point d'entrée : lit le .env, lance le bot
bot.py                classe BotDiff : charge les cogs, boutons persistants, traduction des commandes
command_sync.py       commandes slash envoyées à Discord seulement quand elles changent (empreinte dans data/commands.sha256)
i18n.py               textes du bot (fr / en), tirage des variantes, traduction des commandes slash
messages/             messages à variantes : des dizaines de formulations par situation et par langue
cogs/commands.py      commandes slash
cogs/goals.py         commande /goal (incluse dans CommandsCog)
cogs/accounts.py      compte visé par une commande : pseudo et tag, joueur suivi, compte lié
cogs/mention.py       réponse à une simple mention du bot (@BotDiff) : renvoie vers /help
cogs/backup.py        sauvegarde de la base dans un salon Discord (4 h et au démarrage)
cogs/tracking.py      boucle de suivi (toutes les 2 min), alertes, rangs, tilt, récap du lundi, point objectifs de 19 h, bilan LP de minuit, récaps de session
services.py           chargement profil / historique, erreurs montrées à l'utilisateur
riot_api.py           client de l'API Riot : limiteur de débit, cache des parties
disk_cache.py         cache disque (cache.db) : parties, Riot ID → PUUID, moyennes lolalytics
key_change.py         nouvelle clé Riot : remplace les PUUID enregistrés au démarrage
lolalytics.py         moyennes par champion, rang et poste lues sur lolalytics.com (/champion)
models.py             données d'un match (Match, Participant, PlayerRef, LiveGame)
ranks.py              comparaison des rangs, LP, messages de montée / descente
lp_history.py         évolution des LP : variations, pic (/profile)
daily_lp.py           bilan LP du jour : bornes de la journée, LP par joueur
leaderboard.py        classement hebdomadaire : bornes de la semaine, tri
goals.py              objectifs de rang : distance, progression, état, dates limites
sessions.py           sessions de jeu : découpage, verdict (« il fallait s'arrêter »…)
database.py           stockage SQLite et migrations
version.py            version du bot, lue dans le fichier VERSION écrit par le déploiement
embeds/               rendu Discord
  cards.py            carte d'une partie (alerte)
  message.py          envoi des cartes : images sans cadre (Components V2)
  match.py            alerte complète, tableau « Détails »
  history.py          /history
  profile.py          /profile
  lp.py               LP dans /profile : variations, pic
  lp_chart.py         courbe des LP (PIL)
  champion.py         /champion : stats sur un champion face à lolalytics
  live.py             alerte en game
  example.py          alertes fictives de /test_alert
  help.py             /help : démarrage, commandes par groupe
  compare.py          /compare : deux joueurs face à face
  daily_lp.py         bilan LP du jour
  versus.py           carte de /compare : les deux champions, le score et les stats
  leaderboard.py      /leaderboard et récap du lundi
  goals.py            objectifs (/goal, point quotidien)
  session.py          récap de session
  views.py            boutons Profil / Détails / DPM.LOL
  images.py           téléchargement et cache des images (objets, champions, emblèmes)
  draw.py             outils de dessin : police, couleurs, barres ; illustrate() (image + version texte)
  pictures.py         dessin des cartes (PIL), sans réseau ni base
  rank_banner.py      bannière de changement de tier
assets/fonts/         police des cartes : Barlow Condensed (licence OFL, fournie)
  utils.py            couleurs, noms des files, session HTTP, version et champions Data Dragon
.github/workflows/    CI et déploiement
.github/scripts/      calcul de la version et annonce des mises à jour dans #github
tools/apercus.py      captures des messages pour la doc (docs/images/)
tests/                tests pytest
```

## Cartes illustrées

Une carte, c'est une fonction de dessin dans `embeds/pictures.py` (des données simples en entrée, une image PIL en sortie) et une version texte, l'embed d'origine. `draw.illustrate(embed, nom, dessin, phrase)` dessine dans un thread et renvoie `(embed, fichiers)` : l'image à la place du texte, et le texte en texte de remplacement. Si le dessin échoue, l'embed texte part tel quel.

`card_message(embeds, fichiers, vue, phrase)` (`embeds/message.py`) en fait les arguments de `send()`. Le message part en Components V2, car dans un embed Discord entoure l'image d'une marge grise. La barre de couleur est donc dessinée dans l'image, à gauche.

- Largeur : 1000 px. Sur téléphone, il en reste environ 400 : un texte de 30 px s'y lit à 12 px. Au-delà de 750 px de haut, Discord peut rétrécir l'image.
- Les caractères absents de Barlow Condensed (coréen, chinois, cyrillique…) sont dessinés avec une police du système (`FALLBACK_FONTS`), installée par le `Dockerfile`.
- Dans les tests, `embeds_of(message)` donne la version texte des cartes, `texts_of(message)` les textes affichés autour des images.

## Captures de la doc

Les images de `docs/images/` sont générées par le vrai code de rendu du bot, avec des joueurs fictifs, puis capturées avec Firefox en mode headless :

```bash
python -m tools.apercus   # depuis la racine du dépôt ; Firefox et un accès réseau (icônes Data Dragon) requis
```

Chaque capture existe en anglais (`images/x.png`, pour les pages anglaises et le README) et en français (`images/x.fr.png`, choisie automatiquement pour les pages françaises par mkdocs-static-i18n). Les pages font toujours référence à `images/x.png`. Relance-le quand l'affichage d'un message change, et commite les images.

## Ajouter une commande

1. Écris-la dans `cogs/commands.py` avec `@app_commands.command` (pour plusieurs actions, préférer un paramètre à choix comme `action` de `/goal` plutôt qu'un `app_commands.Group` : chaque sous-commande apparaîtrait comme une entrée de plus dans la liste de Discord).
2. Description et paramètres **en anglais**, entourés de `_()` (`from discord.app_commands import locale_str as _`), et leur traduction française dans `COMMAND_TEXTS_FR` (`i18n.py`). Un test échoue s'il en manque une.
3. Les messages envoyés passent par `t(lang, "clé")` (voir ci-dessous), avec `lang = self.lang(interaction)`.
4. Pour une commande réservée : `@app_commands.default_permissions(manage_guild=True)`.
5. Ajoute son nom dans `COMMAND_GROUPS` (`embeds/help.py`, pour `/help`) et dans `tests/test_startup.py`, des tests dans `tests/`, et une ligne dans [Commandes](commands.md) (pages anglaise et française).
6. Rien à faire côté Discord : au démarrage, le bot voit que les commandes ont changé (nouvelle commande, option, description ou traduction) et les envoie. Sinon, il ne les renvoie pas.

## Textes et traductions

Aucun texte destiné aux utilisateurs n'est écrit en dur : tout est dans `MESSAGES`, dans `i18n.py`.

```python
# i18n.py
"added": {
    "fr": "✅ **{player}** est maintenant surveillé !",
    "en": "✅ **{player}** is now being tracked!",
},

# dans le code
await interaction.followup.send(t(lang, "added", player=player.display))
```

- chaque clé doit exister en `fr` **et** en `en`, avec les **mêmes** `{paramètres}` (vérifié par `tests/test_i18n.py`) ;
- les erreurs montrées à l'utilisateur : `raise UserFacingError("clé", param=...)` ;
- les logs (`logger.info`…) restent en français, non traduits.

### Messages à variantes

Les messages qui reviennent souvent (alertes, objectifs, récaps de session) ont des dizaines de formulations, dans `messages/<langue>/<clé>.txt` : une par ligne, la première contient tous les paramètres. Le bot en tire une au hasard, sans reprendre les dernières utilisées sur le serveur :

```python
text = self.bot.variants.pick(guild_id, lang, "tilt", player=..., count=4)
```

Pour une nouvelle situation, crée les deux fichiers (`fr` et `en`). Le format, le ton et la liste des situations sont dans [messages/README.md](https://github.com/obitw/botdiff/blob/main/messages/README.md), et `tests/test_messages.py` vérifie les fichiers (au moins 50 formulations de 120 caractères au plus, un emoji au plus, pas de doublon, paramètres connus).

Les formulations qui n'ont de sens que dans un mode de jeu vont dans `<clé>_<mode>.txt` : `_ranked` (LP, climb, ladder…), `_aram`, `_arena`. Dans ce mode, le bot tire dans les deux fichiers (`variant_key(clé, match.mode)`, modes dans `models.game_mode_of`), sinon dans `<clé>.txt` seulement.

Pour une très bonne ou très mauvaise partie (`Match.performance`, seuils dans `models.py`), l'alerte de fin de partie tire **seulement** dans `game_won_carry` / `game_won_carried` ou `game_lost_unlucky` / `game_lost_feed` (et leurs versions `game_won_many_…`, `game_lost_many_…`).

## Base de données et migrations

La base SQLite est versionnée avec `PRAGMA user_version`. Pour changer le schéma :

1. ajoute une fonction `_migration_N_…` dans `database.py`, à la **fin** de la liste `MIGRATIONS` ;
2. mets à jour `schema_version` dans `tests/test_database.py`.

Les migrations s'appliquent toutes seules au démarrage. **Attention aux conflits** : si deux PRs ajoutent chacune une migration n°N, la seconde à merger doit renuméroter la sienne en N+1.

| Table | Contenu |
| --- | --- |
| `tracked_players` | joueurs suivis par serveur : Riot ID, PUUID, dernier match, série, rang, LP, membre Discord lié, dernière partie en cours annoncée |
| `config` | salon d'alerte de chaque serveur |
| `match_results` | résultat de chaque partie détectée (classement) |
| `guild_settings` | langue de chaque serveur |
| `guild_options` | réglages oui/non de chaque serveur (`/settings`), seulement ceux qui ont été changés ; valeurs par défaut dans `GUILD_OPTIONS` |
| `goals` | objectif de rang de chaque compte (rang visé, LP de départ, date limite) |
| `lp_history` | LP de chaque compte après ses classées Solo/Duo (courbe de `/profile`) |

## Contribuer

1. Crée une branche depuis `main` : `git switch -c feat/ma-fonctionnalite`.
2. Ouvre une PR. Son **titre** apparaîtra dans l'annonce #github et les notes de la release : donne-lui un préfixe (`feat:`, `fix:`, `perf:`…) et une description claire, par exemple `feat: awards de la semaine`. Le préfixe décide aussi du numéro de la prochaine version ([Versions](installation.md#versions)).
3. Quand le check `tests` est vert, merge-la toi-même (aucune approbation n'est requise). Le bot est déployé automatiquement.
4. Si `main` a bougé entre-temps (conflit), fais `git merge origin/main` dans ta branche et règle les conflits ; pense aux numéros de migration et aux nouveaux textes à mettre dans `i18n.py`.

## Documentation en ligne

Le site https://obitw.github.io/botdiff/ est généré par [MkDocs Material](https://squidfunk.github.io/mkdocs-material/) à partir du dossier `docs/` et de `mkdocs.yml`. Le workflow `.github/workflows/docs.yml` le vérifie sur chaque PR (`mkdocs build --strict`) et le publie sur la branche `gh-pages` à chaque merge sur `main`.

Le site est bilingue avec [mkdocs-static-i18n](https://ultrabug.github.io/mkdocs-static-i18n/) : anglais par défaut (`page.md`), français sous `/fr/` (`page.fr.md`). Chaque page existe dans les deux langues : pense à mettre les deux à jour.

Pour le voir en local :

```bash
pip install -r requirements-docs.txt
mkdocs serve   # http://127.0.0.1:8000
```

L'accueil a sa propre mise en page : `overrides/home.html` et `docs/stylesheets/home.css`. Ses textes sont dans l'en-tête de `docs/index.md` et `docs/index.fr.md` (`home:`) ; le Markdown en dessous (étapes, FAQ) s'écrit comme sur les autres pages.

Une nouvelle page s'ajoute dans `docs/` (`page.md` et `page.fr.md`), puis dans la section `nav` de `mkdocs.yml`, avec son titre français dans `nav_translations`.
