"""Tests des boutons persistants (Profil / Détails)."""

from __future__ import annotations

import inspect
import re

import discord

import bot as botmod
from embeds.match import build_team_details_embed
from embeds.views import MatchDetailsButton, MatchDetailsView, ProfileButton
from models import Match, PlayerRef

from .conftest import (
    MATCHES,
    PA,
    PB,
    FakeInteraction,
    embeds_of,
    files_of,
)

LONG_PUUID = "a" * 40 + "-B_" + "c" * 35  # format réel : 78 caractères


async def rebuild_from_custom_id(cls, item, interaction):
    """Simule un redémarrage : le bouton est reconstruit à partir de son seul custom_id."""
    match = re.fullmatch(cls.__discord_ui_compiled_template__, item.custom_id)
    assert match is not None, f"custom_id {item.custom_id!r} ne correspond pas au template"
    return await cls.from_custom_id(interaction, item.item, match)


def test_custom_ids_valides_pour_discord() -> None:
    view = MatchDetailsView("EUW1_7123456789", [PlayerRef("Foo Bar", "EUW", LONG_PUUID)])
    persistent = [c for c in view.children if isinstance(c, (ProfileButton, MatchDetailsButton))]
    assert [c.custom_id for c in persistent] == [f"profile:{LONG_PUUID}", "details:EUW1_7123456789"]
    assert all(len(c.custom_id) <= 100 for c in persistent)
    assert view.timeout is None
    link = view.children[-1]
    assert link.style is discord.ButtonStyle.link
    assert link.url == "https://dpm.lol/FooBar-EUW"


async def test_bouton_details_apres_redemarrage(tracked_bot) -> None:
    view = MatchDetailsView("EUW1_200", [PlayerRef("Alice", "EUW", PA)])
    details = next(c for c in view.children if isinstance(c, MatchDetailsButton))

    it = FakeInteraction(tracked_bot)
    rebuilt = await rebuild_from_custom_id(MatchDetailsButton, details, it)
    await rebuilt.callback(it)

    (embed,) = embeds_of(it.sent[0])
    assert files_of(it.sent[0]) == ["details.png"]
    assert embed.title == "Détails des équipes"
    lines = embed.description.split("\n")
    # Alice et Bob sont suivis sur ce serveur → en gras ; Garen non.
    assert lines[1].startswith("🔹 **`Ahri")
    assert lines[2].startswith("🔹 **`Lux")
    assert lines[4].startswith("🔸 `Garen")


async def test_bouton_details_match_introuvable(tracked_bot) -> None:
    it = FakeInteraction(tracked_bot)
    await MatchDetailsButton("EUW1_999").callback(it)
    assert it.sent[0]["content"] == "❌ Joueur ou partie introuvable. Vérifie le pseudo et le tag."
    assert it.sent[0]["ephemeral"] is True


async def test_bouton_profil_apres_redemarrage(bot, riot) -> None:
    riot.match_ids[PB] = ["EUW1_301", "EUW1_200"]
    riot.accounts[PB] = ("BobRenommé", "NEW")  # le pseudo a changé depuis l'alerte

    it = FakeInteraction(bot)
    rebuilt = await rebuild_from_custom_id(ProfileButton, ProfileButton(PB), it)
    await rebuilt.callback(it)

    assert it.deferred
    assert embeds_of(it.sent[0])[0].author.name == "BobRenommé#NEW · niveau 321"


async def test_bouton_profil_erreur(bot) -> None:
    it = FakeInteraction(bot)
    await ProfileButton("puuid-inconnu").callback(it)
    assert it.sent[0]["content"].startswith("❌")


def test_details_embed_barres_de_degats() -> None:
    embed = build_team_details_embed(Match.from_api(MATCHES["EUW1_200"]), set())
    lines = embed.description.split("\n")
    assert lines[1] == "🔹 `Ahri    ` `  5/2/7  ` 🟦🟦🟦🟦 `  20k`"
    assert lines[4] == "🔸 `Garen   ` `  5/2/7  ` 🟥🟥⬛⬛ `   9k`"


def test_boutons_enregistres_au_demarrage() -> None:
    src = inspect.getsource(botmod.BotDiff.setup_hook)
    assert "add_dynamic_items(ProfileButton, MatchDetailsButton, PredictionButton, ClaimButton)" in src
