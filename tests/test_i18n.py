"""Langue des messages par serveur (/language) et traduction des commandes slash."""

from __future__ import annotations

import string

from discord import app_commands

from bot import EXTENSIONS
from i18n import COMMAND_TEXTS_FR, LANGUAGES, MESSAGES, CommandTranslator, t

from .conftest import GUILD_ID, PB, FakeInteraction, button_labels, embeds_of, invoke, variants_of


def _fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_chaque_message_existe_dans_toutes_les_langues() -> None:
    for key, texts in MESSAGES.items():
        assert set(texts) == set(LANGUAGES), key
        # Mêmes paramètres dans chaque langue, sinon .format() planterait dans l'une d'elles.
        assert len({frozenset(_fields(text)) for text in texts.values()}) == 1, key


def test_langue_par_defaut_et_par_serveur(db) -> None:
    assert db.get_language(GUILD_ID) == "fr"
    assert db.get_language(None) == "fr"
    db.set_language(GUILD_ID, "en")
    assert db.get_language(GUILD_ID) == "en"
    assert db.get_language(GUILD_ID + 1) == "fr"


async def test_commande_language(tracked_bot, cmds, db) -> None:
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.language, it, app_commands.Choice(name="English", value="en"))
    assert it.sent[0]["content"] == "🌐 The bot now speaks English."
    assert db.get_language(GUILD_ID) == "en"

    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.list_players, it)
    assert embeds_of(it.sent[0])[0].title == "Tracked players"

    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.history, it, "Nobody")
    assert it.sent[0]["content"] == "❌ **Nobody** is not tracked on this server: please give their tag."


async def test_alertes_en_anglais(tracked_bot, tracking, riot, db, channel) -> None:
    db.set_language(GUILD_ID, "en")
    await tracking.run_cycle()
    db.update_streak(PB, GUILD_ID, -3)
    riot.match_ids[PB] = ["EUW1_300", "EUW1_100"]

    await tracking.run_cycle()

    alert, tilt = channel.sent
    assert alert["content"] in variants_of("game_lost_ranked", "en", names="**Bob#EUW**")
    assert "Defeat" in embeds_of(alert)[0].description
    assert button_labels(alert)[:2] == ["Profile", "Details"]
    assert tilt["content"] in variants_of("tilt_ranked", "en", player="Bob#EUW", count=4)


async def test_commandes_traduites_en_francais(bot) -> None:
    """Descriptions, paramètres et choix : en anglais, avec une traduction française."""
    translator = CommandTranslator()
    for ext in EXTENSIONS:
        await bot.load_extension(ext)
    try:
        missing = []
        for command in bot.tree.get_commands():
            payload = await command.get_translated_payload(bot.tree, translator)
            if "fr" not in payload.get("description_localizations", {}):
                missing.append(f"/{command.name}")
            for option in payload.get("options", []):
                if "fr" not in option.get("description_localizations", {}):
                    missing.append(f"/{command.name} {option['name']}")
                for choice in option.get("choices", []):
                    if choice["name"] not in LANGUAGES.values() and "fr" not in choice.get(
                        "name_localizations", {}
                    ):
                        missing.append(f"/{command.name} {option['name']}={choice['name']}")
        assert missing == []

        leaderboard = await bot.tree.get_command("leaderboard").get_translated_payload(bot.tree, translator)
        (week,) = leaderboard["options"]
        assert week["name"] == "week" and week["name_localizations"] == {"fr": "semaine"}
        assert set(leaderboard["description_localizations"]) == {"fr"}
    finally:
        for ext in EXTENSIONS:
            await bot.unload_extension(ext)
    assert COMMAND_TEXTS_FR["Track a LoL player."] == "Ajouter un joueur LoL à la surveillance."


def test_les_cles_utilisees_existent() -> None:
    """Chaque t(…, "clé") et variant(…, "clé", …) du code vise un message qui existe.

    Couvre aussi les scripts hors tests (tools/), que rien d'autre n'exécute.
    """
    import re
    from pathlib import Path

    from i18n import MESSAGE_VARIANTS

    root = Path(__file__).resolve().parent.parent
    sources = [p for p in root.rglob("*.py") if "tests" not in p.parts and ".venv" not in p.parts]
    missing = []
    for path in sources:
        text = path.read_text(encoding="utf-8")
        for key in re.findall(r'\bt\(\s*\w+,\s*"([a-z0-9_]+)"', text):
            if key not in MESSAGES:
                missing.append(f"{path.relative_to(root)}: t {key}")
        for key in re.findall(r'\bvariant\(\s*\w+,\s*"([a-z0-9_]+)"', text):
            if key not in MESSAGE_VARIANTS:
                missing.append(f"{path.relative_to(root)}: variant {key}")
    assert missing == []


def test_noms_des_files_arene_et_aram_du_chaos() -> None:
    from embeds.utils import queue_name

    assert queue_name(2400, "fr") == "ARAM du chaos"
    assert queue_name(2400, "en") == "ARAM: Mayhem"
    assert queue_name(1750, "fr") == "Arène"
    assert queue_name(1750, "en") == "Arena"
    assert queue_name(9999, "fr") == "Queue 9999"


def test_noms_des_autres_files() -> None:
    from embeds.utils import queue_name

    assert queue_name(480, "fr") == "Swiftplay"
    assert queue_name(1710, "fr") == "Arène"
    assert queue_name(880, "fr") == "Coop vs IA"
    assert queue_name(880, "en") == "Co-op vs AI"
    assert queue_name(1830, "en") == "Swarm"


def test_elision_devant_un_rang() -> None:
    def text(target: str, lang: str = "fr") -> str:
        return t(lang, "goal_already_there", player="Alice", current="Fer I", target=target)

    assert text("Or IV").endswith("vise plus haut qu'Or IV.")
    assert text("Émeraude IV").endswith("vise plus haut qu'Émeraude IV.")
    assert text("Platine IV").endswith("vise plus haut que Platine IV.")
    assert text("Iron IV", "en").endswith("aim higher than Iron IV.")
