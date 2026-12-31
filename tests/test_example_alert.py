"""/test_alert sans joueur, ou pour un joueur sans partie récente : alerte d'exemple."""

from __future__ import annotations

import re

import pytest
from discord import app_commands

from cogs.commands import CommandsCog
from embeds.example import EXAMPLE_MATCH, EXAMPLE_PLAYER, example_session
from embeds.example_alerts import ANIMATED_ALERTS, BUILDERS, SERVER_ALERTS
from embeds.help import build_help_embed
from embeds.views import MatchDetailsButton

from .conftest import (
    GUILD_ID,
    PA,
    FakeInteraction,
    button_labels,
    buttons_of,
    embeds_of,
    files_of,
    invoke,
    variants_of,
)

SESSION = app_commands.Choice(name="Session recap", value="session")


@pytest.fixture
def no_riot(riot, monkeypatch):
    """Toute requête à l'API Riot fait échouer le test."""

    async def forbidden(*args, **_kwargs):
        raise AssertionError(f"appel à Riot : {args}")

    for name in dir(riot):
        if name == "_request" or name.startswith("get_"):
            monkeypatch.setattr(riot, name, forbidden)


async def test_sans_joueur(bot, cmds, db, no_riot) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.test_alert, it)
    (msg,) = it.sent
    notice, intro = msg["content"].split("\n\n")
    assert notice.startswith("🧪 Exemple, avec des données fictives.")
    assert intro in variants_of("game_won_carry", names="**BotDiff#DEMO**")
    assert "\n-# " not in intro  # le pire joueur de l'exemple n'est pas suivi
    card = embeds_of(msg)[0].description
    assert "**11 / 2 / 9** · 8,0/10" in card
    assert "Ahri · Victoire" in card and "+21 LP" in card and "11 / 2 / 9" in card
    assert files_of(msg) == ["match_0.png"]
    assert button_labels(msg) == ["Détails"]  # ni Profil ni DPM.LOL : le joueur n'existe pas
    assert db.list_players(GUILD_ID) == []


async def test_bouton_details_de_l_exemple(bot, cmds, no_riot) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.test_alert, it)
    (button,) = buttons_of(it.sent[0])
    match = re.fullmatch(MatchDetailsButton.__discord_ui_compiled_template__, button.custom_id)
    assert match is not None
    click = FakeInteraction(bot)
    await (await MatchDetailsButton.from_custom_id(click, button.item, match)).callback(click)
    lines = embeds_of(click.sent[0])[0].description.split("\n")
    assert len([line for line in lines if line.startswith(("🔹", "🔸"))]) == 10
    assert [line for line in lines if "**" in line][0].startswith("🔹 **`Ahri")


async def test_session_sans_joueur(bot, cmds, no_riot) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.test_alert, it, None, None, SESSION)
    (msg,) = it.sent
    assert msg["content"].startswith("🧪 Exemple")
    embed = embeds_of(msg)[0]
    assert embed.title == "Session de BotDiff#DEMO"
    assert "✅✅❌❌❌" in embed.description


@pytest.mark.parametrize("alert", [None, SESSION])
async def test_joueur_sans_partie_recente(bot, cmds, riot, alert) -> None:
    riot.match_ids[PA] = []
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.test_alert, it, "Alice", "EUW", alert)
    (msg,) = it.sent
    assert msg["content"].startswith("🧪 Aucune partie récente pour **Alice#EUW** : voici un exemple.")
    assert embeds_of(msg)


async def test_en_anglais(bot, cmds, db, no_riot) -> None:
    db.set_language(GUILD_ID, "en")
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.test_alert, it)
    assert it.sent[0]["content"].startswith("🧪 Example, with made-up data.")
    assert "Ahri · Victory" in embeds_of(it.sent[0])[0].description


