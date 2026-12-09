# Instructions pour les agents

BotDiff : bot Discord (Python 3.12, discord.py) qui suit des comptes League of Legends.
Architecture, ajout d'une commande, traductions, migrations : voir [docs/development.md](docs/development.md).
Déploiement et versions : [docs/installation.md](docs/installation.md).

## Pull requests

- `main` est protégé : toujours une branche (`feat/…`, `fix/…`, `docs/…`) et une PR. Le check `tests` doit passer.
- **Le titre de la PR décide de la version du bot.** Au merge, le CI déploie, puis crée le tag `vX.Y.Z`
  et la release GitHub d'après les préfixes des titres (`.github/scripts/release.py`) ; le titre apparaît
  aussi dans l'annonce du salon #github et les notes de la release.
  - `feat: …` nouvelle fonctionnalité → version mineure (1.4.2 → 1.5.0)
  - `fix: …`, `perf: …`, `refactor: …` → correctif (1.4.2 → 1.4.3)
  - `docs: …`, `test: …`, `ci: …`, `chore: …` → pas de nouvelle version
  - `!` après le préfixe (`feat!: …`) pour un **changement incompatible** → majeure (2.0.0) : commande
    supprimée ou renommée, ancienne syntaxe d'arguments qui ne marche plus, nouvelle variable `.env`
    obligatoire, migration sans retour possible. Une nouvelle commande ou un message reformulé n'en est pas un.
  - Titre en français, description claire : `feat: récompenses de la semaine`.
- Aucune mention d'IA dans les commits et les PR (pas de `Co-Authored-By`, pas de « Generated with »).

## Avant de pousser

```bash
ruff check . && ruff format --check .
pytest   # hors ligne : Riot, Discord et Data Dragon sont simulés
```

## Règles du code

- Aucun texte visible par l'utilisateur en dur : tout passe par `t(lang, "clé")` et `MESSAGES` dans `i18n.py`,
  en `fr` **et** `en`, avec les mêmes `{paramètres}`. Les logs restent en français.
- Commandes slash : description et paramètres en anglais dans `_()`, traduction française dans
  `COMMAND_TEXTS_FR`. Elles marchent automatiquement avec le préfixe `$`.
- Schéma de la base : nouvelle migration **à la fin** de `MIGRATIONS` (`database.py`), et mettre à jour
  `schema_version` dans `tests/test_database.py`.
- Docs : chaque page existe en anglais (`page.md`) et en français (`page.fr.md`) ; garder les deux à jour.