async def test_pseudo_sans_tag(tracked_bot, cmds, riot) -> None:
    riot.match_ids[PA] = ["EUW1_200"]
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.test_alert, it, "alice")  # suivi : tag déduit
    assert "**Alice#EUW**" in it.sent[0]["content"]
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.test_alert, it, "Inconnu")
    assert it.sent[0]["content"] == "❌ **Inconnu** n'est pas suivi sur ce serveur : précise son tag."


def test_partie_fictive_coherente() -> None:
    teams = {team: [p for p in EXAMPLE_MATCH.participants if p.team_id == team] for team in (100, 200)}
    assert [len(team) for team in teams.values()] == [5, 5]
    assert sum(p.kills for p in teams[100]) == sum(p.deaths for p in teams[200])
    assert sum(p.kills for p in teams[200]) == sum(p.deaths for p in teams[100])
    assert EXAMPLE_MATCH.participant(EXAMPLE_PLAYER.puuid) is not None
    assert example_session(now=1_000_000).verdict().key == "session_should_have_stopped"


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_help_propose_test_alert_sans_joueur(cmds, lang) -> None:
    embed = build_help_embed(cmds.get_app_commands(), lang)
    start = embed.fields[0].value
    assert "**3.** `/test_alert` " in start
    # Exemples qu'on peut copier : Faker#T1 n'a pas de partie récente.
    assert "`/add riot_id:Hide on bush tag:KR1`" in start
    assert "Faker" not in str(embed.to_dict())


# ── Toutes les alertes à simuler ────────────────────────────
KINDS = [c.value for c in CommandsCog.test_alert._params["alerte"].choices]
TEXT_ONLY = {"rank_up", "rank_down", "goal_close"}
FILES = {
    "penta": ["match_0.webp"],
    "duo": ["match_0.png", "match_1.png"],
    "tier_up": ["rank_change.webp"],
    "tier_down": ["rank_change.webp"],
    "goal": ["goal_reached.webp"],
    "tilt": ["match_0.webp"],
    "leaderboard": ["leaderboard.webp", "awards.png"],
}


def test_chaque_choix_a_son_exemple() -> None:
    assert set(KINDS) == {*BUILDERS, "animations"}
    assert set(ANIMATED_ALERTS) | SERVER_ALERTS <= set(BUILDERS)


@pytest.mark.parametrize("lang", ["fr", "en"])
@pytest.mark.parametrize("kind", sorted(BUILDERS))
async def test_exemple_de_chaque_alerte(bot, cmds, db, no_riot, kind, lang) -> None:
    db.set_language(GUILD_ID, lang)
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.test_alert, it, None, None, app_commands.Choice(name=kind, value=kind))
    (msg,) = it.sent
    assert msg["content"].startswith("🧪 Ex")
    assert msg["allowed_mentions"].users is False
    if kind in TEXT_ONLY:
        assert files_of(msg) == [] and "BotDiff" in msg["content"]
    else:
        assert files_of(msg) == FILES.get(kind, files_of(msg)) != []
    # Rien n'est enregistré : ni joueur, ni partie, ni vote possible.
    assert db.list_players(GUILD_ID) == [] and not db.predictions_open(GUILD_ID, 0)


async def test_alerte_fictive_au_nom_d_un_vrai_joueur(tracked_bot, cmds, riot, db) -> None:
    db.link_discord(PA, GUILD_ID, 42)
    it = FakeInteraction(tracked_bot)
    await invoke(cmds, cmds.test_alert, it, "Alice", "EUW", app_commands.Choice(name="x", value="rank_up"))
    assert "<@42>" in it.sent[0]["content"] and "BotDiff" not in it.sent[0]["content"]


async def test_toutes_les_animations(bot, cmds, no_riot) -> None:
    it = FakeInteraction(bot)
    await invoke(cmds, cmds.test_alert, it, None, None, app_commands.Choice(name="x", value="animations"))
    assert len(it.sent) == len(ANIMATED_ALERTS)
    assert all(files_of(msg)[0].endswith(".webp") for msg in it.sent)
